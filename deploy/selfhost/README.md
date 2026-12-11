# selfhost：在本机运行每日简报（方案 C）

把 RSSHub 和每天的定时发送从 GitHub Actions 搬到一台常驻的电脑上，通常就是跑 [wxrss](../wxrss/README.md) 的那台 PC。
两种方案的对比和怎么选，见[主 README](../../README.md#运行方式)。

## 启用

以下命令都在 PowerShell 里执行，假设仓库在 `C:\info-sender`（和 wxrss 一样）。

1. **建一个 GitHub token**（容器用它拉代码、提交 `state/state.json`）：
   GitHub → Settings → Developer settings → Fine-grained tokens → Generate new token
   - Repository access：Only select repositories → `info-sender`
   - Permissions：**Contents: Read and write**
   - token 有有效期，到期前记得换。

2. **写配置**

   ```powershell
   cd C:\info-sender
   git pull
   cd deploy\selfhost
   Copy-Item .env.example .env
   notepad .env
   ```

   - `GITHUB_TOKEN`：第 1 步的 token
   - `GMAIL_*`、`KINDLE_EMAIL`、`WXRSS_FEED_KEY`：和 GitHub Secrets 里同名的值一样
   - `XIAOHONGSHU_COOKIE`、`TWITTER_AUTH_TOKEN`：用小号的；`WEIBO_COOKIES` 留空就是游客模式
   - `DIGEST_TIME` / `DIGEST_TZ`：每天几点发，默认里斯本 16:47

3. **启动**

   ```powershell
   docker compose up -d --build
   docker compose logs -f        # Ctrl+C 退出查看，服务继续运行
   ```

4. **试跑一次**（只生成 EPUB，不发送、不改 state）：

   ```powershell
   docker compose exec digest python /app/scheduler.py run --dry-run --since-hours 48
   ```

   生成的 EPUB 在 `deploy\selfhost\out\`，打开看看各来源是否正常（书里有「本期来源状态」页）。

5. **停掉 GitHub Actions 的定时任务**，避免两边各发一份：
   GitHub 仓库 → Actions → 左边选 **Daily Kindle digest** → 右上角 `···` → **Disable workflow**。

从下一次 `DIGEST_TIME` 开始由本机发送。

## 换回 GitHub Actions（方案 A）

1. 停掉本机的定时发送：

   ```powershell
   cd C:\info-sender\deploy\selfhost
   docker compose down
   ```

2. GitHub 仓库 → Actions → **Daily Kindle digest** → **Enable workflow**。
3. 本机 `.env` 里新换过的 Cookie，记得同步到 GitHub Secrets。

两边共用仓库里的 `state/state.json`（已推送记录），来回切换不会重复推送，也不会漏。

## 运行细节

- 每天在 `DIGEST_TZ` 时区的 `DIGEST_TIME` 运行一次。电脑那时关机或休眠，开机后会补跑一次。
- 每次运行前从 GitHub 拉最新的 `main` 到 `data\repo`，所以改 `feeds.yaml` 或代码后**只要 push**，不用重建容器。
- 运行完把 `state/state.json` 提交回 GitHub（提交人显示为 `info-sender bot (self-hosted)`）。
- RSSHub 只监听本机 `127.0.0.1:1200`，不对外开放。

## 日常

| 情况 | 怎么做 |
|---|---|
| 小红书拉不到了 | Cookie 多半过期：浏览器重新登录小号，复制 Cookie 到 `.env`，然后 `docker compose up -d` |
| 微博经常失败 | 先确认是不是一直失败；是的话在 `WEIBO_COOKIES` 填一个小号的 Cookie |
| 手动补发最近 N 小时 | `docker compose exec digest python /app/scheduler.py run --since-hours 48` |
| 看日志 | `docker compose logs --tail 100 digest`（或 `rsshub`） |
| 检查 RSSHub | 浏览器打开 <http://localhost:1200/weibo/user/1674067880> |
| 改了 `.env` | `docker compose up -d`（会重建改动过的容器） |
| 更新 RSSHub | `docker compose pull rsshub; docker compose up -d` |
| 改了本目录的 Dockerfile / 脚本 | `git pull; docker compose up -d --build` |

## 文件

| 文件 | 作用 |
|---|---|
| `docker-compose.yml` | `rsshub`、`digest` 两个服务 |
| `Dockerfile` | `digest` 的运行环境（Python、uv、git、epubcheck） |
| `scheduler.py` | 每天定时调用 `run.sh`；`run` 参数用于手动运行 |
| `run.sh` | 同步仓库 → 生成并发送 → 提交 state |
| `data/` | 仓库副本、Python 环境、上次运行时间（可以删，会自动重建） |
| `out/` | 生成的 EPUB |
