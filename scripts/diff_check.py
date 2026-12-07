"""
爬虫跑完后执行：
1. 如果 errors.json 存在 → 返回非零退出码（告警）
2. 对比今天的答案 vs 历史快照，写 history
3. 如果答案没变化（连续 N 天相同）→ 提醒
"""
import sys
import json
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPTS_DIR.parent
DATA_DIR = PROJECT_ROOT / "src" / "data"
GAMES_DIR = DATA_DIR / "games"

def main():
    # 1. 爬虫是否报错
    errors_file = SCRIPTS_DIR / "errors.json"
    if errors_file.exists():
        print("❌ errors.json found — spider failed today")
        err = json.loads(errors_file.read_text())
        print(f"   Details: {json.dumps(err, indent=2)}")
        sys.exit(1)

    # 2. 载入历史
    history_file = DATA_DIR / "daily-history.json"
    history = {}
    if history_file.exists():
        history = json.loads(history_file.read_text())

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    changed = []

    for game_file in GAMES_DIR.glob("*.json"):
        slug = game_file.stem
        game_data = json.loads(game_file.read_text())
        today_prompts = game_data.get("answers", {}).get("prompts", [])

        if not today_prompts:
            print(f"⚠️  {slug}: no answer data")
            continue

        game_history = history.get(slug, [])
        last = game_history[-1] if game_history else None

        if last and last.get("prompts") == today_prompts:
            print(f"⏸️  {slug}: same as last time (game may not have updated)")
        else:
            changed.append(slug)
            game_history.append({"date": today_str, "prompts": today_prompts})
            history[slug] = game_history[-30:]  # 只保留 30 天

    history_file.write_text(json.dumps(history, indent=2, ensure_ascii=False))

    if changed:
        print(f"✅ Updated: {', '.join(changed)}")
    else:
        print("⚠️  No games changed today — investigate!")

    sys.exit(0)

if __name__ == "__main__":
    main()
