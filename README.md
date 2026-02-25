# openclaw-news-digest

多源新闻聚合 + 三级去重 + LLM 摘要 + 定时推送。

基于 [OpenClaw](https://github.com/openclaw/openclaw) 运行，支持飞书、Telegram、Discord、Slack 等多渠道推送。

> 灵感来源于 [LearnPrompt/ai-news-radar](https://github.com/LearnPrompt/ai-news-radar)，在其基础上重新设计了架构。

## 特性

- **15 个新闻源**：覆盖 AI/科技、国内时政、国际大事、财经政策
- **三级去重**：L1 URL 归一化 → L2 标题相似度 → L3 事件聚类
- **配额制推送**：权威媒体优先，聚合站补充，避免单源刷屏
- **双管线**：
  - ⚡ **快讯速览**：每天 6 次（7/10/12/15/18/21 点），Top 10 + LLM 解读
  - 📖 **深度精选**：每天 20:00，精选 3-8 条 + 核心观点 + 推荐理由
- **配置化**：所有源、配额、调度参数集中在 `config.yaml`
- **LLM 增强**：OpenClaw isolated session 自动读原文、生成摘要

## 架构

```
15个源 → collect.py（抓取 + L1/L2 去重 + L3 聚类 + 配额选择）
                           ↓
                     data/latest.json
                           ↓
               OpenClaw Cron (isolated session)
                           ↓
                  LLM 读原文 → 生成摘要
                           ↓
                  announce → 飞书/Telegram/...
```

## 源列表

| 分类 | 源 | 管线 |
|------|-----|------|
| 聚合站 | TechURLs, TopHub | 快讯 |
| 权威时政 | 澎湃新闻, BBC中文, 联合早报 | 快讯 |
| 权威财经 | 第一财经, 界面新闻 | 快讯 |
| 财经快讯 | 财联社电报 (RSSHub) | 快讯 |
| 国际快讯 | BBC Breaking (RSS) | 快讯 |
| AI 垂直 | 36kr AI | 快讯 |
| 深度自媒体 | 数字生命卡兹克, 量子位 (搜狐号API) | 深度 |
| 深度自媒体 | 刘润 (瓦斯阅读) | 深度 |
| AI 官方 | OpenAI Blog, HuggingFace Blog (RSS) | 深度 |

## 快速开始

### 1. 安装

```bash
git clone https://github.com/YOUR_USERNAME/openclaw-news-digest.git
cd openclaw-news-digest
bash setup.sh
```

### 2. 测试抓取

```bash
source .venv/bin/activate

# 快讯源 Top 5
python collect.py --flow fast --max-items 5 --format text

# 深度源
python collect.py --flow deep --format text

# 全部源
python collect.py --format json
```

### 3. 配置 OpenClaw 推送

编辑 `cron_templates/fast_news.json` 和 `deep_digest.json`：
- 替换 `{{WORKSPACE}}` 为你的项目路径
- 替换 `{{CHANNEL}}` 为推送渠道（feishu / telegram / discord / slack）
- 替换 `{{TARGET}}` 为推送目标（如 `user:ou_xxx`）

然后通过 OpenClaw 导入 cron job。

### 4. 自定义

编辑 `config.yaml` 即可：
- 增删新闻源
- 调整配额（Tier 1/2/3 上限）
- 修改去重阈值
- 更改推送时间

## 三级去重

| 层级 | 方法 | 阈值 | 阶段 |
|------|------|------|------|
| L1 | URL 归一化（去 tracking 参数） | 精确匹配 | 抓取时 |
| L2 | 标题 SequenceMatcher | >0.7 | 抓取后 |
| L3 | 事件聚类 SequenceMatcher | >0.55 | 推送前 |

L2/L3 冲突时优先保留权威源。

## 配额制

快讯 Top 10 的源分配：

| 层级 | 源 | 最多占 |
|------|-----|--------|
| Tier 1 | 权威媒体（澎湃/BBC/早报/一财/界面/财联社/BBC Breaking） | 7 条 |
| Tier 2 | AI 垂直（36kr AI） | 3 条 |
| Tier 3 | 聚合站（TechURLs/TopHub） | 补满 |

## 项目结构

```
openclaw-news-digest/
├── config.yaml          # 源/配额/去重/调度 集中配置
├── setup.sh             # 一键安装
├── requirements.txt
├── collect.py           # 主入口：抓取 + 去重 + 输出
├── dedup.py             # 三级去重模块
├── fetchers/            # 抓取器
│   ├── common.py        # 数据结构 & 工具
│   ├── rss.py           # 通用 RSS/Atom
│   ├── sohu.py          # 搜狐号 JSON API
│   ├── aggregators.py   # 聚合站 (TechURLs/TopHub)
│   └── cn_media.py      # 中文媒体 (澎湃/BBC中文/早报/一财/界面/36kr/刘润)
├── cron_templates/      # OpenClaw cron job 模板
│   ├── fast_news.json
│   └── deep_digest.json
└── data/                # 运行时数据 (gitignore)
```

## 添加新源

1. 在 `fetchers/` 中写抓取函数，返回 `list[NewsItem]`
2. 在 `config.yaml` 的 `sources` 中添加配置
3. 指定 `flow`（fast/deep）和 `tier`（1/2/3）
4. 完成！下次运行自动生效

## License

MIT

## 致谢

- [LearnPrompt/ai-news-radar](https://github.com/LearnPrompt/ai-news-radar) — 原始灵感来源
- [OpenClaw](https://github.com/openclaw/openclaw) — AI 助手运行时
- [RSSHub](https://github.com/DIYgod/RSSHub) — RSS 源支持
