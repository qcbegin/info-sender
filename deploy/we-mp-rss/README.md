# 在 Windows PC 上部署 we-mp-rss（公众号 → RSS）

整体结构：

```
微信公众号平台 ← we-mp-rss（Docker，PC 本机 127.0.0.1:8001）
                     ↑ 只放行 /rss、/feed 路径
             Cloudflare Tunnel（PC 主动连出去，不需要公网 IP）
                     ↑
   https://rss.你的域名/rss/xxx ← GitHub Actions 每天抓取 → Kindle
```

管理后台只在 PC 本机打开（http://localhost:8001），外网只能访问 RSS。

> 说明：we-mp-rss 的部分细节（默认管理员账号、RSS 路径格式、环境变量是否全部生效）
> 官方文档没写清楚，下面遇到时会标出来，以你实际看到的界面为准。

---

## 0. 准备

- 一个**你自己是管理员的公众号**（个人订阅号就行，免费注册：mp.weixin.qq.com）。
  we-mp-rss 是借用公众号后台的「搜索其他公众号文章」接口来抓文章的，扫码授权要用这个号的管理员微信。
- 一个已经托管在 Cloudflare 的域名，下面假设用子域名 `rss.example.com`。

先确认校园网放行 Cloudflare Tunnel 的端口。PowerShell 里运行：

```powershell
Test-NetConnection region1.v2.argotunnel.com -Port 7844
```

`TcpTestSucceeded : True` 就可以继续。如果是 `False`，说明 7844 端口被校园网挡了，Cloudflare Tunnel 用不了，改用 Tailscale Funnel（告诉我，我改方案）。

## 1. 让 PC 一直在线

1. **设置 → 系统 → 电源**：「接通电源后进入睡眠」改为「从不」。
2. **自动登录 Windows**（Docker Desktop 需要登录用户后才会启动）：
   `Win + R` 输入 `netplwiz`，取消勾选「要使用本计算机，用户必须输入用户名和密码」。
   如果没有这个选项：设置 → 账户 → 登录选项，关闭「为了提高安全性，仅允许 Windows Hello 登录」后再试。
3. 可选：BIOS 里打开「断电恢复后自动开机」（Restore on AC Power Loss）。
4. 设置 → Windows 更新 → 高级选项 → 「使用时段」设成全天，减少半夜自动重启。

## 2. 安装 Docker Desktop

1. 从 docker.com 下载安装 Docker Desktop，安装时选 WSL 2 后端，装完按提示重启。
2. Docker Desktop → Settings → General：勾选 **Start Docker Desktop when you sign in to your computer**。

## 3. 启动 we-mp-rss

1. 建一个目录，例如 `C:\we-mp-rss`，把本目录的 `docker-compose.yml`、`.env.example` 复制进去。
2. 把 `.env.example` 复制一份改名为 `.env`，修改：
   - `SECRET_KEY`：换成随机字符串（文件里有生成命令）
   - `RSS_BASE_URL`：`https://rss.example.com/`（换成你的子域名）
3. 在该目录打开 PowerShell：

   ```powershell
   cd C:\we-mp-rss
   docker compose up -d
   docker compose logs -f     # 看启动日志，Ctrl+C 退出（不会停止服务）
   ```

4. 浏览器打开 http://localhost:8001 。
   - **管理员账号**：官方文档没写默认账号密码。首次打开如果要求登录，先看上面的启动日志里有没有打印初始账号，或者看 `data` 目录下的 `config.yaml`。进去后第一时间改密码。
   - 如果 `.env` 里的某个设置没生效，到 `C:\we-mp-rss\data\config.yaml` 里改同名项，然后 `docker compose restart`。

## 4. 授权并添加公众号

1. 在管理界面里找到扫码授权，用**公众号管理员的微信**扫码。
2. 搜索并添加你想订阅的公众号。
3. 在公众号列表里复制它的 **RSS 链接**，记下路径的样子（文档里提到的是 `/rss/<id>`）。
   浏览器先在本机打开 `http://localhost:8001/rss/<id>` 确认能看到文章。

授权大约几天会过期，过期后在这里重新扫码即可。可以在 `.env` 里配飞书 / 钉钉 / 企业微信机器人的 webhook，过期时会收到提醒。

## 5. 配置 Cloudflare Tunnel（只暴露 RSS）

1. 登录 Cloudflare 控制台 → **Zero Trust** → Networks → **Tunnels** → Create a tunnel → 选 **Cloudflared**，名字随便填（如 `campus-pc`）。
2. 选择 Windows，按页面提示下载 `cloudflared`，用**管理员身份**的 PowerShell 运行页面给出的那一行：

   ```powershell
   cloudflared.exe service install <页面给的长 token>
   ```

   它会装成 Windows 服务，开机自动运行（不需要登录用户）。页面上显示 Connector 状态为 Healthy 即可。
3. 下一步添加 **Public Hostname**：
   - Subdomain：`rss`，Domain：选你的域名
   - **Path**：`^/(rss|feed)/`
   - Service：`HTTP`，URL：`localhost:8001`

   只配置这一条。这样 `https://rss.example.com/rss/...` 能访问，而 `https://rss.example.com/`（管理后台）会返回 404。
   如果第 4 步看到的 RSS 链接不是 `/rss/` 或 `/feed/` 开头，把 Path 改成对应的前缀。
4. 在手机流量下（不连校园网）打开：
   - `https://rss.example.com/rss/<id>` → 应该能看到 RSS
   - `https://rss.example.com/` → 应该打不开（404），说明后台没暴露

## 6. 接入每日简报

在仓库的 `feeds.yaml` 里加：

```yaml
  - name: 某某公众号
    url: https://rss.example.com/rss/<id>
    group: 公众号
    fulltext: false      # we-mp-rss 已输出全文
```

把实际的订阅地址发给我，我来加。

## 日常维护

| 情况 | 怎么做 |
|---|---|
| 收到授权过期提醒 / 公众号不更新了 | 打开 http://localhost:8001 重新扫码 |
| 升级 we-mp-rss | `cd C:\we-mp-rss; docker compose pull; docker compose up -d` |
| 看日志 | `docker compose logs --tail 200` |
| 备份 | 复制整个 `C:\we-mp-rss\data` 目录 |

注意事项：

- **别订太多、别抓太勤**：公众号后台的接口有频率限制，抓太频繁可能被临时封禁。每天推送一次的话，保持默认间隔就够了。
- **安全**：项目文档提到过一次入侵事件（Issue #485）。所以这里只把端口绑在 127.0.0.1、后台不暴露到外网；升级前看一眼项目的更新说明。
- 学校如果不允许在校园网里跑服务，请先确认规定。
