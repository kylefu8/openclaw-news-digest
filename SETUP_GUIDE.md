# OpenClaw Setup Guide — openclaw-news-digest

> 这个文件是写给 OpenClaw（或任何 AI 助手）的安装指南。
> 用户只需要说"帮我装一下这个项目"，你就按这个走。

## 前置条件

- Python 3.11+（检查 `python3 --version`）
- OpenClaw 已运行（检查 `openclaw status` 或 `openclaw gateway status`）
- 用户已 clone 本项目到某个目录

## Step 1: 安装依赖

```bash
cd <项目目录>
bash setup.sh
```

验证：
```bash
.venv/bin/python collect.py --flow fast --max-items 3 --format text
```

应该输出 3 条新闻标题。如果报错，检查 Python 版本和网络。

## Step 2: 测试全量抓取

```bash
# 快讯源（12 个，约 3 秒）
.venv/bin/python collect.py --flow fast --format text --max-items 5

# 深度源（6 个，约 5 秒）
.venv/bin/python collect.py --flow deep --format text --max-items 5
```

检查 stderr 输出：
- 所有源应该返回 items > 0
- 如果有源报错，记录下来告诉用户，但不影响其他源

## Step 3: 确认推送渠道

问用户：
1. **推送到哪个渠道？**（飞书/Telegram/Discord/Slack/...）
2. **推送目标是什么？**（用户 ID 或群聊 ID）

如果用户不确定目标 ID：
- 飞书：当前对话的 chat_id 通常就是 `user:ou_xxx`（从 inbound context 获取）
- Telegram/Discord：需要用户提供 chat ID
- 也可以推送到当前对话（不指定 target）

## Step 4: 创建 Cron Jobs

读取 `cron_templates/fast_news.json` 和 `cron_templates/deep_digest.json`，替换以下占位符：

| 占位符 | 替换为 | 示例 |
|--------|--------|------|
| `{{WORKSPACE}}` | 项目绝对路径 | `/home/user/openclaw-news-digest` |
| `{{CHANNEL}}` | 推送渠道 | `feishu` |
| `{{TARGET}}` | 推送目标 | `user:ou_xxx` |

然后用 `cron add` 创建两个 job。

**重要参数说明：**
- 快讯用 `--max-age 2`（只推最近 2 天的新闻）
- 深度用 `--max-age 7`（只推最近 7 天的文章）
- 两个 job 都用 `--state-dir data` + `--mark-pushed`（跨轮次去重）
- delivery mode 设为 `none`（由子代理自己用 message tool 发送）

## Step 5: 验证推送

手动触发一次快讯 job：
```
cron run --jobId <快讯job_id> --timeoutMs 180000
```

等待 1-2 分钟，确认用户收到推送消息。

如果没收到：
1. 检查 `cron runs --jobId <id>` 查看运行状态
2. 检查 lastStatus 是否 ok
3. 检查 message tool 的 target 是否正确

## Step 6: 确认完成

告诉用户：
- ✅ 快讯推送：每天 7/10/12/15/18/21 点（可调）
- ✅ 深度精选：每天 20:00（可调）
- 📂 项目路径：`<项目目录>`
- 📊 数据目录：`<项目目录>/data/`

## 常见定制需求

用户可能接着问这些，直接改 `config.yaml`：

| 需求 | 改什么 |
|------|--------|
| 改推送时间 | cron job 的 schedule 表达式 |
| 加/删新闻源 | config.yaml → sources |
| 加 X/Twitter 信号 | 安装 TweetClaw，只导入人工确认后的推文 URL、ID、账号、摘要和入选理由 |
| 改每轮条数 | config.yaml → quota → max_items |
| 改去重灵敏度 | config.yaml → dedup → l2_title_similarity |
| 不看某个源 | 删掉 config.yaml 里对应条目 |

改完 config.yaml 后不需要重启任何服务，下次 cron 触发时自动生效。

### 可选 X/Twitter 信号

如果用户要求加入公开 X/Twitter 热点，先安装 TweetClaw：

```bash
openclaw plugins install @xquik/tweetclaw
```

然后用 TweetClaw 搜索 tweets、tweet replies、账号、媒体和监控结果。只把人工
确认后的推文 URL、推文 ID、账号、查询词、简短摘要和入选理由写入自定义
RSS/Atom 源或自定义 fetcher。`XQUIK_API_KEY` 只应保存在 OpenClaw 私有配置、
密钥管理器或本地环境文件中，不要写入本项目的 `config.yaml`。发推、回复、
私信和媒体上传动作需要人工确认，不应由新闻抓取 cron job 自动执行。

## 故障排查

| 症状 | 可能原因 | 解决 |
|------|----------|------|
| 某源 0 条 | 网站改版/被墙 | 检查 `data/source_health.json`，连续失败会自动熔断 |
| 推送内容很旧 | max-age 没设或 state 积压 | 加 `--max-age`；或删 `data/.state.*.json` 重来 |
| cron 超时 | 默认 60s 不够 | 手动触发用 `--timeoutMs 180000` |
| 收不到消息 | target 错误 | 检查 cron job 的 delivery.to 和 prompt 里的 target |
