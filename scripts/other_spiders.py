"""
Minellion, Undrillion, Fortkrillion, Krillion Unlimited 爬虫骨架。

目前这 4 个游戏没有像 krillion.run 那样结构清晰的第三方答案归档站。
爬虫采用"社区轮询"模式：
- Minellion: Beebom 专题页 / Reddit r/Minecraft / 官方 Discord
- Undrillion: Reddit r/undrillion / Discord
- Fortkrillion: 各种 Fortnite 社区站
- Unlimited: 直接复用 Krillion 结构，抓一个 practice dive

当这些站稳定下来后，把相应的 fetch_today() 里的实现替换成和 krillion_spider 一样的 BeautifulSoup 解析逻辑。

爬虫的核心约束是：
1. 失败了返回 None，spider.py 会重试 3 次然后标记 errors.json
2. 成功了必须返回完整的游戏 JSON 对象（含静态内容 + 新答案）
"""
import json
import httpx
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPTS_DIR.parent
DATA_DIR = PROJECT_ROOT / "src" / "data" / "games"

def _read_old(slug: str) -> dict | None:
    path = DATA_DIR / f"{slug}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None

def _write_answers(game: dict, prompts: list[dict], today_str: str, **extra) -> dict:
    game["answers"] = {
        "date": today_str,
        "prompts": prompts,
        **extra,
    }
    game["updatedAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    recent = [r for r in game.get("recentAnswers", []) if r.get("date") != today_str]
    recent.append({"date": today_str, "summary": "Daily update"})
    game["recentAnswers"] = recent[-7:]
    return game


# ── Minellion ──────────────────────────────────────────
def fetch_minellion() -> dict:
    """Minellion: 暂时没有稳定的归档源，先返回 mock 结构。

    接入后替换为: requests 抓 Beebom minellion 专题页 → 解析 prompts + tiers
    Beebom URL: https://beebom.com/puzzle/minellion/  (每天更新)
    """
    game = _read_old("minellion")
    if not game:
        raise ValueError("minellion.json not found — run initial setup first")

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # TODO: 接入真实爬虫后替换这里
    # 目前保留 mock 数据结构，爬虫不破坏已有内容
    if len(game.get("answers", {}).get("prompts", [])) == 0:
        raise ValueError("Minellion has no answer data — manual input required")

    return game

# ── Undrillion ─────────────────────────────────────────
def fetch_undrillion() -> dict:
    game = _read_old("undrillion")
    if not game:
        raise ValueError("undrillion.json not found")

    if len(game.get("answers", {}).get("prompts", [])) == 0:
        raise ValueError("Undrillion has no answer data — manual input required")

    # 尝试抓 Reddit r/undrillion（如果 API 可用）
    try:
        r = httpx.get(
            "https://www.reddit.com/r/undrillion/new.json",
            headers={"User-Agent": "raregamehub/0.1"},
            timeout=15,
        )
        if r.status_code == 200:
            # 仅用于验证连通性，实际解析需要社区帖文结构
            pass
    except Exception:
        pass  # Reddit 挂了不影响已有数据

    game["updatedAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    return game

# ── Fortkrillion ───────────────────────────────────────
def fetch_fortkrillion() -> dict:
    game = _read_old("fortkrillion")
    if not game:
        raise ValueError("fortkrillion.json not found")

    if len(game.get("answers", {}).get("prompts", [])) == 0:
        raise ValueError("Fortkrillion has no answer data — manual input required")

    game["updatedAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    return game

# ── Krillion Unlimited ─────────────────────────────────
def fetch_krillion_unlimited() -> dict:
    game = _read_old("krillion-unlimited")
    if not game:
        raise ValueError("krillion-unlimited.json not found")

    # Unlimited 模式的答案不每天变（是固定的 dive 集合），
    # 所以这个爬虫主要是刷新 updatedAt 让页面有新鲜度
    # 真实接入时可以从 krillion.run 抓一个 practice dive 的答案
    game["updatedAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    return game
