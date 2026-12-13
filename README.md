# info-sender · Kindle 每日简报

**把你每天想看的博客、微博、小红书、X、公众号文章和邮件 newsletter，自动整理成一本电子书，每天定时发到你的 Kindle。**

不用再在各个 App 之间来回刷：内容会被去掉追踪图片、退订链接和多余排版，图片转成适合墨水屏的灰度，按来源分组、带目录。
每天只收到一本「今天的新内容」，读过的不会重复出现。

```mermaid
flowchart LR
    subgraph SRC["📥 你关注的内容"]
        direction TB
        blog["📝 博客 / 网站<br/>RSS"]
        social["💬 微博 · 小红书 · X"]
        wx["🟢 微信公众号"]
        mail["✉️ Newsletter<br/>Gmail 标签"]
    end

    social --> rsshub["RSSHub<br/>转成 RSS"]
    wx --> wxrss["wxrss<br/>转成 RSS"]

    subgraph APP["⚙️ info-sender · 每天定时运行"]
        direction TB
        fetch["抓取新内容<br/>跳过已推送的"]
        clean["清洗排版<br/>图片转灰度"]
        epub["生成 EPUB<br/>按来源分组 · 带目录"]
        fetch --> clean --> epub
    end

    blog --> fetch
    rsshub --> fetch
    wxrss --> fetch
    mail --> fetch
    epub -- "Gmail 发送" --> kindle["📖 Kindle"]

    classDef src fill:#e8f1fb,stroke:#4a90d9,color:#1d3557
    classDef bridge fill:#fff4e0,stroke:#e0a030,color:#5a3d00
    classDef step fill:#eaf7ee,stroke:#3fa35b,color:#1b4d2b
    classDef out fill:#f3e8fb,stroke:#8e5cc4,color:#3d1f5c,font-weight:bold
    class blog,social,wx,mail src
    class rsshub,wxrss bridge
    class fetch,clean,epub step
    class kindle out
    style SRC fill:#f7f7f7,stroke:#bbb,color:#333
    style APP fill:#f7f7f7,stroke:#bbb,color:#333
```

整个流程默认跑在 GitHub Actions 上，不需要自己的服务器，也不用开着电脑。

## 快速开始

大约需要 20 分钟。你需要：一个 GitHub 账号、一个 Gmail 邮箱、一台 Kindle（或装了 Kindle App 的手机）。

### 1. 复制仓库

把本仓库复制到你自己的 GitHub 账号下，并设为**私有**（里面会记录你的订阅和推送记录）。

### 2. 准备 Gmail

1. 给 Gmail 账号开启两步验证，然后在 <https://myaccount.google.com/apppasswords> 生成一个**应用专用密码**，记下来。
2. （可选）想把 newsletter 也放进简报：在 Gmail 里建一个过滤器，给这些邮件打上标签 `Newsletter`。
   处理过的邮件会被打上 `Kindle/Sent` 并移出收件箱，不会被删除。

### 3. 允许 Gmail 给 Kindle 发书

在亚马逊「管理您的内容和设备 → 偏好设置 → 个人文档设置」里：
- 记下你的 Kindle 收件地址（`…@kindle.com`）；
- 把你的 Gmail 地址加入「已认可的个人文档电子邮箱列表」。**不加的话亚马逊会直接丢掉邮件，也不会提示。**

### 4. 填写密钥

在你的仓库 → Settings → Secrets and variables → Actions → **New repository secret**，逐个添加：

| 名称 | 填什么 | 必填 |
| --- | --- | --- |
| `GMAIL_ADDRESS` | 你的 Gmail 地址 | ✅ |
| `GMAIL_APP_PASSWORD` | 第 2 步的应用专用密码 | ✅ |
| `KINDLE_EMAIL` | 你的 `…@kindle.com` 地址 | ✅ |
| `XIAOHONGSHU_COOKIE` | 订阅小红书时需要，建议用小号登录后复制 Cookie | |
| `TWITTER_AUTH_TOKEN` | 订阅 X 时需要：x.com 登录后 Cookie 里的 `auth_token`（建议小号） | |
| `WEIBO_COOKIES` | 一般不用填，微博默认用游客模式；经常失败时再填小号的 Cookie | |
| `WXRSS_FEED_KEY` | 订阅公众号时需要，见 [deploy/wxrss](deploy/wxrss/README.md) | |

### 5. 写上你的订阅

编辑 `feeds.yaml` 的 `feeds:` 部分，每个来源一段，照着已有的例子改：

```yaml
feeds:
  - name: 某位博主 微博              # 在书里显示的名字
    rsshub: /weibo/user/1674067880   # 微博：/weibo/user/<UID>
    group: 微博                      # 目录里的分组
  - name: 某个博客
    url: https://example.com/feed    # 普通 RSS / Atom 地址
    group: 博客
    fulltext: true                   # 这个 RSS 只给摘要时，自动去原网页抓全文
```

- **微博 UID**：打开博主主页，看地址里的那串数字。
- **小红书**：`/xiaohongshu/user/<ID>/notes`，ID 是主页地址 `xiaohongshu.com/user/profile/<这一段>`。
- **X**：`/twitter/user/<用户名>`。
- **公众号**：需要另外部署 [wxrss](deploy/wxrss/README.md)，不需要可以先跳过。

### 6. 试跑一次

仓库 → Actions → **Daily Kindle digest** → **Run workflow**，勾选 `dry_run` 后运行。
跑完在这次运行页面底部的 Artifacts 下载 EPUB，看看内容是否正常。

没问题就完成了：之后每天会自动运行，把新内容发到 Kindle。想马上收到一本，再 Run workflow 一次（不勾 `dry_run`）。

## 可调选项

大部分设置在 `feeds.yaml`：

| 选项 | 作用 | 当前默认 |
| --- | --- | --- |
| `delivery.title` | 电子书的书名 | `每日简报` |
| `delivery.timezone` | 书里日期、时间用的时区 | `Europe/Lisbon` |
| `delivery.max_items` | 每期名额：一篇文章占一个，一个社媒账号的所有帖子合占一个 | 见 `feeds.yaml` |
| `delivery.priority` | 超出名额时先保留哪类，也是书里的排列顺序 | `[newsletter, rss, wechat, social]` |
| `delivery.default_window_hours` | 第一次运行时回看多少小时 | `24` |
| `gmail.enabled` | 是否收录 Gmail newsletter | `true` |
| `gmail.label` / `gmail.done_label` | 要收录的标签 / 处理后打的标签 | `Newsletter` / `Kindle/Sent` |
| `gmail.archive` | 处理后是否移出收件箱 | `true` |

每个订阅源还可以单独设置：

| 选项 | 作用 |
| --- | --- |
| `group` | 目录里的分组 |
| `fulltext` | RSS 只给摘要时，去原网页抓全文 |
| `max_items` | 这个来源每期最多几篇 |
| `kind` | 来源类型 `rss` / `wechat` / `social`，对应 `delivery.priority`（默认：合并的社媒是 `social`，其余 `rss`） |
| `daily_merge` | 同一来源同一天的多条帖子合并成一篇，重复转发只留一条（微博、小红书、X 默认开启，写 `false` 关闭） |
| `url` 里的 `${变量名}` | 运行时从同名的 Secret 读取，用来放订阅口令；没设时跳过这个来源 |

**每天几点发送**：
- 用 GitHub Actions（默认）：改 `.github/workflows/daily.yml` 里的 `cron`。注意这里是 **UTC 时间**，
  例如 `"47 16 * * *"` 表示每天 UTC 16:47。GitHub 的定时任务可能会延迟几分钟到半小时。
- 用自己的电脑（见下文方案 C）：改 `deploy/selfhost/.env` 里的 `DIGEST_TIME` 和 `DIGEST_TZ`。

## 运行方式

有两种方案，同一时间只用一种：

| | **A：GitHub Actions**（默认） | **C：本机（[deploy/selfhost](deploy/selfhost/README.md)）** |
|---|---|---|
| 谁定时发送 | GitHub Actions | 一台常驻电脑上的 Docker 容器 |
| RSSHub | 每次运行时在 Actions 里临时起一个 | 在电脑上常驻 |
| 出口 IP | 每天换一个美国机房 IP，微博、小红书较易被风控 | 家宽 IP，固定，更稳定 |
| 需要电脑开着 | 不需要 | 需要（关机错过了，开机后补跑） |
| Cookie 放哪 | GitHub Secrets | 电脑上的 `deploy/selfhost/.env` |
| 手动补发、试跑 | Actions → Run workflow | `docker compose exec digest python /app/scheduler.py run …` |
| 维护 | 几乎不用 | 要更新 GitHub token、偶尔更新 RSSHub 镜像 |

**用方案 A**：按上面「快速开始」配置好即可，什么都不用开。

**改用方案 C**：
1. 按 [deploy/selfhost](deploy/selfhost/README.md#启用) 在电脑上建 token、写 `.env`、`docker compose up -d --build`，并试跑一次。
2. GitHub 仓库 → Actions → **Daily Kindle digest** → `···` → **Disable workflow**，停掉 Actions 的定时任务。

**换回方案 A**：电脑上 `docker compose down`，再到 Actions 里 **Enable workflow**。

两种方案共用仓库里的已推送记录 `state/state.json`，来回切换不会重复推送，也不会漏。

## 日常

- **补发**：Actions → Run workflow，`since_hours` 填 N，会把最近 N 小时的内容重新收进来。方案 C 见 [deploy/selfhost](deploy/selfhost/README.md#日常)。
- **某个来源没内容**：看书里的「本期来源状态」页，会写明失败原因。来源恢复后，失败期间的内容会自动补发（最多 7 天）。
- **小红书 / X 突然拉不到**：Cookie 多半过期了，重新登录小号、更新对应的 Secret。

本地试跑（需要 Python 和 [uv](https://docs.astral.sh/uv/)；不含 RSSHub 来源时）：

```bash
uv sync
uv run python -m info_sender --dry-run --no-gmail --since-hours 48
```

生成的文件在 `out/`。

## 模块

| 模块 | 说明 |
|---|---|
| `info_sender/` | 主程序：采集、清洗、生成 EPUB、发送 |
| [`deploy/wxrss`](deploy/wxrss/README.md) | 可选。自建的公众号 → RSS 服务（微信读书 + 公众号后台），在一台常驻电脑的 Docker 里运行，经 Cloudflare Tunnel 提供带口令的订阅地址 |
| [`deploy/selfhost`](deploy/selfhost/README.md) | 可选，方案 C：在常驻电脑上运行 RSSHub，并由这台电脑定时发送简报 |

<details>
<summary>代码结构</summary>

| 文件 | 作用 |
| --- | --- |
| `feeds.yaml` | 订阅源与推送设置 |
| `.github/workflows/daily.yml` | GitHub Actions 定时任务（方案 A） |
| `info_sender/config.py` | 读取 `feeds.yaml`，拼接 RSSHub 地址 |
| `info_sender/sources/rss.py` | RSS / RSSHub 采集（失败自动重试） |
| `info_sender/sources/gmail.py` | IMAP 读标签、打标签、归档 |
| `info_sender/extract.py` | 摘要型 RSS 抓全文（trafilatura） |
| `info_sender/clean.py` | 清洗：拆表格、去 SVG/追踪像素/退订、图片转灰度 |
| `info_sender/epub.py` | 生成带目录的 EPUB + 本期来源状态页 |
| `info_sender/send.py` | Gmail SMTP 发送到 Kindle |
| `state/state.json` | 已推送记录，每次运行后自动提交 |

</details>
