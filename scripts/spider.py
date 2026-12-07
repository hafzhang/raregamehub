"""
主调度器：依次抓所有游戏，一个失败不影响其他。
GitHub Actions 每天 05:00 UTC 触发。
"""
import sys
import json
import random
import importlib
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPTS_DIR.parent
DATA_DIR = PROJECT_ROOT / "src" / "data" / "games"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0",
]

def write_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

def load_json(path: Path) -> dict | None:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None

def run_spider(slug: str) -> dict | None:
    """运行单个游戏的爬虫，带重试。"""
    for attempt in range(3):
        try:
            module = importlib.import_module(f"{slug}_spider")
            data = module.fetch_today()
            # 校验
            validate(data, slug)
            print(f"  ✅ {slug}: {len(data.get('answers', {}).get('prompts', []))} prompts")
            return data
        except Exception as e:
            print(f"  ⚠️  {slug} attempt {attempt+1} failed: {e}", file=sys.stderr)
            if attempt < 2:
                import time
                time.sleep(60 * (attempt + 1))  # 60s, 120s 等待
    return None

def validate(data: dict, slug: str):
    """基础校验：prompts 数量、每个有答案、有 gem。"""
    answers = data.get("answers", {})
    prompts = answers.get("prompts", [])

    if len(prompts) == 0:
        raise ValueError("No prompts found")
    if len(prompts) != 7:
        print(f"  ⚠️  Warning: expected 7 prompts, got {len(prompts)}", file=sys.stderr)

    for i, p in enumerate(prompts):
        p_answers = p.get("answers", [])
        if not p_answers:
            print(f"  ⚠️  Warning: prompt {i+1} has no answers", file=sys.stderr)
        # 至少有 One in a Krillion / Mythic tier
        tier_names = [a.get("tier", "") for a in p_answers]
        has_gem = any("krillion" in t.lower() or "mythic" in t.lower() or "gem" in t.lower() for t in tier_names)
        if not has_gem and len(p_answers) > 3:
            print(f"  ⚠️  Warning: prompt {i+1} may be missing gem tier", file=sys.stderr)

def main():
    slugs = ["krillion", "krillion-unlimited", "minellion", "undrillion", "fortkrillion"]
    errors = {}

    print(f"🕷️  Spider run at {datetime.now(timezone.utc).isoformat()}")

    for slug in slugs:
        print(f"\n→ {slug}")
        data = run_spider(slug)
        if data:
            write_json(DATA_DIR / f"{slug}.json", data)
        else:
            errors[slug] = "All 3 attempts failed"
            # 保留旧文件不覆盖

    # 写 errors.json（如果有错误）
    if errors:
        error_path = SCRIPTS_DIR / "errors.json"
        write_json(error_path, {
            "errors": errors,
            "time": datetime.now(timezone.utc).isoformat(),
        })
        print(f"\n❌ Errors: {errors}", file=sys.stderr)
        sys.exit(1)
    else:
        # 清除旧 errors.json
        err = SCRIPTS_DIR / "errors.json"
        if err.exists():
            err.unlink()
        print("\n✅ All spiders succeeded")
        sys.exit(0)

if __name__ == "__main__":
    main()
