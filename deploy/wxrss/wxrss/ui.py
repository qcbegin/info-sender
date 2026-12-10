"""HTML for the admin page: a dashboard-style layout that works on phones and desktops."""
from __future__ import annotations

import threading
from datetime import datetime
from html import escape

from . import db, jobs, mp, notify, weread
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
@media (max-width:860px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:720px){
  .wrap{padding:0 14px}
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


def page(title: str, body: str, extra_head: str = "") -> bytes:
    email = getattr(ctx, "email", None)
    who = (f'<span title="{escape(email)}">{escape(email)}</span>'
           f'<a class="btn sm" href="/cdn-cgi/access/logout">退出</a>') if email else '<span>本机</span>'
    return (
        "<!doctype html><html lang=zh-CN><head><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        "<meta name=color-scheme content='light dark'><meta name=theme-color content='#f6821f'>"
        f"<title>{escape(title)} · 公众号 RSS</title><style>{STYLE}</style>{extra_head}</head><body>"
        f"<header class=top><div class=wrap><a class=brand href='/'><span class=logo>{RSS_ICON}</span>公众号 RSS</a>"
        f"<div class=who>{who}</div></div></header>"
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
    recent = db.q("""SELECT a.title, a.link, a.published, a.content_state, a.source, c.name FROM articles a
                     LEFT JOIN accounts c ON c.id = a.account_id ORDER BY a.published DESC LIMIT 20""")
    total = db.q("SELECT COUNT(*) AS n FROM articles")[0]["n"]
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
             f"<div class=stat><div class=k>文章</div><div class=v>{total}</div><div class=s>已保存</div></div>"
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
                f"<td class=num data-label=文章>{a['n']}</td>"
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

    h.append("<section class=card><div class=card-h><div><h2>最近文章</h2><p>最新 20 篇</p></div></div>")
    if recent:
        states = {0: pill("待抓取"), 1: pill("已抓取", "ok"), 2: pill("只有摘要", "warn")}
        h.append("<table class=list><thead><tr><th>标题</th><th>公众号</th><th>发布时间</th><th>正文</th></tr></thead><tbody>")
        for r in recent:
            h.append(f"<tr><td class='main t'><a href='{escape(r['link'])}' target=_blank rel=noopener>{escape(r['title'])}</a></td>"
                     f"<td data-label=公众号>{escape(r['name'] or '—')}</td>"
                     f"<td data-label=发布时间>{fmt(r['published'])}</td>"
                     f"<td data-label=正文>{states.get(r['content_state'], '')}</td></tr>")
        h.append("</tbody></table>")
    else:
        h.append("<div class=empty>还没有文章。登录数据源、添加公众号后点「立即抓取」。</div>")
    h.append("</section>")

    # While a fetch runs, refresh now and then so the page shows the result (not while typing).
    if running:
        h.append("<script>setTimeout(function r(){const i=document.querySelector('input[name=q]');"
                 "if(i&&(i.value||document.activeElement===i))return setTimeout(r,5000);location.reload()},8000)</script>")
    return page("概览", "".join(h))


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
