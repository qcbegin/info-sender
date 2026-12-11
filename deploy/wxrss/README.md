# wxrss · 公众号转 RSS

**把你关注的微信公众号变成一个 RSS 订阅地址，让每日简报也能收录公众号文章。**

公众号本身没有 RSS。wxrss 是一个跑在你自己电脑上的小服务：用你的微信登录，每天去看一眼你关注的公众号有没有新文章，
把全文整理成一个带口令的 RSS 地址。只给你自己用，单用户。接口细节参考了开源项目 we-mp-rss。

```mermaid
flowchart LR
    weread["📚 微信读书<br/>主要来源"] -- "文章列表" --> wxrss
    mp["🏢 公众号后台<br/>备用来源"] -. "文章列表" .-> wxrss
    page["🌐 公开文章网页<br/>mp.weixin.qq.com"] -- "全文" --> wxrss

    subgraph PC["🖥️ 你的常驻电脑 · Docker"]
        wxrss["wxrss<br/>localhost:8001"]
    end

    wxrss -- "带口令的订阅地址" --> cf["☁️ Cloudflare Tunnel"]
    cf --> digest["📖 每日简报"]
    wxrss -. "登录失效时" .-> alert["✉️ 邮件提醒你重新扫码"]

    classDef src fill:#e8f1fb,stroke:#4a90d9,color:#1d3557
    classDef core fill:#eaf7ee,stroke:#3fa35b,color:#1b4d2b,font-weight:bold
    classDef net fill:#fff4e0,stroke:#e0a030,color:#5a3d00
    classDef out fill:#f3e8fb,stroke:#8e5cc4,color:#3d1f5c
    class weread,mp,page src
    class wxrss core
    class cf net
    class digest,alert out
    style PC fill:#f7f7f7,stroke:#bbb,color:#333
```

## 它是怎么工作的

- **两个来源，自动切换**：优先用**微信读书**（只要有微信就能用），**公众号后台**作为备用（需要你自己管理一个公众号）。
  一个被限流或登录失效，自动换另一个。
- **抓得少、抓得慢，降低风控**：每天只在固定时间拉一次列表，每个公众号只看最新几篇，公众号之间随机间隔 30–90 秒；
  一旦被限流就整体暂停几小时，期间完全不请求。
- **正文不需要登录**：直接下载公开的文章网页。
- **登录失效会发邮件**提醒你重新扫码。
- **安全**：订阅地址带一串随机口令，不知道口令访问不到；管理页默认只能在这台电脑上打开。

> **已知限制**：微信读书网页版只能拿到每个号**最新的一篇**。一天发好几篇的号会漏掉前面的；
> 这种情况可以把 `SOURCE_ORDER` 设成 `mp,weread`，让公众号后台优先（但它更容易被限流）。

## 准备

- 一台**常开的电脑**（Windows / macOS / Linux 都行），装好 [Docker Desktop](https://www.docker.com/products/docker-desktop/)。
- 一个**托管在 Cloudflare 的域名**，用来把订阅地址安全地提供给外网（GitHub Actions 要能访问到）。
- 你的**微信**（扫码登录微信读书）。
- 一个 Gmail **应用专用密码**，用来发提醒邮件（可以和每日简报共用同一个）。

## 部署

下面的命令在仓库的 `deploy/wxrss` 目录里执行。Windows 用 PowerShell，macOS / Linux 用终端。

### 1. 写配置

复制 `.env.example` 为 `.env`，然后编辑：

```powershell
# Windows
Copy-Item .env.example .env
[guid]::NewGuid().ToString("N")    # 生成一串随机口令
notepad .env
```

```bash
# macOS / Linux
cp .env.example .env
openssl rand -hex 16               # 生成一串随机口令
open -e .env                       # 或用任意编辑器
```

至少要填：

| 配置 | 填什么 |
|---|---|
| `FEED_KEY` | 刚生成的随机口令 |
| `PUBLIC_BASE_URL` | 订阅地址的外网域名，如 `https://rss.example.com`（第 5 步会配置） |
| `SMTP_USER` / `SMTP_PASSWORD` | Gmail 地址 / 应用专用密码，用来发提醒 |
| `NOTIFY_TO` | 接收提醒的邮箱 |

其他选项见下文「可调选项」，先用默认值就行。

### 2. 启动

```bash
docker compose up -d --build
docker compose logs -f        # 看日志，Ctrl+C 退出查看，服务继续运行
```

浏览器打开 <http://localhost:8001>，能看到管理页就成功了。

### 3. 扫码登录

- **微信读书 → 扫码登录**：用微信扫码并在手机上确认。**这是主要来源，一定要登。**
- **公众号后台 → 扫码登录**：备用，用你管理的公众号扫码。没有公众号可以跳过。

### 4. 添加公众号

在「公众号」下面的输入框里**贴一篇该公众号的文章链接**（`https://mp.weixin.qq.com/s/...`），点添加。
这一步只下载公开网页，不消耗任何额度，还会顺便把这篇文章收进来。

> 输入公众号名称也能搜索，但要用公众号后台的登录，并占一次额度。

添加完点「立即抓取」试一次。刷新页面，看每个公众号的结果，以及「最近文章」里正文是否变成「已抓取」。
正文是逐篇下载的，每篇间隔 5–15 秒，文章多时要等几分钟。

### 5. 用 Cloudflare Tunnel 提供订阅地址

每日简报在 GitHub 上运行，访问不到你家里的电脑，所以要用 Cloudflare Tunnel 把**订阅地址这一个路径**开放出去：

1. Cloudflare 控制台 → Zero Trust → Networks → Tunnels → **Create a tunnel**，类型选 Cloudflared，
   按页面提示在这台电脑上安装并运行连接器。
2. 在这条隧道里添加一条 Published application route：
   - 子域名 `rss`，选你的域名
   - **Path 填 `^/feed/`**（只开放订阅地址，管理页不对外）
   - Service URL：`http://localhost:8001`
3. 用手机流量（不连家里 Wi-Fi）打开管理页上显示的订阅地址，能看到内容就成功了。

### 6. 接入每日简报

1. 在主仓库的 `feeds.yaml` 里加一条（或修改已有的「公众号」那条），把域名换成你自己的：

   ```yaml
   - name: 公众号
     url: https://rss.example.com/feed/${WXRSS_FEED_KEY}/all.xml
     group: 公众号
     fulltext: false      # wxrss 已经输出全文
   ```

2. 把口令交给每日简报，值和 `.env` 里的 `FEED_KEY` 一样：
   - 用 GitHub Actions 发送（默认）：仓库 → Settings → Secrets and variables → Actions，新建 secret `WXRSS_FEED_KEY`。
   - 用本机发送（[selfhost](../selfhost/README.md)）：在 `deploy/selfhost/.env` 里填 `WXRSS_FEED_KEY`。

没设口令时，简报会跳过这一条并在日志里提示，不影响其他来源。

## 筛选文章

不是每篇文章都想推送。管理页顶部有两个页面：

- **文章**：所有抓到的文章。可以按公众号、标题/全文搜索，按「推送中 / 被规则筛掉 / 已移除」分类查看。
  勾选后可以批量**移除**（不再推送）、**仍然推送**（无视规则）或**恢复按规则**。
- **筛选规则**：自动决定哪些文章推送。
  - **排除**：标题（或全文）命中任一关键词，就不推送。例如排除标题含「招聘，课程推广，直播预告」的文章。
  - **只保留**：设了之后，这个范围内只推送命中关键词的文章。适合只想看某个号里某类主题的情况。
  - 每条规则可以作用于全部公众号或单个公众号；关键词用逗号分隔、不区分大小写，也可以写成 `/正则/`。
  - 保存前点「试一下」，会列出已保存的文章里有哪些会被命中。

几点说明：

- 文章**不会真的删除**，只是不进订阅。这样下次抓取不会把它当成新文章再拉回来，改了规则也能恢复。
- 手动操作优先于规则：手动移除的不会因为规则变化而重新出现，手动「仍然推送」的也不会被规则筛掉。
- 规则改动后立刻对所有已保存的文章重新计算。已经推送到阅读器里的文章不会被撤回。
- 被「排除」规则筛掉的文章不会去下载正文，可以少发一些请求。
- 「全文」规则要等正文下载后才完全生效；在此之前文章本来也不会进订阅（最多等 24 小时）。

## 可调选项

都在 `.env` 里，改完执行 `docker compose up -d` 生效。

| 选项 | 作用 | 默认 |
|---|---|---|
| `TZ` | 下面这些时间用的时区 | `Asia/Hong_Kong` |
| `FETCH_TIMES` | 每天几点拉文章列表，多个用英文逗号分隔。建议早于每日简报的发送时间 | `14:30` |
| `JITTER_MINUTES` | 每次在上面的时间基础上随机推迟最多几分钟 | `20` |
| `PAGE_SIZE` | 每个公众号每次只看最新几篇 | `5` |
| `COOLDOWN_HOURS` | 被限流后暂停几小时（连续被限流翻倍，最多 48 小时） | `6` |
| `SOURCE_ORDER` | 来源优先顺序 | `weread,mp` |
| `FEED_SIZE` | 订阅地址里最多保留几篇 | `50` |

## 在外网打开管理页（可选）

管理页能删订阅、换登录，所以不要用「网址带口令」的方式公开。这里用 **Cloudflare Access** 挡在前面：
打开 `https://admin.你的域名` 时，Cloudflare 先要你输入邮箱、收验证码，通过后才转到你的电脑。
wxrss 还会再校验 Cloudflare 签发的登录凭证，没经过 Access 的请求一律 404。

**一定先做第 1 步再做第 2 步**，不要让管理页有一刻没有保护。

1. **建 Access 应用**：Cloudflare Zero Trust → Access → Applications → Add an application → **Self-hosted**
   - Application name：`wxrss admin`；Session Duration：`1 week`（多久要重新验证一次）
   - Application domain：子域名 `admin`，选你的域名
   - Policy：Action 选 **Allow**，Include 选 **Emails**，填你自己的邮箱
   - 登录方式用默认的 **One-time PIN**（邮箱验证码）
2. **加隧道路由**：在同一条隧道里再加一条 Published application route：子域名 `admin`，**Path 留空**，Service URL `http://localhost:8001`。
3. **改 `.env`**，先只加两行，然后 `docker compose up -d --build`：

   ```
   ADMIN_HOST=admin.example.com
   ADMIN_EMAILS=你的邮箱
   ```

4. **拿到 AUD 和团队域名**：用手机流量打开 `https://admin.example.com`，完成邮箱验证（这时会显示 not found，正常）。
   运行 `docker compose logs --tail 20`，日志里有一段「还没配置 Cloudflare Access」，把下面两行
   `CF_ACCESS_TEAM_DOMAIN=…`、`CF_ACCESS_AUD=…` 原样复制进 `.env`，再 `docker compose up -d --build`。
   （在 Cloudflare 界面上找到 Application Audience (AUD) Tag 的话，直接填也行。）
5. 再用手机流量打开 `https://admin.example.com`：先出现 Cloudflare 的邮箱验证页，验证后看到管理页就成功了。
   本机的 <http://localhost:8001> 照常可用，不需要验证。

## 日常

| 情况 | 怎么做 |
|---|---|
| 收到「登录已失效」邮件 | 打开 <http://localhost:8001>，对应的来源重新扫码 |
| 页面显示「限流冷却到 …」 | 不用管，到时间自动恢复；别反复点「立即抓取」 |
| 某个公众号一直失败 | 看它那一行的错误信息；可以先「暂停」它 |
| 某篇文章不想推送 | 「文章」页里移除它；同类文章多的话在「筛选规则」里加一条排除规则 |
| 更新 wxrss | 在仓库根目录 `git pull`，再回到 `deploy/wxrss` 执行 `docker compose up -d --build` |
| 看日志 | `docker compose logs --tail 100` |
| 备份 | 复制 `deploy/wxrss/data` 目录（数据库和登录状态都在里面） |

## 排错

- **微信读书扫码后登录不上**：日志里会打印返回的字段名（不含值），可以据此判断是哪一步失败。
- **微信读书返回 `-2012`、`-2041`**：可能是登录失效，也可能是限流，程序会再验证一次登录来区分，通常不用管。
- **其他报错**：把 `docker compose logs --tail 100` 的输出贴给 Claude 一起看（里面如果有 Cookie、token 之类的长串，先打码）。
