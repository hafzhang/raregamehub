# 自动爬虫方案（每日答案抓取）

> 对齐 `product.md` 的核心约束：**答案错了比更新慢更致命**。这份文档的重点是"对"的保证，不是"能跑得通"。
>
> 所有爬虫代码放在 `scripts/` 目录，和站点构建解耦。

---

## 一、数据源清单（按可信度排序）

### 1.1 主数据源 — 第三方答案归档站

这些站专门汇总每日游戏答案，页面结构稳定，是我们爬虫的首选。

| 游戏 | 主数据源 | URL 模式 | 抓取时机 |
|---|---|---|---|
| Krillion | **krillion.run** | `https://krillion.run/answers/dive-{n}/` | 纽约时间午夜后 30 分钟（Dive 关闭后才出答案） |
| Krillion Unlimited | krillion.run 同站 | 归档在同一个站里 | 和主 Dive 同时 |
| Minellion | **mineilliongame.com** / Beebom 专题 | 每个 Dig 一个页面 | UTC 午夜后 30 分钟 |
| Undrillion | 社区 Reddit r/undrillion 或 Discord | 无固定站，需轮询 Reddit | 最不稳定，容易抓不到 |
| Fortkrillion | 社区聚合站 | 同上 | 同上 |

**为什么不直接爬游戏官方站？**
- Krillion 官方站 `krillion.game` 是 SPA，答案在玩家全部玩完后才在 post-game 页面展示，爬虫直接 curl 拿不到。
- Minellion 官方站的答案需要登录/玩完才能看到，技术成本高。
- 第三方归档站已经把答案整理成清晰的 HTML，省了我们自己从原始游戏里提取的麻烦。

### 1.2 备用数据源（交叉验证）

每个游戏准备 1~2 个备用源，如果主源挂了或答案缺失，用备用源补齐：

| 主源 | 备用源 |
|---|---|
| krillion.run | Reddit r/krillion → 每日固定帖会有答案整理 |
| mineilliongame.com | Beebom 的 Minellion 专题页（它每天更新） |

### 1.3 最终兜底 — 人工录入

如果所有爬虫都失败，准备一个简单的 JSON 表单（Vercel Forms 或飞书多维表格），手动填答案数据。**爬虫失败必须触发告警**，不能默默跳过。

---

## 二、技术选型

| 项目 | 选型 | 理由 |
|---|---|---|
| 语言 | **Python 3.11** | 生态成熟，requests + BeautifulSoup 足够；GitHub Actions 支持好 |
| HTTP 请求 | `httpx` 替代 `requests` | 更快，支持 HTTP/2，超时控制更灵活 |
| HTML 解析 | `BeautifulSoup4` | 足够应对归档站的静态 HTML 结构 |
| 如果目标是 SPA | `playwright` 按需 | 只有当 krillion.run 这种站变成 SPA 才启用；日常不用，慢 |
| 速率限制 | 每个请求间隔 2 秒 + 随机 0~1 秒抖动 | 避免被 Cloudflare 封 IP |
| User-Agent 池 | 5 个桌面浏览器 UA 轮询 | 伪装成真实浏览器 |
| 输出格式 | 直接写 `src/data/games/{slug}.json` | 和产品方案的数据层对齐 |

---

## 三、抓取流程（以 Krillion 为例）

### 3.1 spider.py —— 主调度器

```python
# scripts/spider.py
"""
每天 05:00 UTC（纽约午夜后）触发。
依次抓 5 个游戏，每个独立 try-except，一个挂了不影响其他。
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
DATA_DIR = SCRIPTS_DIR.parent / "src" / "data" / "games"

def run_all():
    results = {}
    errors = []

    for slug in ["krillion", "krillion-unlimited", "minellion", "undrillion", "fortkrillion"]:
        try:
            module = __import__(f"{slug}_spider")
            data = module.fetch_today()  # 返回完整的游戏 JSON 对象
            results[slug] = data
            write_json(DATA_DIR / f"{slug}.json", data)
        except Exception as e:
            errors.append(f"{slug}: {e}")
            # 一个游戏失败不影响其他，继续下一个

    if errors:
        # 写告警日志 + 退出码非零 → GitHub Actions 标红
        print("ERRORS:", errors)
        # 但仍然返回 0，让已经抓到的游戏能触发构建
        # 同时写一份 error.json 让 diff_check 识别
        write_json(SCRIPTS_DIR / "errors.json", {"errors": errors, "time": datetime.now(timezone.utc).isoformat()})

    return results

if __name__ == "__main__":
    run_all()
```

### 3.2 krillion_spider.py —— Krillion 专用爬虫

这是最复杂的一个，因为 krillion.run 需要先找到今天的 Dive 编号。

```python
# scripts/krillion_spider.py
"""
Krillion 爬虫：从 krillion.run 抓当日答案。
步骤：
1. 访问 krillion.run 首页，提取最新 Dive 编号（找到第一个 answers/dive-{n}/ 链接）
2. 访问该 Dive 页面，解析 7 个 prompt
3. 每个 prompt 下解析 6 个 tier（Plankton 10 → One in a Krillion 100）
4. 返回完整的游戏 JSON 对象
"""

import httpx
from bs4 import BeautifulSoup
import re
from datetime import datetime, timezone
import json

BASE_URL = "https://krillion.run"
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
]

TIER_NAMES = {
    "plankton": "Plankton",
    "too clever": "Too Clever",
    "schooler": "Schooler",
    "rare": "Rare",
    "deep cut": "Deep Cut",
    "one in a krillion": "One in a Krillion",
}

def _client():
    return httpx.Client(
        headers={"User-Agent": random.choice(USER_AGENTS)},
        timeout=httpx.Timeout(30, connect=10),
        follow_redirects=True,
    )

def _find_latest_dive_number(html: str) -> int:
    """从首页提取最新 Dive 编号。"""
    soup = BeautifulSoup(html, "html.parser")
    # 找所有 /answers/dive-{n}/ 链接，取最大 n
    dive_links = soup.find_all("a", href=re.compile(r"/answers/dive-(\d+)/"))
    numbers = [int(re.search(r"dive-(\d+)", a["href"]).group(1)) for a in dive_links]
    return max(numbers) if numbers else None

def _parse_dive_page(html: str) -> dict:
    """解析 Dive 详情页，返回 7 个 prompt 的答案结构。"""
    soup = BeautifulSoup(html, "html.parser")
    prompts = []

    # Dive 页面结构：
    # <h3>1. Name an animal whose name starts with K</h3>
    # <h4>One in a Krillion (100)</h4> → <ul><li><strong>Kouprey</strong> ...
    # <h4>Plankton (10)</h4> → <p>Kangaroo · Koala · ...

    prompt_sections = soup.find_all("h3")  # 每个 prompt 的标题
    for h3 in prompt_sections:
        prompt_text = h3.get_text().strip()
        # 去掉开头的 "1. " 编号
        prompt_text = re.sub(r"^\d+\.\s*", "", prompt_text)

        prompt_data = {
            "prompt": prompt_text,
            "answers": [],
        }

        # 找这个 h3 下面直到下一个 h3 之间的所有 h4（tier 标题）
        next_el = h3.find_next_sibling()
        current_tier = None
        tier_points = 0

        while next_el and next_el.name != "h3":
            if next_el.name == "h4":
                tier_text = next_el.get_text().strip().lower()
                for key, name in TIER_NAMES.items():
                    if key in tier_text:
                        current_tier = name
                        # 提取分数：(100) → 100
                        pts_match = re.search(r"\((\d+)\)", next_el.get_text())
                        tier_points = int(pts_match.group(1)) if pts_match else 0
                        break
            elif next_el.name in ("ul", "p", "div") and current_tier:
                # 收集这个 tier 下的所有答案
                text = next_el.get_text().strip()
                answers_raw = re.split(r"[·,\n]+", text)
                for ans in answers_raw:
                    ans = ans.strip().rstrip(".")
                    if ans and len(ans) < 100:
                        prompt_data["answers"].append({
                            "text": ans,
                            "tier": current_tier,
                            "points": tier_points,
                        })

            next_el = next_el.find_next_sibling()

        prompts.append(prompt_data)

    return {"prompts": prompts}

def fetch_today() -> dict:
    """主入口：抓今天的 Krillion 答案，返回完整 JSON 对象。"""
    client = _client()

    # Step 1: 找最新 Dive 编号
    resp = client.get(BASE_URL)
    resp.raise_for_status()
    latest_num = _find_latest_dive_number(resp.text)
    if not latest_num:
        raise ValueError("找不到 Dive 编号")

    # Step 2: 抓 Dive 详情页
    dive_url = f"{BASE_URL}/answers/dive-{latest_num}/"
    resp2 = client.get(dive_url)
    resp2.raise_for_status()
    answers_data = _parse_dive_page(resp2.text)

    # Step 3: 组装完整游戏数据
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # 先读旧的 JSON，保留静态内容（玩法、FAQ、tips），只更新 answers 和 updatedAt
    import json
    from pathlib import Path
    data_dir = Path(__file__).parent.parent / "src" / "data" / "games"
    old_file = data_dir / "krillion.json"

    if old_file.exists():
        with open(old_file) as f:
            game_data = json.load(f)
        game_data["answers"] = {
            "date": today_str,
            "diveNumber": latest_num,
            "sourceUrl": dive_url,
            **answers_data,
        }
        game_data["updatedAt"] = datetime.now(timezone.utc).isoformat()
        # recentAnswers 把今天加进去，去掉 7 天前的
        game_data["recentAnswers"].append({
            "date": today_str,
            "diveNumber": latest_num,
        })
        game_data["recentAnswers"] = game_data["recentAnswers"][-7:]
    else:
        # 首次运行，返回骨架 + 新答案
        game_data = {
            "slug": "krillion",
            "name": "Krillion",
            "officialUrl": "https://krillion.game",
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            "answers": {
                "date": today_str,
                "diveNumber": latest_num,
                "sourceUrl": dive_url,
                **answers_data,
            },
            "recentAnswers": [{"date": today_str, "diveNumber": latest_num}],
            # 静态内容（首次先放占位，后面手动填）
            "content": {
                "howToPlay": "<p>TO BE FILLED</p>",
                "rules": "<p>TO BE FILLED</p>",
                "modes": "<p>TO BE FILLED</p>",
                "tips": ["TO BE FILLED"],
                "faq": [{"q": "TO BE FILLED", "a": "TO BE FILLED"}],
            },
        }

    client.close()
    return game_data
```

### 3.3 爬虫的"对"保障

#### 交叉验证（如果有时间做）

每个游戏如果有两个数据源，爬虫跑完后对比：

```python
# 在 diff_check.py 里
def cross_validate(primary_answers, backup_answers):
    """对比主源和备用源的答案，不一致则标记 ERROR。"""
    # 简化版：对比每个 prompt 的 One in a Krillion（100 分那个）是否一致
    for p_idx, p in enumerate(primary_answers["prompts"]):
        primary_gem = next((a for a in p["answers"] if a["points"] == 100), None)
        backup_p = backup_answers["prompts"][p_idx] if p_idx < len(backup_answers["prompts"]) else None
        backup_gem = next((a for a in backup_p["answers"] if a["points"] == 100), None) if backup_p else None

        if primary_gem and backup_gem and primary_gem["text"].lower() != backup_gem["text"].lower():
            log.warning(f"Prompt {p_idx+1} GEM 不一致: {primary_gem['text']} vs {backup_gem['text']}")
```

#### 基础校验（必须做）

爬虫跑完后，输出文件必须通过以下检查，否则构建失败：

| 检查项 | 规则 |
|---|---|
| prompts 数量 | 必须是 7 个 |
| 每个 prompt 至少有 1 个答案 | 不能某个 prompt 抓空 |
| 必须有 100 分的 One in a Krillion | 每个 prompt 都应该有 |
| 答案文本不含 HTML 标签 | 清理干净 |
| today_str 和系统日期一致 | 防止爬了旧 Dive |
| 至少有 3 个 tier 的答案 | 不能只有 Plankton |

---

## 四、diff_check.py —— 答案变更检测 + 历史快照

```python
# scripts/diff_check.py
"""
爬虫跑完后执行：
1. 对比今天的答案 vs 昨天的，检测游戏今天有没有更新
2. 如果更新了 → 写入 daily-history.json 快照
3. 如果没更新（连续 N 天相同）→ 告警（可能游戏停更了，或者我们爬错了）
4. 如果 errors.json 存在 → 返回非零退出码，让 GitHub Actions 发告警
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
DATA_DIR = SCRIPTS_DIR.parent / "src" / "data"

def check():
    # 1. 如果有爬虫报错，直接退出
    errors_file = SCRIPTS_DIR / "errors.json"
    if errors_file.exists():
        print("⚠️ 爬虫报错，跳过 commit 但发告警")
        sys.exit(1)

    # 2. 逐个游戏检查答案是否变化
    history_file = DATA_DIR / "daily-history.json"
    history = json.loads(history_file.read_text()) if history_file.exists() else {}

    changed = []
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for game_file in (DATA_DIR / "games").glob("*.json"):
        slug = game_file.stem
        game_data = json.loads(game_file.read_text())
        today_prompts = game_data.get("answers", {}).get("prompts", [])

        if not today_prompts:
            print(f"⚠️ {slug}: 今天没有答案数据")
            continue

        # 取历史里最近一个快照对比
        game_history = history.get(slug, [])
        last = game_history[-1] if game_history else None

        if last and last.get("prompts") == today_prompts:
            print(f"⏸️ {slug}: 答案和上次一样，游戏可能没更新")
            # 不算 error，但记日志
        else:
            changed.append(slug)
            # 写快照
            game_history.append({
                "date": today_str,
                "prompts": today_prompts,
            })
            # 只保留最近 30 天
            history[slug] = game_history[-30:]

    # 3. 写回 history
    history_file.write_text(json.dumps(history, indent=2, ensure_ascii=False))

    if changed:
        print(f"✅ 已更新: {changed}")
    else:
        print("⚠️ 所有游戏今天都没新答案 —— 可能是时间错了，也可能游戏停更了")
        # 这种情况不阻止 build，但要提醒人工检查

if __name__ == "__main__":
    check()
```

---

## 五、失败重试与人工兜底

### 5.1 三级重试策略

```
第 1 次尝试（主源） → 失败？
  │
  ├─ 等 60 秒 → 第 2 次（主源，换 UA）
  │               │ 失败？
  │               ├─ 等 120 秒 → 第 3 次（换备用源）
  │               │               │ 失败？
  │               │               └─ 写 errors.json → 退出码 1 → 告警
  │               └─ 成功 → 继续
  └─ 成功 → 继续
```

### 5.2 告警通道

GitHub Actions 失败 → 飞书 Webhook：

```yaml
# .github/workflows/daily-update.yml 的 notification 步骤
- name: Notify failure
  if: failure()
  run: |
    curl -X POST ${{ secrets.FEISHU_WEBHOOK }} \
      -d '{"msgtype":"text","text":{"content":"🚨 RareGameHub 爬虫失败，查看 Actions logs"}}'
```

### 5.3 人工录入兜底

准备一个简单的手动录入方案：

1. 在 `src/data/games/manual-inputs/` 下放一个 `template.json`，里面只有 prompts 结构
2. 如果爬虫失败，人手动填一份 `krillion-fallback.json`
3. 在 `spider.py` 里加一个 fallback 检查：如果爬虫没抓到但手动文件存在，就用手动数据，同时在 `updatedAt` 里加 `" (manual)"` 标记

---

## 六、GitHub Actions Workflow

```yaml
# .github/workflows/daily-update.yml
name: Daily Game Answers Update

on:
  schedule:
    # 纽约时间午夜 = UTC 05:00；等 Dive 关闭后再爬
    - cron: "5 5 * * *"
  workflow_dispatch:  # 也支持手动触发

jobs:
  scrape-and-build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"
          cache: "pip"

      - run: pip install httpx beautifulsoup4 playwright

      - name: Run spider
        run: python scripts/spider.py

      - name: Diff check
        id: diff
        run: python scripts/diff_check.py
        # diff_check 即使检测到没变化也不阻止 commit
        continue-on-error: true

      - name: Commit and push if changed
        run: |
          git config user.name "Bot"
          git config user.email "bot@raregamehub.com"
          git add src/data/ scripts/errors.json -A
          git diff --staged --quiet || (git commit -m "📅 daily update: $(date -u +%Y-%m-%d)" && git push)

      - name: Notify on failure
        if: failure()
        run: |
          curl -X POST ${{ secrets.FEISHU_WEBHOOK }} \
            -H 'Content-Type: application/json' \
            -d '{"msgtype":"text","text":{"content":"🚨 RareGameHub 爬虫/构建失败！Actions: ${{ github.run_url }}"}}'
```

**为什么爬虫写在同一个 workflow 里？** 因为爬虫跑完直接写仓库文件，Vercel 监听 push 自动重建，省去了爬虫单独部署服务器。

---

## 七、爬虫维护清单（上线后）

爬虫最容易死的地方是**目标站改了页面结构**。建立一个维护机制：

| 频率 | 做什么 |
|---|---|
| 每次 workflow 跑完 | 看 Actions 日志，有没有 ERROR |
| 每周一 | 手动打开 krillion.run 的最新 Dive 页，对比爬虫输出的 JSON，tier 分类是否正确 |
| 每月 | 跑一次 `scripts/structure_check.py`：curl 目标站首页，检查关键选择器（`h3.prompt-title`、`h4.tier-name` 等）是否还存在 |
| 如果目标站改版 | 先把新 HTML 存一份到 `scripts/tests/`，改 selector 后跑一次手动测试，再 merge |

### 结构变化检测脚本（structure_check.py）

```python
# scripts/structure_check.py
"""
快速检测目标站关键 HTML 元素是否还存在。
每月跑一次，避免爬虫在无人察觉的情况下静默失败。
"""

import httpx
from bs4 import BeautifulSoup

def check_krillion_run():
    r = httpx.get("https://krillion.run/answers/dive-1/", headers={"User-Agent": "Mozilla/5.0"})
    soup = BeautifulSoup(r.text, "html.parser")

    checks = {
        "h3 prompt title": bool(soup.find("h3")),
        "h4 tier name": bool(soup.find("h4")),
        "One in a Krillion marker": "One in a Krillion" in r.text,
        "Plankton tier": "Plankton" in r.text,
        "answer bullet list": bool(soup.find("ul")),
    }

    for name, ok in checks.items():
        status = "✅" if ok else "❌ CHANGED"
        print(f"  {status} {name}")

if __name__ == "__main__":
    print("krillion.run structure:")
    check_krillion_run()
```

---

## 八、爬虫禁区

和产品方案的禁区对应：

| 禁止 | 理由 |
|---|---|
| 爬需要登录才能看的页面 | 涉及账号安全，也违反目标站 ToS |
| 用目标站 API（如果有公开的）做商用 | 游戏开发商可能有条款禁止 |
| 爬全量历史答案一次塞进我们站 | product.md 明确禁止批量日期页；我们只抓"今天"的 |
| 答案有误但不校验就上线 | 这是最致命的错误。宁可 build fail，也不能让错答案出现在线上 |
| 爬虫代码写死选择器不做检测 | 目标站一周改一次 class 名，你不检测就是瞎子 |
