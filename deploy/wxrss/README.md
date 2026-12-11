# wxrss：自用的公众号 → RSS

单用户的公众号转 RSS 小工具（接口细节参考了开源项目 we-mp-rss），跑在家里一台常驻的 Windows PC 上，
通过 Cloudflare Tunnel 把订阅地址提供给每日简报。同一台 PC 还可以常驻 RSSHub 并负责每日发送（方案 C），见 [selfhost](../selfhost/README.md)。

- **两个数据源**：优先用**微信读书**（不需要自己有公众号，也不占公众号后台的额度），**公众号后台**作为备用。一个被限流或登录失效，自动换另一个。
  注意：微信读书网页版已经不提供完整文章列表，只能拿到每个号**最新的一篇**。一天发多篇的号会漏掉前面几篇；这种号可以设 `SOURCE_ORDER=mp,weread` 让公众号后台优先（但它更容易被限流）。
- **抓得少、抓得慢**：每天只在 `FETCH_TIMES` 拉一次，每个公众号只看最新 5 篇（一页），公众号之间随机隔 30–90 秒；一被限流就整体暂停 6 小时（连续被限流翻倍，最多 48 小时），期间不再请求。
- **正文**直接下载公开的文章网页，不需要登录；遇到微信的验证页也会暂停。
- **登录失效发邮件**提醒你重新扫码。
- **订阅地址带口令**：`https://rss.你的域名/feed/<FEED_KEY>/all.xml`，不知道口令就访问不到；管理页只在本机能打开。

```
微信读书 / 公众号后台 ──列表──┐
mp.weixin.qq.com 文章网页 ──正文──┤→ wxrss（PC 本机 127.0.0.1:8001）
                                  └→ /feed/<FEED_KEY>/all.xml ← Cloudflare Tunnel ← 每日简报（GitHub Actions 或 selfhost）
```

## 部署

1. **拉取最新代码**

   ```powershell
   cd C:\info-sender
   git pull
   cd deploy\wxrss
   ```

2. **配置**：复制 `.env.example` 为 `.env` 后编辑：

   ```powershell
   Copy-Item .env.example .env
   [guid]::NewGuid().ToString("N")   # 生成 FEED_KEY，复制下来
   notepad .env
   ```

   - `FEED_KEY`：刚生成的随机字符
   - `PUBLIC_BASE_URL`：`https://rss.xinyu-li.xyz`
   - 邮件提醒：`SMTP_USER` 填 Gmail 地址，`SMTP_PASSWORD` 填 Gmail 的**应用专用密码**（Google 账号 → 安全 → 两步验证 → 应用专用密码；可以和每日简报共用同一个），`NOTIFY_TO` 填接收提醒的邮箱
   - `FETCH_TIMES`：每天几点拉列表（香港时间），默认 `14:30`，在每日简报运行之前

3. **启动**

   ```powershell
   docker compose up -d --build
   docker compose logs -f      # Ctrl+C 退出查看，服务继续运行
   ```

   浏览器打开 http://localhost:8001 。

4. **登录**
   - 点「微信读书 → 扫码登录」，用微信扫码并在手机上确认。**这是主要数据源，一定要登。**
   - 「公众号后台 → 扫码登录」是备用，用你管理的公众号扫码。可以先不登，等微信读书不稳定时再加。

5. **添加公众号**：在「公众号」下面的输入框里**贴一篇该公众号的文章链接**（`https://mp.weixin.qq.com/s/...`），点添加。
   这一步只下载公开网页，不消耗任何额度，还会顺便把这篇文章导进来。
   输入公众号名称也能搜索，但搜索要用公众号后台的登录，并占一次额度。

6. **试抓一次**：点「立即抓取」，刷新页面看「上次」下面每个公众号的结果，以及「最近文章」里正文是否变成「已抓取」。
   正文是在列表拉完后逐篇下载的，每篇间隔 5–15 秒，文章多时要等几分钟。

7. **Cloudflare Tunnel**：原来的 Path `^/(rss|feed)/` 不用改也能用；建议收紧成 `^/feed/`。
   用手机流量打开页面上显示的订阅地址（`https://rss.xinyu-li.xyz/feed/<FEED_KEY>/all.xml`）确认能看到内容。

8. **接入每日简报**：`feeds.yaml` 里已经有一条「公众号」订阅，地址是
   `https://rss.xinyu-li.xyz/feed/${WXRSS_FEED_KEY}/all.xml`，`${WXRSS_FEED_KEY}` 运行时从环境变量读取：
   - GitHub Actions 发送（方案 A）：仓库 → Settings → Secrets and variables → Actions 新建 secret `WXRSS_FEED_KEY`，值和 `.env` 里的 `FEED_KEY` 一样。
   - 本机发送（[selfhost](../selfhost/README.md) 方案 C）：在 `deploy\selfhost\.env` 里填同样的 `WXRSS_FEED_KEY`。

   没设这个变量时，简报会跳过公众号这一条并在日志里提示，不影响其他来源。

## 在外网打开管理页（可选）

管理页能删订阅、换登录，所以不建议用“网址里带口令”的方式公开。这里用 **Cloudflare Access** 挡在前面：
打开 `https://admin.你的域名` 时，Cloudflare 先要你输入邮箱、收验证码登录，通过后才转到 PC 上。
wxrss 还会再校验 Cloudflare 签发的登录凭证，没经过 Access 的请求一律 404。

**一定先做第 1 步再做第 2 步**，不要让管理页有一刻没有保护（wxrss 本身也会拒绝没经过 Access 的请求）。

1. **建 Access 应用**：Cloudflare Zero Trust → Access → Applications → Add an application → **Self-hosted**
   - Application name：`wxrss admin`；Session Duration：`1 week`（多久要重新验证一次）
   - Application domain：子域名 `admin`，域名选 `xinyu-li.xyz`
   - Policy：Action 选 **Allow**，Include 选 **Emails**，填你自己的邮箱
   - 登录方式用默认的 **One-time PIN**（邮箱验证码）即可
2. **加隧道路由**：在原来那条隧道里再加一条 Published application route：子域名 `admin`，域名 `xinyu-li.xyz`，**Path 留空**，Service URL `http://localhost:8001`
3. **改 `.env`** 先只加两行，然后 `docker compose up -d --build`：

   ```
   ADMIN_HOST=admin.xinyu-li.xyz
   ADMIN_EMAILS=你的邮箱
   ```

4. **拿到 AUD 和团队域名**：用手机流量打开 `https://admin.xinyu-li.xyz`，完成邮箱验证（这时会显示 not found，正常）。
   运行 `docker compose logs --tail 20`，日志里会有一段「还没配置 Cloudflare Access」，下面两行
   `CF_ACCESS_TEAM_DOMAIN=…`、`CF_ACCESS_AUD=…` 原样复制进 `.env`，再 `docker compose up -d --build`。
   （界面上能找到 Application Audience (AUD) Tag 的话，直接填也行。）
5. 用手机流量打开 `https://admin.xinyu-li.xyz`：先出现 Cloudflare 的邮箱验证页，验证后看到管理页就成功了。
   本机的 http://localhost:8001 照常可用，不需要验证。

## 日常

| 情况 | 怎么做 |
|---|---|
| 收到「登录已失效」邮件 | 打开 http://localhost:8001 ，对应的数据源重新扫码 |
| 页面显示「限流冷却到 …」 | 不用管，到时间自动恢复；别反复点「立即抓取」 |
| 某个公众号一直失败 | 看它那一行的错误信息；可以先「暂停」它 |
| 更新 wxrss | `cd C:\info-sender; git pull; cd deploy\wxrss; docker compose up -d --build` |
| 看日志 | `docker compose logs --tail 100` |
| 备份 | 复制 `deploy\wxrss\data` 目录 |

## 排错

- 微信读书扫码后登录不上：日志里会打印返回的字段名（不含值），可以据此判断是哪一步失败。
- 微信读书返回 `-2012`、`-2041`：既可能是登录失效也可能是限流，程序会再验证一次登录来区分，通常不用管。
- 其他报错：把 `docker compose logs --tail 100` 的输出发给 Claude（里面如果有 Cookie、token 之类的长串，先打码）。
