"""HTML for the admin page: a dashboard-style layout that works on phones and desktops."""
from __future__ import annotations

import threading
from datetime import datetime
from html import escape
from urllib.parse import urlencode

from . import db, filters, jobs, mp, notify, weread
from .config import settings

# Who is looking at the page, set per request by the HTTP handler (one thread per request).
ctx = threading.local()

STYLE = """
:root{
  --bg:#f2f2f2;--surface:#fff;--surface-2:#fafafa;--text:#313131;--muted:#6b6b6b;--border:#d9d9d9;--border-soft:#ebebeb;
  --primary:#0051c3;--primary-hover:#003681;--primary-soft:#ebf3ff;--accent:#f6821f;
  --ok:#1e7c3a;--ok-bg:#e6f4ea;--warn:#8a5300;--warn-bg:#fff4e0;--bad:#b3261e;--bad-bg:#fdecea;--idle-bg:#eef0f2;
  --radius:8px;--shadow:0 1px 2px rgba(0,0,0,.05);
}
@media (prefers-color-scheme:dark){:root{
  --bg:#1d1d1d;--surface:#262626;--surface-2:#2d2d2d;--text:#e8e8e8;--muted:#a3a3a3;--border:#3d3d3d;--border-soft:#333;
  --primary:#4d9bff;--primary-hover:#7db5ff;--primary-soft:#1f2f45;
  --ok:#6fcf8b;--ok-bg:#1d3326;--warn:#f0b35a;--warn-bg:#3a2d17;--bad:#ff8a80;--bad-bg:#3d1f1d;--idle-bg:#333;
  --shadow:none;
}
.btn.primary{color:#0b1a2e}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--text);
  font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif}
a{color:var(--primary);text-decoration:none}a:hover{text-decoration:underline}
.wrap{max-width:1120px;margin:0 auto;padding:0 20px}
.top{background:var(--surface);border-bottom:1px solid var(--border);position:sticky;top:0;z-index:5}
.top .wrap{display:flex;align-items:center;gap:12px;height:56px}
.brand{display:flex;align-items:center;gap:10px;font-weight:600;font-size:15px;color:var(--text)}
.brand:hover{text-decoration:none}
.logo{width:28px;height:28px;border-radius:7px;background:var(--accent);display:grid;place-items:center;flex:none}
.logo svg{width:16px;height:16px;fill:#fff}
.who{margin-left:auto;display:flex;align-items:center;gap:10px;color:var(--muted);font-size:13px;min-width:0}
.who span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
main{padding:24px 0 48px}
.head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;margin-bottom:20px}
.head h1{font-size:24px;line-height:1.25;font-weight:600;margin:0}
.head p{margin:4px 0 0;color:var(--muted)}
.card{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--shadow);margin-bottom:20px;overflow:hidden}
.card-h{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px 20px;border-bottom:1px solid var(--border-soft)}
.card-h h2{font-size:16px;font-weight:600;margin:0}
.card-h p{margin:2px 0 0;color:var(--muted);font-size:13px}
.card-b{padding:16px 20px}
.card-f{padding:12px 20px;background:var(--surface-2);border-top:1px solid var(--border-soft);color:var(--muted);font-size:13px}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-bottom:20px}
.stat{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--shadow);padding:14px 18px;min-width:0}
.stat .k{color:var(--muted);font-size:13px}
.stat .v{font-size:22px;font-weight:600;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.stat .s{color:var(--muted);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:34px;padding:0 14px;border-radius:6px;
  border:1px solid var(--border);background:var(--surface);color:var(--text);font:inherit;font-weight:500;cursor:pointer;white-space:nowrap}
.btn:hover{background:var(--surface-2);text-decoration:none}
.btn:disabled{opacity:.6;cursor:default}
.btn.primary{background:var(--primary);border-color:var(--primary);color:#fff}
.btn.primary:hover{background:var(--primary-hover);border-color:var(--primary-hover)}
.btn.danger{color:var(--bad)}.btn.danger:hover{background:var(--bad-bg);border-color:var(--bad)}
.btn.sm{height:28px;padding:0 10px;font-size:13px}
.btn.link{border:0;background:none;color:var(--primary);padding:0 4px;height:auto}
.btn.link:hover{background:none;text-decoration:underline}
form.inline{display:inline}
.actions{display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end}
.pill{display:inline-flex;align-items:center;gap:6px;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:500;white-space:nowrap;background:var(--idle-bg);color:var(--muted)}
.pill::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}
.pill.ok{background:var(--ok-bg);color:var(--ok)}.pill.warn{background:var(--warn-bg);color:var(--warn)}.pill.bad{background:var(--bad-bg);color:var(--bad)}
.muted{color:var(--muted)}.small{font-size:12px}
.alert{display:flex;gap:10px;align-items:flex-start;padding:12px 16px;border-radius:var(--radius);border:1px solid;margin-bottom:16px}
.alert.ok{background:var(--ok-bg);border-color:transparent;color:var(--ok)}
.alert.info{background:var(--primary-soft);border-color:transparent;color:var(--primary)}
.alert.warn{background:var(--warn-bg);border-color:transparent;color:var(--warn)}
.alert.bad{background:var(--bad-bg);border-color:transparent;color:var(--bad)}
.alert b{color:inherit}
.src{display:grid;grid-template-columns:minmax(0,1fr) auto auto auto;gap:12px 20px;align-items:center;padding:14px 20px;border-bottom:1px solid var(--border-soft)}
.src:last-child{border-bottom:0}
.src .name{font-weight:600}.src .desc{color:var(--muted);font-size:13px}
.src .detail{grid-column:1/-1;margin-top:-6px}
.field{display:flex;gap:8px;align-items:center}
.field input,.url{flex:1;min-width:0;height:34px;padding:0 10px;border:1px solid var(--border);border-radius:6px;background:var(--surface);color:var(--text);font:inherit}
.field input:focus{outline:2px solid var(--primary-soft);border-color:var(--primary)}
.url{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px;background:var(--surface-2);color:var(--muted)}
.field+.field{margin-top:10px}
.label{font-size:13px;font-weight:500;margin-bottom:6px}
table.list{width:100%;border-collapse:collapse}
.list th{font-size:12px;font-weight:600;color:var(--muted);text-align:left;padding:10px 20px;background:var(--surface-2);border-bottom:1px solid var(--border-soft);white-space:nowrap}
.list td{padding:12px 20px;border-bottom:1px solid var(--border-soft);vertical-align:middle}
.list tr:last-child td{border-bottom:0}
.list tbody tr:hover td{background:var(--surface-2)}
.list .num{text-align:right;font-variant-numeric:tabular-nums}
.list .t{max-width:460px}
.list .t a{color:var(--text)}.list .t a:hover{color:var(--primary)}
.acct{display:flex;align-items:center;gap:10px;min-width:0}
.avatar{width:32px;height:32px;border-radius:50%;background:var(--primary-soft);color:var(--primary);display:grid;place-items:center;font-weight:600;flex:none}
.err{color:var(--bad);font-size:12px;margin-top:2px;word-break:break-all}
.empty{padding:32px 20px;text-align:center;color:var(--muted)}
.log{margin:0;padding:0;list-style:none}
.log li{padding:6px 0;border-bottom:1px dashed var(--border-soft);word-break:break-all}.log li:last-child{border-bottom:0}
.qrbox{width:240px;height:240px;margin:8px auto 16px;padding:12px;background:#fff;border:1px solid var(--border);border-radius:var(--radius)}
.qrbox img{width:100%;height:100%;display:block}
.steps{margin:0 0 4px;padding-left:20px;color:var(--muted)}
.status{display:flex;align-items:center;justify-content:center;gap:8px;margin-bottom:16px;font-weight:500}
.spin{width:14px;height:14px;border:2px solid var(--border);border-top-color:var(--primary);border-radius:50%;animation:s 1s linear infinite}
@keyframes s{to{transform:rotate(360deg)}}
.narrow{max-width:480px;margin:0 auto}
.nav{display:flex;gap:2px;margin-left:12px;height:100%}
.nav a{display:flex;align-items:center;padding:0 12px;color:var(--muted);font-weight:500;border-bottom:2px solid transparent}
.nav a:hover{color:var(--text);text-decoration:none}
.nav a.on{color:var(--text);border-bottom-color:var(--accent)}
select,.field select{height:34px;padding:0 8px;border:1px solid var(--border);border-radius:6px;background:var(--surface);color:var(--text);font:inherit;min-width:0}
.form-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-bottom:12px}
.form-grid label{display:flex;flex-direction:column;gap:6px;font-size:13px;font-weight:500}
.form-grid select{width:100%}
.hint{color:var(--muted);font-size:12px;margin-top:6px}
.tabs{display:flex;gap:6px;flex-wrap:wrap;padding:12px 20px;border-bottom:1px solid var(--border-soft)}
.tabs a{padding:4px 12px;border-radius:999px;color:var(--muted);font-size:13px;background:var(--surface-2);border:1px solid var(--border-soft)}
.tabs a:hover{text-decoration:none;color:var(--text)}
.tabs a.on{background:var(--primary-soft);color:var(--primary);border-color:transparent;font-weight:500}
.tabs .n{margin-left:4px;opacity:.75}
.bulk{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:10px 20px;background:var(--surface-2);border-bottom:1px solid var(--border-soft);font-size:13px}
.bulk .sel{margin-right:auto;color:var(--muted)}
.check{display:flex;gap:10px;align-items:flex-start}
.check input{margin-top:4px;flex:none;width:16px;height:16px}
.reason{color:var(--warn);font-size:12px;margin-top:2px}
.list .t .meta{color:var(--muted);font-size:12px;font-weight:400}
tr.dim td .t-a{color:var(--muted)}
.pager{display:flex;justify-content:space-between;align-items:center;gap:12px}
.kw{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px;background:var(--surface-2);border:1px solid var(--border-soft);border-radius:4px;padding:1px 6px;word-break:break-all}
mark{background:var(--warn-bg);color:var(--warn);border-radius:3px;padding:0 2px}
@media (max-width:860px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:720px){
  .wrap{padding:0 14px}
  .top .wrap{height:auto;flex-wrap:wrap;padding-top:8px}
  .nav{order:3;width:100%;margin:0 -12px;height:40px;overflow-x:auto}
  .form-grid{grid-template-columns:1fr}
  select{height:38px;font-size:16px}
  .tabs,.bulk{padding:10px 16px}
  main{padding:16px 0 32px}
  .head{flex-direction:column;align-items:stretch}
  .head h1{font-size:21px}
  .head .btn{width:100%;height:40px}
  .stats{gap:10px;margin-bottom:16px}
  .stat{padding:12px 14px}.stat .v{font-size:18px}
  .card{margin-bottom:16px}
  .card-h,.card-b{padding:14px 16px}
  .src{grid-template-columns:minmax(0,1fr) auto;padding:14px 16px;gap:8px 12px}
  .src .detail{order:1;margin-top:0}.src .go{order:2;grid-column:1/-1}.src .go .btn{width:100%;height:38px}
  .field{flex-wrap:wrap}.field .btn{flex:1;height:38px}.field input,.url{flex-basis:100%;height:38px;font-size:16px}
  .url{font-size:13px}
  .list thead{display:none}
  .list,.list tbody,.list tr,.list td{display:block;width:100%}
  .list tr{padding:12px 16px;border-bottom:1px solid var(--border-soft)}
  .list tr:last-child{border-bottom:0}
  .list tbody tr:hover td{background:none}
  .list td{padding:3px 0;border:0;display:flex;justify-content:space-between;align-items:center;gap:12px;text-align:right}
  .list td::before{content:attr(data-label);color:var(--muted);font-size:13px;text-align:left;flex:none}
  .list td.main{display:block;text-align:left;padding-bottom:6px}.list td.main::before{content:none}
  .list td.t{max-width:none;font-weight:500}
  .list td.act{padding-top:8px;justify-content:stretch}.list td.act::before{content:none}
  .list td.act .actions{width:100%;justify-content:stretch}.list td.act .actions>*{flex:1}.list td.act .btn{width:100%;height:36px}
  .list .num{text-align:right}
}
"""

SCRIPT = """
document.addEventListener('click',e=>{
  const b=e.target.closest('[data-copy]'); if(!b) return;
  const t=b.dataset.copy, o=b.textContent;
  const done=()=>{b.textContent='已复制';setTimeout(()=>b.textContent=o,1500)};
  if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t).then(done,()=>fallback())}else fallback();
  function fallback(){const i=document.createElement('textarea');i.value=t;i.style.position='fixed';i.style.opacity='0';
    document.body.appendChild(i);i.select();try{document.execCommand('copy');done()}catch(_){prompt('复制这个地址',t)}i.remove()}
});
document.addEventListener('submit',e=>{
  if(e.defaultPrevented) return;
  e.target.querySelectorAll('button').forEach(b=>{b.disabled=true;b.dataset.busy&&(b.textContent=b.dataset.busy)});
});
"""

RSS_ICON = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 3a16 16 0 0 1 16 16h-3A13 13 0 0 0 5 6V3zm0 6a10 10 0 0 1 10 10h-3a7 7 0 0 0-7-7'
            'V9zm2 7.5a2 2 0 1 1 0 4 2 2 0 0 1 0-4z"/></svg>')


def fmt(ts: int | None) -> str:
    if not ts:
        return "—"
    return datetime.fromtimestamp(ts, settings.tz).strftime("%m-%d %H:%M")


def pill(text: str, kind: str = "") -> str:
    return f'<span class="pill {kind}">{escape(text)}</span>'


def alert(html: str, kind: str = "info") -> str:
    return f'<div class="alert {kind}" role="status"><div>{html}</div></div>'


NAV = (("/", "概览"), ("/articles", "文章"), ("/rules", "筛选规则"))


def page(title: str, body: str, extra_head: str = "", active: str = "") -> bytes:
    nav = "".join(f"<a href='{href}'{' class=on' if href == active else ''}>{label}</a>" for href, label in NAV)
    email = getattr(ctx, "email", None)
    who = (f'<span title="{escape(email)}">{escape(email)}</span>'
           f'<a class="btn sm" href="/cdn-cgi/access/logout">退出</a>') if email else '<span>本机</span>'
    return (
        "<!doctype html><html lang=zh-CN><head><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        "<meta name=color-scheme content='light dark'><meta name=theme-color content='#f6821f'>"
        f"<title>{escape(title)} · 公众号 RSS</title><style>{STYLE}</style>{extra_head}</head><body>"
        f"<header class=top><div class=wrap><a class=brand href='/'><span class=logo>{RSS_ICON}</span>公众号 RSS</a>"
        f"<nav class=nav>{nav}</nav><div class=who>{who}</div></div></header>"
        f"<main><div class=wrap>{body}</div></main><script>{SCRIPT}</script></body></html>"
    ).encode()


def copy_field(url: str) -> str:
    u = escape(url)
    return (f'<div class=field><input class=url readonly value="{u}" onfocus="this.select()" aria-label="订阅地址">'
            f'<button type=button class=btn data-copy="{u}">复制</button></div>')


def _login(name: str) -> tuple[str, str]:
    """(pill, detail) for a data source's login state."""
    s = (weread if name == "weread" else mp).session()
    if not s:
        return pill("未登录"), ""
    if s.get("expired"):
        return pill("已失效", "bad"), f"失效于 {fmt(s.get('expired_at'))}：{escape(s.get('expired_reason', ''))}"
    return pill("已登录", "ok"), ""


def _cooldown(name: str) -> str:
    cd = jobs.cooldown(name)
    if cd["until"] > db.now():
        return pill(f"限流冷却至 {fmt(cd['until'])}", "warn")
    return pill("未限流", "ok")


def _source_row(name: str, title: str, desc: str, login: str | None) -> str:
    if login:
        lp, detail = _login(name)
        go = f"<div class=go><a class=btn href='{login}'>扫码登录</a></div>"
    else:
        lp, detail, go = pill("无需登录"), "", "<div class=go></div>"
    detail = f"<div class='detail err'>{detail}</div>" if detail else ""
    return (f"<div class=src><div><div class=name>{title}</div><div class=desc>{desc}</div></div>"
            f"<div>{lp}</div><div>{_cooldown(name)}</div>{go}{detail}</div>")


def dashboard(msg: str = "", kind: str = "ok") -> bytes:
    accounts = db.q("""SELECT c.*, (SELECT COUNT(*) FROM articles a WHERE a.account_id = c.id) AS n
                       FROM accounts c ORDER BY c.added_at""")
    recent = db.q("""SELECT a.title, a.link, a.published, a.content_state, a.source, a.manual, a.filtered,
                     a.filter_reason, c.name FROM articles a
                     LEFT JOIN accounts c ON c.id = a.account_id ORDER BY a.published DESC LIMIT 20""")
    total = db.q("SELECT COUNT(*) AS n FROM articles")[0]["n"]
    shown = db.q(f"SELECT COUNT(*) AS n FROM articles a WHERE {filters.VISIBLE_SQL}")[0]["n"]
    last = db.get("last_run") or {}
    key_ok = bool(settings.feed_key)
    running = jobs.running()
    h: list[str] = []

    run_btn = ("<form class=inline method=post action='/run'>"
               f"<button class='btn primary' data-busy='已开始…'{' disabled' if running else ''}>"
               f"{'抓取中…' if running else '立即抓取'}</button></form>")
    h.append(f"<div class=head><div><h1>概览</h1><p>每天定时从微信读书 / 公众号后台拉取文章，输出 RSS。</p></div>{run_btn}</div>")

    if msg:
        h.append(alert(msg, kind))
    if not key_ok:
        h.append(alert("没有设置 <b>FEED_KEY</b>，订阅地址不可用。请在 .env 里设置后重启。", "bad"))
    if not notify.configured():
        h.append(alert("没有配置邮件（SMTP_USER / SMTP_PASSWORD / NOTIFY_TO），登录失效时收不到提醒。", "warn"))

    enabled = sum(1 for a in accounts if a["enabled"])
    next_run = "抓取中…" if running else fmt(db.get("next_run"))
    h.append("<div class=stats>"
             f"<div class=stat><div class=k>公众号</div><div class=v>{len(accounts)}</div>"
             f"<div class=s>{enabled} 个启用</div></div>"
             f"<div class=stat><div class=k>文章</div><div class=v>{total}</div><div class=s>{shown} 篇推送，{total - shown} 篇筛掉/移除</div></div>"
             f"<div class=stat><div class=k>下次抓取</div><div class=v>{escape(next_run)}</div>"
             f"<div class=s>{escape(settings.tz.key if hasattr(settings.tz, 'key') else '')}</div></div>"
             f"<div class=stat><div class=k>上次抓取</div><div class=v>{fmt(last.get('at'))}</div>"
             f"<div class=s>{escape(last.get('reason', '—'))}</div></div></div>")

    h.append("<section class=card><div class=card-h><div><h2>数据源</h2>"
             "<p>按顺序尝试，前一个限流或失效时自动换下一个。</p></div></div>")
    h.append(_source_row("weread", "微信读书", "优先使用，不占公众号后台额度", "/login/weread"))
    h.append(_source_row("mp", "公众号后台", "备用，需要你管理的公众号扫码", "/login/mp"))
    h.append(_source_row("content", "文章正文", "从公开网页下载全文和图片", None))
    if last.get("results"):
        h.append("<details class=card-f><summary>上次抓取结果（"
                 f"{fmt(last.get('at'))}，{len(last['results'])} 条）</summary><ul class=log>"
                 + "".join(f"<li>{escape(r)}</li>" for r in last["results"]) + "</ul></details>")
    h.append("</section>")

    if key_ok:
        h.append("<section class=card><div class=card-h><div><h2>订阅地址</h2>"
                 "<p>地址里含口令，别公开分享。每个公众号也有单独的地址，在下方列表里复制。</p></div></div>"
                 f"<div class=card-b><div class=label>全部公众号</div>{copy_field(settings.feed_url('all.xml'))}</div></section>")

    h.append("<section class=card><div class=card-h><div><h2>公众号</h2>"
             f"<p>{len(accounts)} 个</p></div></div><div class=card-b>"
             "<form method=post action='/accounts/add' class=field>"
             "<input type=text name=q required placeholder='贴一篇文章链接（推荐，不耗额度），或输入公众号名称搜索' aria-label='文章链接或公众号名称'>"
             "<button class='btn primary' data-busy='添加中…'>添加</button></form></div>")
    if accounts:
        h.append("<table class=list><thead><tr><th>名称</th><th class=num>文章</th><th>上次成功</th><th>状态</th>"
                 "<th></th></tr></thead><tbody>")
        for a in accounts:
            if not a["enabled"]:
                status, err = pill("已暂停"), ""
            elif a["last_error"]:
                status, err = pill("失败", "bad"), f"<div class=err>{escape(a['last_error'])}</div>"
            elif a["last_ok_at"]:
                src = jobs.SOURCE_NAMES.get(a["last_source"] or "", "")
                status, err = pill(f"正常{'（' + src + '）' if src else ''}", "ok"), ""
            else:
                status, err = pill("等待抓取"), ""
            name = a["name"] or "未命名公众号"
            copy = (f"<button type=button class='btn sm' data-copy='{escape(settings.feed_url(str(a['id']) + '.xml'))}'>复制订阅</button>"
                    if key_ok else "")
            h.append(
                f"<tr><td class=main><div class=acct><span class=avatar>{escape(name[:1])}</span>"
                f"<div><div>{escape(name)}</div>{err}</div></div></td>"
                f"<td class=num data-label=文章><a href='/articles?account={a['id']}'>{a['n']}</a></td>"
                f"<td data-label=上次成功>{fmt(a['last_ok_at'])}</td>"
                f"<td data-label=状态>{status}</td>"
                f"<td class=act><div class=actions>{copy}"
                f"<form class=inline method=post action='/accounts/{a['id']}/toggle'>"
                f"<button class='btn sm'>{'暂停' if a['enabled'] else '恢复'}</button></form>"
                f"<form class=inline method=post action='/accounts/{a['id']}/delete' "
                "onsubmit=\"return confirm('删除这个公众号和它的所有文章？')\"><button class='btn sm danger'>删除</button></form>"
                "</div></td></tr>")
        h.append("</tbody></table>")
    else:
        h.append("<div class=empty>还没有公众号。在上面贴一篇它的文章链接就能添加。</div>")
    h.append("</section>")

    h.append("<section class=card><div class=card-h><div><h2>最近文章</h2><p>最新 20 篇</p></div>"
             "<a class='btn sm' href='/articles'>管理文章</a></div>")
    if recent:
        h.append("<table class=list><thead><tr><th>标题</th><th>公众号</th><th>发布时间</th><th>推送</th><th>正文</th></tr></thead><tbody>")
        for r in recent:
            h.append(f"<tr><td class='main t'><a href='{escape(r['link'])}' target=_blank rel=noopener>{escape(r['title'])}</a></td>"
                     f"<td data-label=公众号>{escape(r['name'] or '—')}</td>"
                     f"<td data-label=发布时间>{fmt(r['published'])}</td>"
                     f"<td data-label=推送>{publish_pill(r)}</td>"
                     f"<td data-label=正文>{CONTENT_STATES.get(r['content_state'], '')}</td></tr>")
        h.append("</tbody></table>")
    else:
        h.append("<div class=empty>还没有文章。登录数据源、添加公众号后点「立即抓取」。</div>")
    h.append("</section>")

    # While a fetch runs, refresh now and then so the page shows the result (not while typing).
    if running:
        h.append("<script>setTimeout(function r(){const i=document.querySelector('input[name=q]');"
                 "if(i&&(i.value||document.activeElement===i))return setTimeout(r,5000);location.reload()},8000)</script>")
    return page("概览", "".join(h), active="/")


def login_page(title: str, steps: list[str], qr: str, status: str) -> bytes:
    body = f"""<div class=narrow><div class=head><div><h1>{escape(title)}</h1></div></div>
<section class=card><div class=card-b style="text-align:center">
<ol class=steps style="text-align:left">{''.join(f'<li>{s}</li>' for s in steps)}</ol>
<div class=qrbox><img id=qr src="{qr}?t={db.now()}" alt="二维码"></div>
<div class=status id=st><span class=spin></span><span id=msg>正在获取二维码…</span></div>
<div class=actions style="justify-content:center"><button class=btn onclick="location.reload()">刷新二维码</button>
<a class=btn href="/">返回</a></div></div></section></div>
<script>
const st=document.getElementById("st"),msg=document.getElementById("msg");
function show(text,kind){{msg.textContent=text;st.querySelector(".spin").style.display=kind?"none":"";
  st.style.color=kind==="ok"?"var(--ok)":kind==="bad"?"var(--bad)":"";}}
async function poll(){{
  try{{ const r=await fetch("{status}"); const d=await r.json();
    if(d.state==="ok"){{ show(d.msg||"登录成功","ok"); setTimeout(()=>location.href="/",800); return; }}
    if(d.state==="expired"||d.state==="error"){{ show(d.msg,"bad"); return; }}
    show(d.msg);
  }}catch(e){{ show("连接出错，重试中…"); }}
  setTimeout(poll,2000);
}}
document.getElementById("qr").onload=()=>{{show("等待扫码");poll();}};
document.getElementById("qr").onerror=function(){{this.style.visibility="hidden";show("二维码获取失败，请刷新重试","bad");}};
</script>"""
    return page(title, body)


def search_page(q: str, results: list[dict]) -> bytes:
    rows = "".join(
        f"<tr><td class=main><div class=acct><span class=avatar>{escape((r['name'] or '?')[:1])}</span>"
        f"<div><div>{escape(r['name'] or '')}</div><div class='muted small'>{escape(r['alias'] or '')}</div></div></div></td>"
        f"<td class=act><div class=actions><form class=inline method=post action='/accounts/add_biz'>"
        f"<input type=hidden name=biz value='{escape(r['biz'])}'><input type=hidden name=name value='{escape(r['name'] or '')}'>"
        f"<input type=hidden name=avatar value='{escape(r['avatar'] or '')}'><button class='btn sm primary'>添加</button></form>"
        "</div></td></tr>" for r in results)
    table = (f"<table class=list><thead><tr><th>公众号</th><th></th></tr></thead><tbody>{rows}</tbody></table>"
             if rows else "<div class=empty>没有搜到。试试贴一篇它的文章链接。</div>")
    body = (f"<div class=head><div><h1>搜索结果</h1><p>“{escape(q)}”，共 {len(results)} 个</p></div>"
            "<a class=btn href='/'>返回</a></div>"
            + alert("名称搜索用的是公众号后台，会占用额度；贴文章链接添加不占额度。", "info")
            + f"<section class=card>{table}</section>")
    return page("搜索结果", body)


def error_page(text: str) -> bytes:
    return page("出错了", "<div class=narrow><div class=head><div><h1>出错了</h1></div></div>"
                + alert(escape(text), "bad") + "<a class=btn href='/'>返回概览</a></div>")


# ---- articles ---------------------------------------------------------------------

CONTENT_STATES = {0: pill("待抓取"), 1: pill("已抓取", "ok"), 2: pill("只有摘要", "warn")}
PER_PAGE = 50

# (key, label, SQL condition)
SHOW = (
    ("", "全部", "1"),
    ("on", "推送中", filters.VISIBLE_SQL),
    ("filtered", "被规则筛掉", "(a.manual IS NULL AND a.filtered > 0)"),
    ("removed", "已移除", "a.manual = 0"),
    ("pinned", "手动推送", "a.manual = 1"),
)


def publish_pill(r) -> str:
    if r["manual"] == 0:
        return pill("已移除", "bad")
    if r["manual"] == 1:
        return pill("手动推送", "ok")
    if r["filtered"]:
        return pill("被筛掉", "warn")
    return pill("推送", "ok")


def _url(path: str, params: dict) -> str:
    params = {k: v for k, v in params.items() if v and not (k == "page" and v == 1)}
    return path + ("?" + urlencode(params) if params else "")


def _account_select(name: str, selected: str | None, first: str) -> str:
    opts = [f"<option value=''>{escape(first)}</option>"]
    for a in db.q("SELECT id, name FROM accounts ORDER BY added_at"):
        sel = " selected" if str(a["id"]) == (selected or "") else ""
        opts.append(f"<option value='{a['id']}'{sel}>{escape(a['name'] or '未命名公众号')}</option>")
    return f"<select name={name} aria-label='公众号'>{''.join(opts)}</select>"


def articles_page(query: dict) -> bytes:
    account = query.get("account") or ""
    show = query.get("show") or ""
    kw = (query.get("q") or "").strip()
    try:
        pg = max(1, int(query.get("page") or 1))
    except ValueError:
        pg = 1
    cond = dict((k, c) for k, _, c in SHOW)
    if show not in cond:
        show = ""

    where, args = ["1"], []
    if account:
        where.append("a.account_id = ?")
        args.append(account)
    if kw:
        where.append("(a.title LIKE ? OR a.digest LIKE ? OR a.content_text LIKE ?)")
        args += [f"%{kw}%"] * 3
    base = " AND ".join(where)
    counts = {k: db.q(f"SELECT COUNT(*) AS n FROM articles a WHERE {base} AND {c}", tuple(args))[0]["n"]
              for k, _, c in SHOW}
    total = counts[show]
    rows = db.q(f"""SELECT a.link, a.title, a.published, a.content_state, a.manual, a.filtered, a.filter_reason,
                    c.name AS account FROM articles a LEFT JOIN accounts c ON c.id = a.account_id
                    WHERE {base} AND {cond[show]} ORDER BY a.published DESC LIMIT ? OFFSET ?""",
                (*args, PER_PAGE, (pg - 1) * PER_PAGE))
    params = {"account": account, "show": show, "q": kw}
    here = _url("/articles", {**params, "page": pg})

    h = ["<div class=head><div><h1>文章</h1><p>所有抓到的文章都在这里。被移除或被规则筛掉的不会出现在订阅里，但会保留记录，"
         "下次抓取不会再冒出来，也可以随时恢复。</p></div><a class=btn href='/rules'>筛选规则</a></div>"]
    h.append("<section class=card><div class=card-b><form method=get action='/articles' class=field>"
             f"<input type=hidden name=show value='{escape(show)}'>{_account_select('account', account, '全部公众号')}"
             f"<input type=search name=q value='{escape(kw)}' placeholder='搜索标题或全文' aria-label='搜索'>"
             "<button class=btn>搜索</button>"
             + (f"<a class='btn link' href='/articles'>清除</a>" if account or kw else "")
             + "</form></div>")
    h.append("<div class=tabs>" + "".join(
        f"<a href='{escape(_url('/articles', {**params, 'show': k}))}'{' class=on' if k == show else ''}>"
        f"{label}<span class=n>{counts[k]}</span></a>" for k, label, _ in SHOW) + "</div>")

    if rows:
        h.append(f"<form method=post action='/articles/remove' id=bulk><input type=hidden name=back value='{escape(here)}'>"
                 "<div class=bulk><label class=sel><input type=checkbox id=all> 全选本页 <span id=cnt></span></label>"
                 "<button class='btn sm danger' formaction='/articles/remove'>移除</button>"
                 "<button class='btn sm' formaction='/articles/publish' title='不管规则，一定推送'>仍然推送</button>"
                 "<button class='btn sm' formaction='/articles/auto' title='撤销手动操作，交给规则决定'>恢复按规则</button></div>")
        h.append("<table class=list><thead><tr><th>标题</th><th>公众号</th><th>发布时间</th><th>推送</th><th>正文</th>"
                 "<th></th></tr></thead><tbody>")
        for r in rows:
            link = escape(r["link"])
            reason = ""
            if r["manual"] is None and r["filtered"]:
                reason = f"<div class=reason>{escape(r['filter_reason'] or '')}</div>"
            elif r["manual"] is not None and r["filtered"]:
                reason = f"<div class='muted small'>规则：{escape(r['filter_reason'] or '')}</div>"
            if r["manual"] == 0:
                acts = f"<button class='btn sm' name=row value='{link}' formaction='/articles/auto'>恢复</button>"
            elif r["manual"] == 1:
                acts = (f"<button class='btn sm' name=row value='{link}' formaction='/articles/auto'>按规则</button>"
                        f"<button class='btn sm danger' name=row value='{link}' formaction='/articles/remove'>移除</button>")
            elif r["filtered"]:
                acts = f"<button class='btn sm' name=row value='{link}' formaction='/articles/publish'>仍然推送</button>"
            else:
                acts = f"<button class='btn sm danger' name=row value='{link}' formaction='/articles/remove'>移除</button>"
            dim = " class=dim" if r["manual"] == 0 or (r["manual"] is None and r["filtered"]) else ""
            h.append(f"<tr{dim}><td class='main t'><label class=check><input type=checkbox name=link value='{link}'>"
                     f"<span><a class=t-a href='{link}' target=_blank rel=noopener>{escape(r['title'])}</a>{reason}</span></label></td>"
                     f"<td data-label=公众号>{escape(r['account'] or '—')}</td>"
                     f"<td data-label=发布时间>{fmt(r['published'])}</td>"
                     f"<td data-label=推送>{publish_pill(r)}</td>"
                     f"<td data-label=正文>{CONTENT_STATES.get(r['content_state'], '')}</td>"
                     f"<td class=act><div class=actions>{acts}</div></td></tr>")
        h.append("</tbody></table></form>")
        pages = (total + PER_PAGE - 1) // PER_PAGE
        if pages > 1:
            prev = (f"<a class='btn sm' href='{escape(_url('/articles', {**params, 'page': pg - 1}))}'>上一页</a>"
                    if pg > 1 else "<span></span>")
            nxt = (f"<a class='btn sm' href='{escape(_url('/articles', {**params, 'page': pg + 1}))}'>下一页</a>"
                   if pg < pages else "<span></span>")
            h.append(f"<div class='card-f pager'>{prev}<span>第 {pg} / {pages} 页，共 {total} 篇</span>{nxt}</div>")
        h.append("""<script>
const f=document.getElementById('bulk'),all=document.getElementById('all'),cnt=document.getElementById('cnt');
const boxes=()=>[...f.querySelectorAll('input[name=link]')];
function upd(){const n=boxes().filter(b=>b.checked).length;cnt.textContent=n?`（已选 ${n} 篇）`:'';
  f.querySelectorAll('.bulk button').forEach(b=>b.disabled=!n);all.checked=n&&n===boxes().length}
all.onchange=()=>{boxes().forEach(b=>b.checked=all.checked);upd()};
f.addEventListener('change',e=>{if(e.target.name==='link')upd()});upd();
</script>""")
    else:
        h.append("<div class=empty>没有符合条件的文章。</div>")
    h.append("</section>")
    return page("文章", "".join(h), active="/articles")


# ---- rules ----------------------------------------------------------------------------

def _mark(text: str, hit: str) -> str:
    """Escape text and highlight the first occurrence of hit."""
    i = text.casefold().find(hit.casefold())
    if i < 0:
        return escape(text)
    return escape(text[:i]) + f"<mark>{escape(text[i:i + len(hit)])}</mark>" + escape(text[i + len(hit):])


def _snippet(row, hit: str) -> str:
    if hit.casefold() in (row["title"] or "").casefold():
        return _mark(row["title"], hit)
    text = " ".join(x for x in (row["digest"] or "", row["content_text"] or "") if x)
    i = text.casefold().find(hit.casefold())
    if i < 0:
        return escape(row["title"])
    start = max(0, i - 30)
    return (escape(row["title"]) + "<div class='muted small'>…" + _mark(text[start:i + len(hit) + 30], hit) + "…</div>")


def rules_page(query: dict, msg: str = "", kind: str = "ok") -> bytes:
    rs = filters.rules()
    counts = filters.hit_counts(rs)
    filtered = db.q("SELECT COUNT(*) AS n FROM articles WHERE manual IS NULL AND filtered > 0")[0]["n"]
    account = query.get("account") or ""
    action = query.get("action") if query.get("action") in filters.ACTIONS else "exclude"
    field = query.get("field") if query.get("field") in filters.FIELDS else "title"
    pattern = query.get("pattern") or ""

    h = ["<div class=head><div><h1>筛选规则</h1><p>决定哪些文章进入订阅。规则改动后立刻对所有已保存的文章重新计算。</p></div>"
         f"<a class=btn href='/articles?show=filtered'>查看被筛掉的 {filtered} 篇</a></div>"]
    if query.get("added"):
        h.append(alert(f"规则已保存。现在共有 <b>{filtered}</b> 篇文章被规则筛掉。", "ok"))
    if msg:
        h.append(alert(msg, kind))

    def opt(options: dict, cur: str) -> str:
        return "".join(f"<option value='{k}'{' selected' if k == cur else ''}>{v}</option>" for k, v in options.items())

    h.append("<section class=card><div class=card-h><div><h2>添加规则</h2>"
             "<p>「排除」：命中任一关键词就不推送。「只保留」：设了之后，这个范围内的文章必须命中才推送。</p></div></div>"
             "<form method=post action='/rules/add' class=card-b><div class=form-grid>"
             f"<label>作用于{_account_select('account', account, '全部公众号')}</label>"
             f"<label>类型<select name=action>{opt(filters.ACTIONS, action)}</select></label>"
             f"<label>匹配<select name=field>{opt({'title': '标题', 'text': '全文（标题 + 摘要 + 正文）'}, field)}</select></label>"
             "</div><div class=field>"
             f"<input type=text name=pattern required value='{escape(pattern)}' placeholder='关键词，多个用逗号分隔，如：广告，招聘，课程推广' aria-label='关键词'>"
             "<button class=btn formmethod=get formaction='/rules' name=test value=1 formnovalidate>试一下</button>"
             "<button class='btn primary'>保存规则</button></div>"
             "<div class=hint>不区分大小写；命中任意一个关键词即算。需要更复杂的写法可以用正则，前后加斜杠，如 <span class=kw>/第.{1,3}期/</span>。"
             "全文规则在正文下载后才会完全生效。</div></form>")
    if query.get("test") and pattern:
        try:
            n, hits = filters.test(account or None, action, field, pattern)
            what = "会被排除" if action == "exclude" else "会被保留（其余的不推送）"
            rows = "".join(
                f"<tr><td class='main t'>{_snippet(r, hit)}</td><td data-label=公众号>{escape(r['account'] or '—')}</td>"
                f"<td data-label=发布时间>{fmt(r['published'])}</td></tr>" for r, hit in hits)
            h.append(f"<div class=card-f>已保存的文章里有 <b>{n}</b> 篇命中，{what}。"
                     + (f"下面是最新的 {len(hits)} 篇：" if hits else "") + "</div>")
            if rows:
                h.append(f"<table class=list><tbody>{rows}</tbody></table>")
        except ValueError as e:
            h.append(f"<div class=card-f>{alert(escape(str(e)), 'bad')}</div>")
    h.append("</section>")

    h.append(f"<section class=card><div class=card-h><div><h2>已有规则</h2><p>{len(rs)} 条</p></div></div>")
    if rs:
        h.append("<table class=list><thead><tr><th>关键词</th><th>作用于</th><th>类型</th><th class=num>命中</th>"
                 "<th>状态</th><th></th></tr></thead><tbody>")
        for r in rs:
            act_pill = pill("排除", "bad") if r["action"] == "exclude" else pill("只保留", "ok")
            scope = escape(r["account"] or "全部公众号")
            h.append(f"<tr><td class=main><span class=kw>{escape(r['pattern'])}</span>"
                     f"<div class='muted small'>匹配{filters.FIELDS[r['field']]}</div></td>"
                     f"<td data-label=作用于>{scope}</td>"
                     f"<td data-label=类型>{act_pill}</td>"
                     f"<td class=num data-label=命中>{counts.get(r['id'], 0)} 篇</td>"
                     f"<td data-label=状态>{pill('启用', 'ok') if r['enabled'] else pill('已停用')}</td>"
                     f"<td class=act><div class=actions>"
                     f"<form class=inline method=post action='/rules/{r['id']}/toggle'>"
                     f"<button class='btn sm'>{'停用' if r['enabled'] else '启用'}</button></form>"
                     f"<form class=inline method=post action='/rules/{r['id']}/delete' "
                     "onsubmit=\"return confirm('删除这条规则？被它筛掉的文章会恢复推送。')\">"
                     "<button class='btn sm danger'>删除</button></form></div></td></tr>")
        h.append("</tbody></table>")
    else:
        h.append("<div class=empty>还没有规则，所有文章都会推送。</div>")
    h.append("<div class=card-f>手动在「文章」页移除或「仍然推送」的文章不受规则影响。"
             "「命中」统计的是已保存文章里匹配这条规则的数量。</div></section>")
    return page("筛选规则", "".join(h), active="/rules")
