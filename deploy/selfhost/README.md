# selfhost · 在自己的电脑上运行每日简报

**把每日简报从 GitHub Actions 搬到你自己的一台常开电脑上运行（主 README 里的「方案 C」）。**

默认情况下，每日简报每天在 GitHub Actions 上运行，不需要任何电脑。但 GitHub 每次都用一个新的美国机房 IP，
微博、小红书对这种访问比较敏感，容易拉不到内容。如果你已经有一台常开的电脑（比如在跑 [wxrss](../wxrss/README.md) 的那台），
可以让它来负责：用家里固定的网络，更稳定。

两种方案的完整对比见[主 README](../../README.md#运行方式)。

```mermaid
flowchart LR
    gh[("🐙 GitHub 仓库<br/>代码 · feeds.yaml")]

    subgraph PC["🖥️ 你的常驻电脑 · Docker（每天 DIGEST_TIME 运行一次）"]
        direction LR
        s1["① 拉取<br/>最新代码和订阅"] --> s2["② 抓取新内容<br/>微博等经本机 RSSHub"] --> s3["③ 生成 EPUB<br/>发到 Kindle"] --> s4["④ 提交推送记录<br/>state.json"]
    end

    gh --> s1
    s3 --> kindle["📖 Kindle"]
    s4 -.-> gh2[("🐙 GitHub 仓库<br/>推送记录")]

    classDef step fill:#eaf7ee,stroke:#3fa35b,color:#1b4d2b
    classDef ext fill:#e8f1fb,stroke:#4a90d9,color:#1d3557
    classDef out fill:#f3e8fb,stroke:#8e5cc4,color:#3d1f5c,font-weight:bold
    class s1,s2,s3,s4 step
    class gh,gh2 ext
    class kindle out
    style PC fill:#f7f7f7,stroke:#bbb,color:#333
```

- 代码和订阅列表仍然放在 GitHub 上：改 `feeds.yaml` 或代码后**只要 push**，下次运行自动用上，不用动电脑。
- 推送记录（`state/state.json`）每次运行后提交回 GitHub，所以随时可以换回 GitHub Actions，不会重复也不会漏。
- 电脑在发送时间关机或休眠了，开机后会补跑一次。
- RSSHub 只在这台电脑本机可访问，不对外开放。

## 准备

- 一台**常开的电脑**，装好 [Docker Desktop](https://www.docker.com/products/docker-desktop/)，并把本仓库克隆下来（`git clone`）。
- 已经按[主 README 的快速开始](../../README.md#快速开始)配好 Gmail 和 Kindle。
- 一个 **GitHub token**，让电脑能拉代码、提交推送记录：
  GitHub → 右上角头像 → Settings → Developer settings → Fine-grained tokens → **Generate new token**
  - Repository access：Only select repositories → 选你的 info-sender 仓库
  - Permissions → Repository permissions：**Contents** 选 **Read and write**
  - 生成后复制下来（只显示一次）。token 有有效期，到期前记得换新的。

## 启用

下面的命令在仓库的 `deploy/selfhost` 目录里执行。Windows 用 PowerShell，macOS / Linux 用终端。

### 1. 写配置

复制 `.env.example` 为 `.env`，然后编辑：

```powershell
# Windows
Copy-Item .env.example .env
notepad .env
```

```bash
# macOS / Linux
cp .env.example .env
open -e .env                  # 或用任意编辑器
```

| 配置 | 填什么 |
|---|---|
| `GITHUB_REPO` | 你的仓库，格式 `用户名/info-sender` |
| `GITHUB_TOKEN` | 上面生成的 token |
| `GMAIL_ADDRESS` / `GMAIL_APP_PASSWORD` / `KINDLE_EMAIL` | 和 GitHub Secrets 里的一样 |
| `WXRSS_FEED_KEY` | 订阅了公众号才需要，和 GitHub Secrets 里的一样 |
| `XIAOHONGSHU_COOKIE` / `TWITTER_AUTH_TOKEN` | 订阅了小红书 / X 才需要，建议用小号 |
| `WEIBO_COOKIES` | 一般留空（游客模式）；微博经常失败时再填小号的 Cookie |
| `DIGEST_TIME` / `DIGEST_TZ` | 每天几点发送、用哪个时区 |

### 2. 启动

```bash
docker compose up -d --build
docker compose logs -f        # 看日志，Ctrl+C 退出查看，服务继续运行
```

第一次启动要下载 RSSHub 镜像（自带浏览器，体积较大），需要等几分钟。

### 3. 试跑一次

只生成电子书，不发送、不改推送记录：

```bash
docker compose exec digest python /app/scheduler.py run --dry-run --since-hours 48
```

生成的 EPUB 在 `deploy/selfhost/out/` 里。打开看看，书里的「本期来源状态」页会列出每个来源是否成功。

### 4. 关掉 GitHub Actions 的定时任务

否则两边会各发一份：GitHub 仓库 → **Actions** → 左边选 **Daily Kindle digest** → 右上角 `···` → **Disable workflow**。

完成。从下一次 `DIGEST_TIME` 开始由这台电脑发送。

## 换回 GitHub Actions

1. 在 `deploy/selfhost` 目录执行 `docker compose down`，停掉电脑上的定时发送。
2. GitHub 仓库 → Actions → **Daily Kindle digest** → **Enable workflow**。
3. 如果在电脑的 `.env` 里换过 Cookie，记得同步到 GitHub Secrets。

## 日常

| 情况 | 怎么做 |
|---|---|
| 想马上补发最近 N 小时 | `docker compose exec digest python /app/scheduler.py run --since-hours 48` |
| 小红书 / X 拉不到了 | Cookie 多半过期：重新登录小号，复制新 Cookie 到 `.env`，然后 `docker compose up -d` |
| 微博经常失败 | 在 `WEIBO_COOKIES` 填一个小号的 Cookie，然后 `docker compose up -d` |
| 检查 RSSHub 是否正常 | 浏览器打开 <http://localhost:1200/weibo/user/1674067880>，能看到微博内容就正常 |
| 看日志 | `docker compose logs --tail 100 digest`（RSSHub 的换成 `rsshub`） |
| 改了 `.env` | `docker compose up -d`（会自动重建改动过的容器） |
| 更新 RSSHub | `docker compose pull rsshub`，再 `docker compose up -d` |
| 更新本目录的脚本 | 在仓库根目录 `git pull`，再回来 `docker compose up -d --build` |
| GitHub token 过期 | 生成新 token，替换 `.env` 里的 `GITHUB_TOKEN`，然后 `docker compose up -d` |

## 文件

| 文件 | 作用 |
|---|---|
| `docker-compose.yml` | 两个容器：`rsshub`、`digest` |
| `Dockerfile` | `digest` 的运行环境（Python、uv、git、epubcheck） |
| `scheduler.py` | 每天定时调用 `run.sh`；加 `run` 参数可以立即手动运行 |
| `run.sh` | 一次完整运行：拉代码 → 生成并发送 → 提交推送记录 |
| `.env.example` | 配置模板 |
| `data/` | 仓库副本、Python 环境、上次运行时间（可以删，会自动重建） |
| `out/` | 生成的 EPUB |
