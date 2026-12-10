"""HTTP server: public feeds under /feed/<FEED_KEY>/, a small local-only admin page for the rest."""
from __future__ import annotations

import hmac
import json
import logging
import re
import threading
from datetime import datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import access, db, feed, jobs, mp, notify, weread
from .base import SourceError
from .config import settings

log = logging.getLogger("wxrss")

STYLE = """
body{font:15px/1.6 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;max-width:960px;margin:24px auto;padding:0 16px;color:#222}
h1{font-size:22px}h2{font-size:17px;margin-top:28px;border-bottom:1px solid #eee;padding-bottom:4px}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #eee;padding:6px 8px;text-align:left;vertical-align:top}
.ok{color:#18794e}.bad{color:#c4320a}.muted{color:#888}code{background:#f4f4f4;padding:1px 4px;border-radius:3px;word-break:break-all}
button,.btn{padding:5px 12px;border:1px solid #bbb;border-radius:4px;background:#fafafa;cursor:pointer;text-decoration:none;color:#222;font-size:14px}
input[type=text]{width:70%;padding:6px}form.inline{display:inline}.card{border:1px solid #e5e5e5;border-radius:6px;padding:12px 16px;margin:8px 0}
"""


def fmt(ts: int | None) -> str:
    if not ts:
        return "—"
    return datetime.fromtimestamp(ts, settings.tz).strftime("%m-%d %H:%M")


def page(title: str, body: str) -> bytes:
    return (f"<!doctype html><html lang=zh><head><meta charset=utf-8><title>{escape(title)}</title>"
            f"<meta name=viewport content='width=device-width,initial-scale=1'><style>{STYLE}</style></head>"
            f"<body>{body}</body></html>").encode()


def login_status(name: str) -> str:
    s = (weread if name == "weread" else mp).session()
    if not s:
        return '<span class="muted">未登录</span>'
    if s.get("expired"):
        return f'<span class="bad">已失效（{fmt(s.get("expired_at"))}，{escape(s.get("expired_reason", ""))}）</span>'
    return f'<span class="ok">已登录</span> <span class="muted">{fmt(s.get("logged_at"))}</span>'


def cooldown_status(name: str) -> str:
    cd = jobs.cooldown(name)
    if cd["until"] > db.now():
        return f'<span class="bad">限流冷却到 {fmt(cd["until"])}</span>'
    return '<span class="ok">正常</span>'


def dashboard(msg: str = "") -> bytes:
    accounts = db.q("""SELECT c.*, (SELECT COUNT(*) FROM articles a WHERE a.account_id = c.id) AS n
                       FROM accounts c ORDER BY c.added_at""")
    recent = db.q("""SELECT a.title, a.link, a.published, a.content_state, a.source, c.name FROM articles a
                     LEFT JOIN accounts c ON c.id = a.account_id ORDER BY a.published DESC LIMIT 20""")
    last = db.get("last_run") or {}
    key_ok = bool(settings.feed_key)
    h = ["<h1>公众号 RSS</h1>"]
    if msg:
        h.append(f'<div class="card">{msg}</div>')
    if not key_ok:
        h.append('<div class="card bad">没有设置 FEED_KEY，订阅地址不可用。请在 .env 里设置后重启。</div>')
    if not notify.configured():
        h.append('<div class="card bad">没有配置邮件（SMTP_USER / SMTP_PASSWORD / NOTIFY_TO），登录失效时收不到提醒。</div>')

    h.append("<h2>登录</h2><table><tr><th>数据源</th><th>登录</th><th>限流</th><th></th></tr>")
    h.append(f"<tr><td>微信读书（优先）</td><td>{login_status('weread')}</td><td>{cooldown_status('weread')}</td>"
             f"<td><a class=btn href='/login/weread'>扫码登录</a></td></tr>")
    h.append(f"<tr><td>公众号后台（备用）</td><td>{login_status('mp')}</td><td>{cooldown_status('mp')}</td>"
             f"<td><a class=btn href='/login/mp'>扫码登录</a></td></tr>")
    h.append(f"<tr><td>文章正文（公开网页）</td><td class=muted>无需登录</td><td>{cooldown_status('content')}</td><td></td></tr></table>")

    state = "抓取中…" if jobs.running() else f"下次定时：{fmt(db.get('next_run'))}"
    h.append(f"<h2>抓取</h2><p>{state}　上次：{fmt(last.get('at'))}（{escape(last.get('reason', '—'))}）　"
             "<form class=inline method=post action='/run'><button>立即抓取</button></form></p>")
    if last.get("results"):
        h.append("<ul>" + "".join(f"<li>{escape(r)}</li>" for r in last["results"]) + "</ul>")

    h.append("<h2>订阅地址</h2>")
    if key_ok:
        h.append(f"<p>全部：<code>{escape(settings.feed_url('all.xml'))}</code></p>")
    h.append("<h2>公众号</h2><form method=post action='/accounts/add'>"
             "<input type=text name=q placeholder='贴一篇该公众号的文章链接（推荐，不耗额度）或输入公众号名称搜索'> "
             "<button>添加</button></form><table><tr><th>名称</th><th>文章</th><th>上次成功</th><th>状态</th><th></th></tr>")
    for a in accounts:
        status = (f'<span class="bad">{escape(a["last_error"])}</span>' if a["last_error"]
                  else f'<span class="muted">{escape(jobs.SOURCE_NAMES.get(a["last_source"] or "", ""))}</span>')
        if not a["enabled"]:
            status = '<span class="muted">已暂停</span>'
        url = settings.feed_url(f"{a['id']}.xml") if key_ok else ""
        h.append(f"<tr><td>{escape(a['name'])}<br><code class=muted>{escape(url)}</code></td><td>{a['n']}</td>"
                 f"<td>{fmt(a['last_ok_at'])}</td><td>{status}</td><td>"
                 f"<form class=inline method=post action='/accounts/{a['id']}/toggle'><button>{'暂停' if a['enabled'] else '恢复'}</button></form> "
                 f"<form class=inline method=post action='/accounts/{a['id']}/delete' onsubmit=\"return confirm('删除这个公众号和它的文章？')\"><button>删除</button></form>"
                 "</td></tr>")
    h.append("</table><h2>最近文章</h2><table><tr><th>时间</th><th>公众号</th><th>标题</th><th>正文</th></tr>")
    names = {0: '<span class="muted">待抓取</span>', 1: '<span class="ok">已抓取</span>', 2: '<span class="bad">放弃（只有摘要）</span>'}
    for r in recent:
        h.append(f"<tr><td>{fmt(r['published'])}</td><td>{escape(r['name'] or '')}</td>"
                 f"<td><a href='{escape(r['link'])}' target=_blank>{escape(r['title'])}</a></td><td>{names.get(r['content_state'], '')}</td></tr>")
    h.append("</table>")
    return page("公众号 RSS", "".join(h))


LOGIN_PAGE = """<h1>{title}</h1><p>{hint}</p><div class=card style="text-align:center">
<img id=qr src="{qr}?t={t}" style="width:240px;height:240px" alt="二维码"><p id=st class=muted>等待扫码</p>
<button onclick="location.reload()">刷新二维码</button> <a class=btn href="/">返回</a></div>
<script>
async function poll(){{
  try{{ const r = await fetch("{status}"); const d = await r.json();
    document.getElementById("st").textContent = d.msg;
    if(d.state==="ok"){{ setTimeout(()=>location.href="/", 800); return; }}
    if(d.state==="expired"||d.state==="error"){{ return; }}
  }}catch(e){{ document.getElementById("st").textContent = "连接出错，重试中…"; }}
  setTimeout(poll, 2000);
}}
document.getElementById("qr").onload = poll;
</script>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "wxrss"

    def log_message(self, fmt_: str, *args) -> None:  # quieter access log
        log.debug("%s - %s", self.address_string(), fmt_ % args)

    # -- helpers --
    def _local(self) -> bool:
        """May this request use the admin page? Local browser, or Cloudflare Access on ADMIN_HOST."""
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        via_cf = bool(self.headers.get("Cf-Connecting-Ip") or self.headers.get("Cf-Ray"))
        if not via_cf and host in ("localhost", "127.0.0.1", "[::1]"):
            return True
        if not access.enabled() or host != settings.admin_host:
            return False
        token = self.headers.get("Cf-Access-Jwt-Assertion")
        if not token:
            m = re.search(r"(?:^|;\s*)CF_Authorization=([^;]+)", self.headers.get("Cookie") or "")
            token = m.group(1) if m else None
        if not access.user(token):
            return False
        if self.command == "POST":  # forms must come from our own page
            origin = urlparse(self.headers.get("Origin") or self.headers.get("Referer") or "").hostname
            return origin == settings.admin_host
        return True

    def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8", extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _redirect(self, to: str = "/") -> None:
        self._send(303, b"", extra={"Location": to})

    def _json(self, obj: dict) -> None:
        self._send(200, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _form(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode() if n else ""
        return {k: v[0] for k, v in parse_qs(raw).items()}

    def _not_found(self) -> None:
        self._send(404, b"not found", "text/plain")

    # -- routes --
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        m = re.fullmatch(r"/feed/([^/]+)/([0-9A-Za-z_.-]+)", path)
        if m:
            return self._feed(m.group(1), m.group(2))
        if not self._local():
            return self._not_found()
        try:
            if path == "/":
                return self._send(200, dashboard())
            if path == "/login/mp":
                return self._send(200, page("公众号后台登录", LOGIN_PAGE.format(
                    title="公众号后台扫码登录", hint="用<b>你管理的公众号</b>绑定的微信扫码，并在手机上确认。",
                    qr="/login/mp/qr", status="/login/mp/status", t=db.now())))
            if path == "/login/mp/qr":
                return self._send(200, mp.Login.start(), "image/png")
            if path == "/login/mp/status":
                res = mp.Login.poll()
                if res["state"] == "ok":
                    notify.clear("expired:mp")
                return self._json(res)
            if path == "/login/weread":
                return self._send(200, page("微信读书登录", LOGIN_PAGE.format(
                    title="微信读书扫码登录", hint="用微信扫码，并在手机上确认登录微信读书网页版。",
                    qr="/login/weread/qr", status="/login/weread/status", t=db.now())))
            if path == "/login/weread/qr":
                return self._send(200, weread.Login.start(), "image/svg+xml")
            if path == "/login/weread/status":
                res = weread.Login.poll()
                if res["state"] == "ok":
                    notify.clear("expired:weread")
                return self._json(res)
        except SourceError as e:
            if path.endswith("/status"):
                return self._json({"state": "error", "msg": str(e)})
            return self._send(502, page("出错了", f"<p class=bad>{escape(str(e))}</p><a class=btn href='/'>返回</a>"))
        except Exception as e:  # noqa: BLE001
            log.exception("request failed: %s", path)
            if path.endswith("/status"):
                return self._json({"state": "error", "msg": f"出错：{e}"})
            return self._send(500, page("出错了", f"<p class=bad>{escape(str(e))}</p><a class=btn href='/'>返回</a>"))
        return self._not_found()

    def do_POST(self) -> None:
        if not self._local():
            return self._not_found()
        path = urlparse(self.path).path
        form = self._form()
        try:
            if path == "/run":
                threading.Thread(target=jobs.run, args=("手动",), daemon=True).start()
                return self._redirect()
            if path == "/accounts/add":
                q = (form.get("q") or "").strip()
                if not q:
                    return self._redirect()
                if q.startswith("http"):
                    acct = jobs.add_by_link(q)
                    return self._send(200, dashboard(f"已添加 <b>{escape(acct['name'])}</b>，并导入了这篇文章。"))
                results = mp.search(q)
                rows = "".join(
                    f"<tr><td>{escape(r['name'] or '')}</td><td class=muted>{escape(r['alias'] or '')}</td><td>"
                    f"<form method=post action='/accounts/add_biz'><input type=hidden name=biz value='{escape(r['biz'])}'>"
                    f"<input type=hidden name=name value='{escape(r['name'] or '')}'>"
                    f"<input type=hidden name=avatar value='{escape(r['avatar'] or '')}'><button>添加</button></form></td></tr>"
                    for r in results) or "<tr><td colspan=3>没有搜到</td></tr>"
                return self._send(200, page("搜索结果", f"<h1>搜索：{escape(q)}</h1><table>{rows}</table>"
                                                      "<p><a class=btn href='/'>返回</a></p>"))
            if path == "/accounts/add_biz":
                acct = jobs.upsert_account(form["biz"], form.get("name") or "未命名公众号", form.get("avatar") or None)
                return self._send(200, dashboard(f"已添加 <b>{escape(acct['name'])}</b>，下次抓取时会拉取文章。"))
            m = re.fullmatch(r"/accounts/(\d+)/(toggle|delete)", path)
            if m:
                if m.group(2) == "toggle":
                    db.x("UPDATE accounts SET enabled = 1 - enabled WHERE id = ?", (m.group(1),))
                else:
                    db.x("DELETE FROM articles WHERE account_id = ?", (m.group(1),))
                    db.x("DELETE FROM accounts WHERE id = ?", (m.group(1),))
                return self._redirect()
        except (SourceError, ValueError) as e:
            return self._send(200, dashboard(f'<span class="bad">{escape(str(e))}</span>'))
        except Exception as e:  # noqa: BLE001
            log.exception("request failed: %s", path)
            return self._send(200, dashboard(f'<span class="bad">出错：{escape(str(e))}</span>'))
        return self._not_found()

    def _feed(self, key: str, name: str) -> None:
        if not settings.feed_key or not hmac.compare_digest(key, settings.feed_key):
            return self._not_found()
        stem = name.rsplit(".", 1)[0]
        if stem == "all":
            title, rows = "公众号", feed.items()
        else:
            acct = db.q("SELECT name FROM accounts WHERE id = ?", (stem,))
            if not acct:
                return self._not_found()
            title, rows = acct[0]["name"], feed.items(stem)
        xml = feed.render(title, settings.feed_url(name), rows)
        self._send(200, xml.encode(), "application/rss+xml; charset=utf-8")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%m-%d %H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    db.conn()
    if not settings.feed_key:
        log.warning("FEED_KEY 未设置：订阅地址不可用")
    threading.Thread(target=jobs.scheduler, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", settings.port), Handler)
    log.info("wxrss 已启动：本机打开 http://localhost:%s", settings.port)
    srv.serve_forever()


if __name__ == "__main__":
    main()
