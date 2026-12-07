"""
Krillion 爬虫：从 krillion.run 抓取最新 Dive 答案。
步骤：
1. 访问 krillion.run 首页 → 提取最新 Dive 编号
2. 访问 /answers/dive-{n}/ → 解析 7 个 prompt + tier
3. 对比旧 JSON → 只更新 answers / updatedAt / recentAnswers
"""
import sys
import re
import json
import random
import httpx
from bs4 import BeautifulSoup
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPTS_DIR.parent
DATA_DIR = PROJECT_ROOT / "src" / "data" / "games"

BASE_URL = "https://krillion.run"
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
]

TIER_KEYS = {
    "one in a krillion": "One in a Krillion",
    "deep cut": "Deep Cut",
    "rare": "Rare",
    "schooler": "Schooler",
    "too clever": "Too Clever",
    "plankton": "Plankton",
}

def _client():
    return httpx.Client(
        headers={"User-Agent": random.choice(USER_AGENTS)},
        timeout=httpx.Timeout(30, connect=10),
        follow_redirects=True,
    )

def _find_latest_dive_number(html: str) -> int | None:
    soup = BeautifulSoup(html, "html.parser")
    dive_links = soup.find_all("a", href=re.compile(r"/answers/dive-(\d+)/"))
    numbers = []
    for a in dive_links:
        m = re.search(r"dive-(\d+)", a["href"])
        if m:
            numbers.append(int(m.group(1)))
    return max(numbers) if numbers else None

def _parse_dive_page(html: str) -> list[dict]:
    """返回 7 个 prompt 的数据。"""
    soup = BeautifulSoup(html, "html.parser")
    prompts = []

    # krillion.run 的结构：<h3>1. Name an animal...</h3>
    prompt_sections = soup.find_all("h3")

    for idx, h3 in enumerate(prompt_sections):
        prompt_text = h3.get_text().strip()
        prompt_text = re.sub(r"^\d+\.\s*", "", prompt_text)

        prompt_data = {
            "index": idx + 1,
            "prompt": prompt_text,
            "answers": [],
        }

        # 找到这个 h3 到下一个 h3 之间的所有内容
        next_el = h3.find_next_sibling()
        current_tier = None
        current_points = 0

        while next_el and next_el.name != "h3":
            # h4 是 tier 标题
            if next_el.name == "h4":
                tier_text = next_el.get_text().strip().lower()
                for key, name in TIER_KEYS.items():
                    if key in tier_text:
                        current_tier = name
                        pts_match = re.search(r"\((\d+)\)", next_el.get_text())
                        current_points = int(pts_match.group(1)) if pts_match else 0
                        break
            elif current_tier and next_el.name in ("ul", "p", "div", "li"):
                # 收集答案
                text = next_el.get_text().strip()
                if text and len(text) < 200:
                    # 按分隔符拆分
                    parts = re.split(r"[·,\n]+", text)
                    for part in parts:
                        ans = part.strip().rstrip(".")
                        # 跳过解释性文字（太长的不是答案）
                        if ans and 1 < len(ans) < 60 and not ans.startswith("The ") and not ans.startswith("This "):
                            # 如果这个 tier 下已经有同样的答案，跳过
                            existing_texts = [a["text"].lower() for a in prompt_data["answers"]]
                            if ans.lower() not in existing_texts:
                                prompt_data["answers"].append({
                                    "text": ans,
                                    "tier": current_tier,
                                    "points": current_points,
                                })

            next_el = next_el.find_next_sibling()

        prompts.append(prompt_data)

    # 旧结构（h3 存在且带答案）直接返回
    if prompts:
        return prompts

    # 新结构（2026-12 起）：只有 7 个 prompt，答案要等 6~10 天后才发布
    # prompt 列表在页面第一个 <ol> 里，每项一个 <li><span>...
    for ol in soup.find_all("ol"):
        lis = ol.find_all("li", recursive=False)
        if len(lis) == 7:
            out = []
            for i, li in enumerate(lis, 1):
                span = li.find("span")
                text = (span or li).get_text(" ", strip=True)
                text = re.sub(r"\s+\d+$", "", text).strip()  # 去掉末尾引用编号
                out.append({"index": i, "prompt": text, "answers": []})
            return out

    return prompts

def fetch_today() -> dict:
    client = _client()

    # Step 1: 找最新 Dive 编号
    resp = client.get(BASE_URL)
    resp.raise_for_status()
    latest_num = _find_latest_dive_number(resp.text)
    if not latest_num:
        raise ValueError(f"Could not find latest dive number on {BASE_URL}")

    # Step 2: 抓 Dive 详情页
    dive_url = f"{BASE_URL}/answers/dive-{latest_num}/"
    resp2 = client.get(dive_url)
    resp2.raise_for_status()
    prompts = _parse_dive_page(resp2.text)
    if not prompts:
        raise ValueError(f"No prompts parsed from {dive_url}")

    # krillion.run 从 2026-12 起，新 dive 只公布 prompt，答案要 6~10 天后才发布
    answers_pending = all(not p["answers"] for p in prompts)

    client.close()

    # Step 3: 更新旧 JSON（保留静态内容）
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    old_path = DATA_DIR / "krillion.json"

    if old_path.exists():
        with open(old_path, "r", encoding="utf-8") as f:
            game = json.load(f)
        game["answers"] = {
            "date": today_str,
            "diveNumber": latest_num,
            "sourceUrl": dive_url,
            "pending": answers_pending,
            "prompts": prompts,
        }
        game["updatedAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")

        # 更新 recentAnswers
        recent = game.get("recentAnswers", [])
        recent.append({"date": today_str, "diveNumber": latest_num})
        game["recentAnswers"] = recent[-7:]
    else:
        # 首次运行的骨架（含爬虫抓来的答案）
        game = {
            "slug": "krillion",
            "name": "Krillion",
            "officialUrl": "https://krillion.game",
            "seo": {
                "title": "Krillion Answer Today — Hints, Score & Rare Pick Guide",
                "description": "Find today's Krillion Daily Dive answers for all 7 prompts with tier breakdowns."
            },
            "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
            "answers": {
                "date": today_str,
                "diveNumber": latest_num,
                "sourceUrl": dive_url,
                "pending": answers_pending,
                "prompts": prompts,
            },
            "recentAnswers": [{"date": today_str, "diveNumber": latest_num}],
            "content": {
                "howToPlay": "<p>First-run placeholder. Manual fill needed.</p>",
                "rules": "<p>Placeholder.</p>",
                "modes": "<p>Placeholder.</p>",
                "tips": ["Fill after first run"],
                "faq": [{"q": "TO BE FILLED", "a": "TO BE FILLED"}],
            },
        }

    return game

if __name__ == "__main__":
    data = fetch_today()
    status = "pending" if data["answers"].get("pending") else "answers published"
    print(f"Krillion: Dive #{data['answers']['diveNumber']}, {len(data['answers']['prompts'])} prompts ({status})")
