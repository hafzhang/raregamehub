# RareGameHub 产品方案（技术实现）

> 对齐 `product.md` 内容方案里的所有硬约束，这份文档回答"站怎么搭、每天怎么自动更"两个问题。
域名：[raregamehub.com](https://raregamehub.com)
---

## 一、技术栈选型

| 层 | 选型 | 理由 |
|---|---|---|
| 静态站点生成 | **Astro 4.x** | SSG 输出纯 HTML，答案天然在源码里（满足"不许 JS 填充"）；模板组件化，8 个页面只写一套模板；内置 sitemap / MDX / 结构化数据支持。对标站 minellion.org 就是 SSG。 |
| 样式 | **Tailwind CSS 3** | 写得快、构建后 CSS 体积小。 |
| 数据层 | **JSON 文件** 放在 `src/data/games/` | 每个游戏一个 `{slug}.json`，爬虫写这里，构建时读。比数据库轻，对新站足够。 |
| 自动部署 | **GitHub + GitHub Actions + Vercel** | Actions schedule 每天 00:00 跑爬虫，结果提交回仓库 → 触发 Vercel 重建。零服务器运维。 |
| 爬虫运行 | Python 3.11（独立脚本，放 `scripts/`） | 爬虫和站点代码解耦，方便单独调试和扩展。 |

**为什么不用 Next.js / Nuxt.js？** 都能做 SSR 但新站不需要。Astro 输出的 HTML 文件里，`<main>` 里直接有完整内容，Google 爬进来就是满的，不是空壳。CDN 层面也更简单。

---

## 二、项目目录结构

```
raregamehub/
├── astro.config.mjs
├── tailwind.config.mjs
├── package.json
├── public/
│   └── robots.txt
├── src/
│   ├── components/
│   │   ├── GamePage.astro          # 游戏内页通用模板（10 模块顺序写死）
│   │   ├── AnswerBlock.astro       # 当日答案块（含 spoiler 折叠）
│   │   ├── RecentAnswers.astro     # 最近 7 天折叠列表
│   │   ├── StructuredData.astro    # 统一输出 VideoGame / HowTo / FAQPage / BreadcrumbList
│   │   ├── Breadcrumb.astro
│   │   └── Footer.astro
│   ├── layouts/
│   │   └── Base.astro              # head + nav + footer + 全局结构化数据
│   ├── pages/
│   │   ├── index.astro             # 首页
│   │   ├── krillion-answers/
│   │   │   └── index.astro         # Krillion 主答案页
│   │   ├── krillion-unlimited/
│   │   │   └── index.astro
│   │   ├── minellion/
│   │   │   └── index.astro
│   │   ├── undrillion/
│   │   │   └── index.astro
│   │   ├── fortkrillion/
│   │   │   └── index.astro
│   │   ├── how-to-play/
│   │   │   └── index.astro
│   │   ├── archive/
│   │   │   └── index.astro
│   │   └── legal/                  # 4 个法务页
│   │       ├── privacy/
│   │       ├── terms/
│   │       ├── dmca/
│   │       └── about/
│   ├── data/
│   │   ├── site.json               # 站点元信息（TD、品牌、域名）
│   │   ├── games/                  # 每个游戏一个 JSON，爬虫写入
│   │   │   ├── krillion.json
│   │   │   ├── krillion-unlimited.json
│   │   │   ├── minellion.json
│   │   │   ├── undrillion.json
│   │   │   └── fortkrillion.json
│   │   └── daily-history.json       # 最近 30 天所有游戏的答案快照
│   └── styles/
│       └── global.css
├── scripts/                        # 爬虫 + 每日更新
│   ├── spider.py                   # 主入口：依次抓所有游戏
│   ├── krillion_spider.py
│   ├── minellion_spider.py
│   ├── undrillion_spider.py
│   └── diff_check.py               # 对比新旧答案，检测是否有更新
└── .github/workflows/
    └── daily-update.yml            # 每天 00:00 触发爬虫 → 提交 → Vercel 重建
```

---

## 三、页面模板怎么写

### 3.1 GamePage.astro —— 游戏内页模板

product.md 第二节规定的 **10 个模块顺序写死在组件里**，每个游戏页传不同的 `game` 数据进来就渲染。

```astro
---
import AnswerBlock from './AnswerBlock.astro';
import RecentAnswers from './RecentAnswers.astro';
import StructuredData from './StructuredData.astro';
import Breadcrumb from './Breadcrumb.astro';
import Footer from './Footer.astro';

const { game } = Astro.props;
const today = new Date();
const dateStr = today.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' });
---

<Base title={game.seo.title} description={game.seo.description}>
  <Breadcrumb items={[{ label: 'Home', href: '/' }, { label: game.name }]} />

  <!-- 模块 1: H1 -->
  <h1>{game.name} Answer Today ({dateStr})</h1>
  <p class="text-sm text-gray-500">Last updated: {game.updatedAt}</p>

  <!-- 模块 2: 当日答案块 —— 必须在首屏内 -->
  <AnswerBlock game={game} />

  <!-- 模块 3: 怎么玩 -->
  <section>
    <h2>How to Play {game.name}</h2>
    <p set:html={game.content.howToPlay} />
  </section>

  <!-- 模块 4: 规则 / 稀有度 -->
  <section>
    <h2>Scoring & Rarity Explained</h2>
    <p set:html={game.content.rules} />
  </section>

  <!-- 模块 5: 模式说明 -->
  <section>
    <h2>Game Modes</h2>
    <p set:html={game.content.modes} />
  </section>

  <!-- 模块 6: 怎么拿高分 -->
  <section>
    <h2>Tips & Strategies for High Scores</h2>
    <ul>
      {game.content.tips.map(t => <li>{t}</li>)}
    </ul>
  </section>

  <!-- 模块 7: 最近 7 天答案（折叠） -->
  <RecentAnswers game={game} />

  <!-- 模块 8: 更多每日游戏（内链） -->
  <section>
    <h2>More Daily Rare Games</h2>
    <ul>
      <li><a href="/krillion-answers/">Krillion</a></li>
      <li><a href="/minellion/">Minellion</a></li>
      <li><a href="/undrillion/">Undrillion</a></li>
    </ul>
    <li><a href="/">See all games →</a></li>
  </section>

  <!-- 模块 9: FAQ -->
  <section>
    <h2>Frequently Asked Questions</h2>
    <div class="faq">
      {game.content.faq.map(q => (
        <details>
          <summary>{q.q}</summary>
          <p>{q.a}</p>
        </details>
      ))}
    </div>
  </section>

  <!-- 模块 10: 页脚免责声明 -->
  <Footer />

  <!-- 结构化数据统一输出 -->
  <StructuredData type="game" game={game} />
</Base>
```

**关键设计**：游戏的玩法、规则、Tips、FAQ 这些"静态内容"（不会每天变的）写在 JSON 数据里，爬虫只负责更新 **当日答案块** 和 **updatedAt 时间戳**。这样每天构建时，模板不变、内容只换了 2 个地方，SEO 上就是"页面有新鲜度"。

### 3.2 JSON 数据结构（每个游戏一个文件）

```json
{
  "slug": "krillion",
  "name": "Krillion",
  "officialUrl": "https://krillion.game",
  "seo": {
    "title": "Krillion Answer Today (Dec 7) — Hints, Score & Rare Pick Guide",
    "description": "Find today's Krillion Daily Dive answers for all 7 prompts, learn the rarity scoring, and get high-score tips.",
    "h1Base": "Krillion Answer Today"
  },
  "updatedAt": "2026-12-07T00:05:00+08:00",
  "answers": {
    "date": "2026-12-07",
    "prompts": [
      {
        "index": 1,
        "prompt": "Name a species of great ape",
        "answers": [
          { "text": "Bonobo", "tier": "Legendary", "depth": 37.9 },
          { "text": "Gorilla", "tier": "Rare", "depth": 12.4 },
          { "text": "Chimpanzee", "tier": "Common", "depth": 2.1 }
        ]
      }
      // ... 7 prompts
    ]
  },
  "recentAnswers": [
    { "date": "2026-12-06", "summary": "Great ape, ocean trench, ..." },
    { "date": "2026-12-05", "summary": "..." }
    // 7 天
  ],
  "content": {
    "howToPlay": "<p>Press Begin descent to get today's 7 prompts...</p>",
    "rules": "<p>Krillion uses ocean depth to show rarity...</p>",
    "modes": "<p>Daily Dive (reset NY midnight) + Unlimited + Themed Packs...</p>",
    "tips": [
      "Open hints early — they cost nothing and reveal tiers",
      "Type fast — 25 seconds per prompt",
      "Skip instead of guessing wrong — misses add zero depth but don't cost you"
    ],
    "faq": [
      { "q": "What is Krillion?", "a": "Krillion is a daily trivia game..." },
      { "q": "Is Krillion free?", "a": "Yes, it's completely free..." },
      { "q": "How many prompts per day?", "a": "Every day has exactly 7 prompts..." }
    ]
  }
}
```

### 3.3 首页模板（index.astro）

首页是"品类入口 + 游戏卡片矩阵 + 每日小知识"，不放任何具体游戏词（避免抢内页排名）。

**首页不应该做的事**：不要把每个游戏的当日答案抄到首页——首页是入口，内页才是承接搜索词的地方。用户搜"krillion answer today"应该进 `/krillion-answers/`，而不是首页。

---

## 四、结构化数据（Schema.org）

每个页面都要输出四种结构化数据，**统一在 StructuredData.astro 组件里生成**，避免每个模板各写一份。

```json-ld
// VideoGame —— 告诉 Google 这是个游戏相关页面
{
  "@context": "https://schema.org",
  "@type": "VideoGame",
  "name": "Krillion",
  "url": "https://raregamehub.com/krillion-answers/",
  "description": "...",
  "offers": { "@type": "Offer", "price": "0", "priceCurrency": "USD" },
  "inLanguage": "en"
}

// HowTo —— 怎么玩的步骤
{
  "@type": "HowTo",
  "name": "How to Play Krillion",
  "step": [
    { "@type": "HowToStep", "position": 1, "text": "Press Begin descent" },
    { "@type": "HowToStep", "position": 2, "text": "Type your answer within 25 seconds" }
  ]
}

// FAQPage —— FAQ 模块
{ "@type": "FAQPage", "mainEntity": [...] }

// BreadcrumbList —— 面包屑
{ "@type": "BreadcrumbList", "itemListElement": [...] }
```

**首页额外加**：WebSite + Organization。

**怎么生成**：组件接收 `game` 数据，用 JSON-LD 格式 `<script type="application/ld+json">` 输出。Astro 会把它原样插进 HTML head 或 body，Google 一眼就能读到。

---

## 五、每日更新流水线（核心）

```
[每天 00:00 触发]
     │
     ▼
┌──────────────────────┐
│ GitHub Actions       │
│  schedule:           │
│    cron: "0 16 * * *"│  ← UTC 00:00 = 北京 08:00？不，游戏重置纽约午夜 = UTC 05:00
└─────────┬────────────┘
          │ 跑 Python 爬虫
          ▼
┌──────────────────────┐
│ scripts/spider.py    │
│  ├─ krillion_spider  │ → 更新 krillion.json 的 answers 和 updatedAt
│  ├─ minellion_spider │ → 更新 minellion.json
│  ├─ undrillion_spider│ → 更新 undrillion.json
│  └─ fortkrillion...  │ → 更新 fortkrillion.json
└─────────┬────────────┘
          │
          ▼
┌──────────────────────┐
│ diff_check.py        │ → 对比新答案 vs daily-history.json 里昨天的
│                      │ → 如果没变化（游戏没更新），跳过 commit
│                      │ → 如果变化了，写 daily-history.json 快照
└─────────┬────────────┘
          │ git commit + push
          ▼
┌──────────────────────┐
│ Vercel 自动重建      │
│  astro build         │
│ → 输出 dist/ 静态文件│
│ → 部署到 CDN         │
└──────────────────────┘
```

**为什么用 GitHub Actions 而不是自己买服务器？**
- 免费（每月 2000 分钟，这个流水线一次 3 分钟，每天一次 = 90 分钟）
- 不用维护服务器、不用装 cron
- 日志和失败通知在 GitHub 上直接能看，还能配飞书/邮件告警

**关键时间点**：Krillion 在纽约时间午夜（UTC 05:00）重置。所以 cron 应该是 `0 5 * * *`（UTC），爬虫等游戏更新完再抓，确保拿到最新答案。

---

## 六、TDK 写法规则（对齐 product.md 第三节）

写一个 `scripts/seo_check.py` 在构建前跑一遍，自动检测以下问题，如果不通过就失败：

| 检查项 | 规则 |
|---|---|
| 首页 Title | 只能有品牌词 + 品类词，不能出现任何具体游戏名 |
| 内页 Title | 必须同时包含 slug 关键词 + "Answer Today" |
| Description | 140~160 字符；不能和首页 Description 超过 30% 相似度 |
| 正文词数 | 每页 `<main>` 里的文本 ≥ 600 词，否则 build 失败 |
| H1 | 一个页面只能有一个 |
| 答案位置 | 检查 HTML 里是否能直接搜到"今日答案"文本，确保不是 JS 渲染 |

**不 Keywords 标签**，SEO 界早就无视了，写了反而是噪音。

---

## 七、部署与监控

### 7.1 部署

Vercel 免费版足够新站用：
- 自动 HTTPS
- 全球 CDN
- 预渲染页面边缘缓存
- 每个 commit 一个 preview URL（方便 QA）

域名 raregamehub.com 在 Vercel 里点一下"Add Domain"就能绑，自动配好 DNS 和 Let's Encrypt。

### 7.2 必须加的监控

| 监控点 | 方式 |
|---|---|
| 爬虫有没有成功跑完 | GitHub Actions status badge 挂在 README，失败发飞书告警 |
| 答案有没有更新 | diff_check.py 每次生成 diff，如果连续 3 天没变化，告警 |
| 页面能不能被 Google 读到 | 每个游戏页每周用 Google URL Inspection Tool 检查一次（或用 API 自动化） |
| 有没有收录 | GSC 每天导出一次 sitemap 索引状态，连续 7 天无新页面收录 → 告警 |

### 7.3 robots.txt 和 sitemap

```
# public/robots.txt
User-agent: *
Allow: /
Disallow: /archive/2025/   # 旧归档可限

Sitemap: https://raregamehub.com/sitemap-index.xml
```

Astro 的 `@astrojs/sitemap` 插件自动生成 sitemap，不用手写。

---

## 八、第 1 周落地清单（D1~D7）

| 天 | 做什么 | 交付物 |
|---|---|---|
| D1 | Astro 项目初始化 + 搭目录结构 + Tailwind 配置 | 能 `astro dev` 跑起来 |
| D2 | 写 GamePage.astro + Base.astro + 首页模板 + StructuredData.astro | 本地能渲染 8 个页面 |
| D3 | 写 krillion.json 等 5 个游戏的数据文件（先填 mock 内容）+ 4 个法务页 | 本地能 build 出完整站点 |
| D4 | 写 krillion_spider.py（先搞定一个游戏）+ diff_check.py | 爬虫能自动填 krillion.json |
| D5 | GitHub Actions workflow + Vercel 部署 + 域名绑定 | 线上能访问 raregamehub.com |
| D6 | GSC 验证 + sitemap 提交 + 3 个核心页请求收录 | GSC 里能看到站点 |
| D7 | 补完剩余 4 个游戏的爬虫 + 飞书告警配置 | 流水线完整跑通一天 |

---

## 九、禁区（技术版）

product.md 第十节的禁区翻译成技术约束：

| 禁止 | 技术上怎么防 |
|---|---|
| 抄文案 | 爬虫只抓游戏官方答案数据，玩法/FAQ/规则全部自己写（AI 写但人工过一遍原创度） |
| 把答案放前端渲染 | 构建后跑 `grep -c "今日答案" dist/krillion-answers/index.html`，如果结果是 0 就 build fail |
| 一天一页批量生成 | sitemap 里永远只有 8+4=12 个 URL；不要写 date-based route |
| 一个页面塞多个不相关游戏词 | GamePage.astro 模板里 H1 固定只有一个 game.name，SEO check 会检测 |
| 冒充官方 | Footer.astro 硬编码免责声明，每个页面都有 |
