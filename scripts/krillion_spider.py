"""
Krillion 抓取器（合规版）

数据来源：krillion.run 的公开 HTML 页面。
不访问 /api/，不自动提交答案——krillion.io 的 robots.txt 明确 Disallow: /api/。

产出两种数据：
1. 今日 dive 的 prompt（以及第三方已公布的 tier 表，若已发布）
2. 最近 N 期已 published 的完整 tier 表（回扫层，用于归档页）

结构变更检测：选择器集中在本文件顶部 CONFIG；prompt 数量、页面字节数、
正文长度任一越界都抛 StructureChanged，由上层告警，不重试、不覆盖旧数据。
"""
import re
import json
import time
import random
import httpx
from bs4 import BeautifulSoup
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPTS_DIR.parent
DATA_DIR = PROJECT_ROOT / "src" / "data" / "games"

BASE_URL = "https://krillion.run"

# ── 页面结构配置（源站改版时改这里）──────────────────────────
CONFIG = {
    "list_url": f"{BASE_URL}/answers/today/",
    "home_url": f"{BASE_URL}/",
    "dive_url": f"{BASE_URL}/answers/dive-{{n}}/",
    "expected_prompt_count": 7,
    "min_page_bytes": 5000,
    "min_body_text_chars": 800,
    "prompt_list_selector": "ol",
    "lookback_dives": 20,
    "request_interval_seconds": 2.0,
}

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0",
]

TIER_KEYS = {
    "one in a krillion": "One in a Krillion",
    "deep cut": "Deep Cut",
    "rare": "Rare",
    "schooler": "Schooler",
    "too clever": "Too Clever",
    "plankton": "Plankton",
}

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def parse_prompt_date(html: str) -> str | None:
    """从 h1 里提取 '7 Dec 2026' 形式的日期，返回 ISO 日期。"""
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    if not h1:
        return None
    m = re.search(r"(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(\d{4})",
                  h1.get_text(" ", strip=True), re.I)
    if not m:
        return None
    day, mon, year = int(m.group(1)), MONTHS[m.group(2)[:3].lower()], int(m.group(3))
    return f"{year}-{mon:02d}-{day:02d}"


class StructureChanged(Exception):
    """页面结构与预期不符——需要人工检查，不能当成"今天没数据"。"""


def _client():
    return httpx.Client(
        headers={
            "User-Agent": random.choice(USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        },
        timeout=httpx.Timeout(30, connect=10),
        follow_redirects=True,
    )


def _get(client, url: str) -> str:
    resp = client.get(url)
    resp.raise_for_status()
    if len(resp.text) < CONFIG["min_page_bytes"]:
        raise StructureChanged(f"{url} only {len(resp.text)} bytes (< {CONFIG['min_page_bytes']})")
    return resp.text


def _find_latest_dive_number(html: str) -> int | None:
    soup = BeautifulSoup(html, "html.parser")
    numbers = []
    for a in soup.find_all("a", href=re.compile(r"/answers/dive-(\d+)/")):
        m = re.search(r"dive-(\d+)", a["href"])
        if m:
            numbers.append(int(m.group(1)))
    return max(numbers) if numbers else None


def _parse_with_answers(html: str) -> list[dict] | None:
    """已公布的结构：h3 = prompt，答案收在 <details> 里的 .answer-tier 块中。"""
    soup = BeautifulSoup(html, "html.parser")
    h3s = soup.find_all("h3")
    if not h3s:
        return None

    prompts = []
    for idx, h3 in enumerate(h3s):
        prompt_text = re.sub(r"^\d+\.\s*", "", h3.get_text(" ", strip=True))
        if not prompt_text:
            continue
        prompt_data = {"index": idx + 1, "prompt": prompt_text, "answers": []}

        card = h3.find_parent("article") or h3.parent
        if card is None:
            continue

        for block in card.select(".answer-tier"):
            head = block.find("h4") or block.find("summary")
            if not head:
                continue
            head_text = head.get_text(" ", strip=True)
            tier, points = None, 0
            for key, name in TIER_KEYS.items():
                if key in head_text.lower():
                    tier = name
                    m = re.search(r"\((\d+)\)", head_text)
                    points = int(m.group(1)) if m else 0
                    break
            if not tier:
                continue

            names = []
            ul = block.find("ul")
            if ul:
                for li in ul.find_all("li"):
                    strong = li.find("strong")
                    if strong:
                        names.append(strong.get_text(" ", strip=True))
                    else:
                        names.append(li.get_text(" ", strip=True).split("—")[0].strip())
            else:
                p = block.find("p", class_="answer-list") or block.find("p")
                if p:
                    names.extend(n.strip() for n in p.get_text(" ", strip=True).split("·"))

            seen = {a["text"].lower() for a in prompt_data["answers"]}
            for n in names:
                n = n.strip().rstrip(".")
                if n and 1 < len(n) < 80 and n.lower() not in seen:
                    prompt_data["answers"].append({"text": n, "tier": tier, "points": points})
                    seen.add(n.lower())

        prompts.append(prompt_data)

    return prompts if any(p["answers"] for p in prompts) else None


def _parse_prompts_only(html: str) -> list[dict] | None:
    """新版结构：7 个 prompt 在一个 <ol> 里，答案尚未公布。"""
    soup = BeautifulSoup(html, "html.parser")
    expected = CONFIG["expected_prompt_count"]

    for ol in soup.find_all(CONFIG["prompt_list_selector"]):
        lis = ol.find_all("li", recursive=False)
        if len(lis) != expected:
            continue
        out = []
        for i, li in enumerate(lis, 1):
            span = li.find("span")
            text = (span or li).get_text(" ", strip=True)
            text = re.sub(r"\s+\d+$", "", text).strip()
            if not text:
                return None
            out.append({"index": i, "prompt": text, "answers": []})
        return out
    return None


def parse_dive(html: str) -> tuple[list[dict], str]:
    """返回 (prompts, status)，status ∈ published / prompt_only。"""
    soup = BeautifulSoup(html, "html.parser")
    body_text = soup.get_text(" ", strip=True)
    if len(body_text) < CONFIG["min_body_text_chars"]:
        raise StructureChanged(f"body text only {len(body_text)} chars — page layout changed")

    published = _parse_with_answers(html)
    if published:
        if len(published) != CONFIG["expected_prompt_count"]:
            raise StructureChanged(f"published dive has {len(published)} prompts, expected {CONFIG['expected_prompt_count']}")
        return published, "published"

    prompts_only = _parse_prompts_only(html)
    if not prompts_only:
        raise StructureChanged("no prompt list matched on page — selectors need update")
    return prompts_only, "prompt_only"


def _read_json(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def fetch_today() -> dict:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")

    client = _client()
    try:
        latest = _find_latest_dive_number(_get(client, CONFIG["home_url"]))
        if not latest:
            raise StructureChanged("latest dive number not found on home page")

        dive_url = CONFIG["dive_url"].format(n=latest)
        prompts, status = parse_dive(_get(client, dive_url))
    finally:
        client.close()

    game = _read_json(DATA_DIR / "krillion.json")
    if game is None:
        raise FileNotFoundError("krillion.json is missing — seed it before running the spider")

    confirmed = sum(1 for p in prompts if p["answers"])
    game["answers"] = {
        "status": status,
        "dive_no": latest,
        "prompt_date": today,
        "published_date": today if status == "published" else None,
        "date": today,
        "diveNumber": latest,
        "sourceUrl": dive_url,
        "confirmed_prompts": confirmed,
        "prompts": prompts,
    }
    game["updatedAt"] = now_iso

    # recentAnswers 按 dive 去重，避免同一天多次运行时重复
    seen_dives = {}
    for r in game.get("recentAnswers", []):
        if r.get("diveNumber") is not None:
            seen_dives[r["diveNumber"]] = r
    seen_dives[latest] = {"date": today, "diveNumber": latest}
    game["recentAnswers"] = sorted(seen_dives.values(), key=lambda r: r["diveNumber"])[-7:]
    return game


def fetch_history() -> list[dict]:
    """回扫最近 N 期，返回已 published 的完整 tier 表。"""
    client = _client()
    out = []
    structure_errors = []
    try:
        latest = _find_latest_dive_number(_get(client, CONFIG["home_url"]))
        if not latest:
            raise StructureChanged("latest dive number not found on home page")

        for n in range(latest, max(0, latest - CONFIG["lookback_dives"]), -1):
            url = CONFIG["dive_url"].format(n=n)
            try:
                html = _get(client, url)
                prompts, status = parse_dive(html)
            except StructureChanged as e:
                structure_errors.append(str(e))
                time.sleep(CONFIG["request_interval_seconds"])
                continue
            except Exception:
                time.sleep(CONFIG["request_interval_seconds"])
                continue

            if status == "published":
                out.append({
                    "dive_no": n,
                    "status": "published",
                    "prompt_date": parse_prompt_date(html),
                    "sourceUrl": url,
                    "prompts": prompts,
                })
            time.sleep(CONFIG["request_interval_seconds"])
    finally:
        client.close()

    if structure_errors and not out:
        raise StructureChanged(
            f"all {len(structure_errors)} scanned dives failed structure check: {structure_errors[0]}"
        )
    return out
