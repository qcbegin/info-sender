# info-sender · Kindle 每日简报

每天里斯本时间 20:00–21:00，GitHub Actions 把 RSS / RSSHub 源和 Gmail 标签里的 newsletter
清洗成一本 EPUB（最多 10 篇，按发布时间保留最新），发到 Kindle 的 Send to Kindle 邮箱。

## 一次性准备（M0）

1. **Gmail**
   - 开启两步验证，然后在 <https://myaccount.google.com/apppasswords> 生成一个应用专用密码。
   - 建一个过滤器：把要读的 newsletter 打上标签 `Newsletter`。
   - 处理过的邮件会被自动打上 `Kindle/Sent` 并移出收件箱（不会删除）。
2. **Amazon**：在「管理您的内容和设备 → 偏好设置 → 个人文档设置」里，把你的 Gmail 地址加入
   「已认可的个人文档电子邮箱列表」。没加的话 Amazon 会静默丢弃邮件。
3. **GitHub**：建一个**私有**仓库，推送本项目，在 Settings → Secrets and variables → Actions 中添加：

   | Secret | 内容 |
   | --- | --- |
   | `GMAIL_ADDRESS` | 你的 Gmail 地址（同时是发件人） |
   | `GMAIL_APP_PASSWORD` | 第 1 步生成的应用专用密码 |
   | `KINDLE_EMAIL` | 你的 `…@kindle.com` 地址 |
   | `WEIBO_COOKIES` | 可选，微博路由需要 |
   | `XIAOHONGSHU_COOKIE` | 可选，小红书路由需要 |
   | `TWITTER_AUTH_TOKEN` | 可选，X / Twitter 路由需要：x.com 登录后 Cookie 里的 `auth_token` |

4. 在 `feeds.yaml` 里把 `REPLACE_WITH_…` 换成真实的 ID：
   - 微博 UID：打开博主主页，在浏览器控制台执行 `$CONFIG.oid`，或看主页地址里的数字。
   - 小红书用户 ID：用户主页地址 `xiaohongshu.com/user/profile/<这一段>`。

## 运行

- 定时：每天 UTC 20:00 自动运行。
- 手动：Actions → Daily Kindle digest → Run workflow。勾选 `dry_run` 只生成 EPUB（在运行页面的
  Artifacts 下载检查），不发送；`since_hours` 可补发最近 N 小时。

本地试跑（不需要 RSSHub 时）：

```bash
uv sync
uv run python -m info_sender --dry-run --no-gmail --since-hours 48
```

生成的文件在 `out/`。

## 结构

| 文件 | 作用 |
| --- | --- |
| `feeds.yaml` | 订阅源与推送设置 |
| `info_sender/sources/rss.py` | RSS / RSSHub 采集 |
| `info_sender/sources/gmail.py` | IMAP 读标签、打标签、归档 |
| `info_sender/extract.py` | 摘要型 RSS 抓全文（trafilatura） |
| `info_sender/clean.py` | 清洗：拆表格、去 SVG/追踪像素/退订、图片转灰度 |
| `info_sender/epub.py` | 生成带目录的 EPUB + 本期来源状态页 |
| `info_sender/send.py` | Gmail SMTP 发送到 Kindle |
| `state/state.json` | 已推送记录，由 Actions 自动提交 |
