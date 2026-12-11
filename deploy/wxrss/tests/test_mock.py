"""End-to-end test against mocked WeChat / WeRead servers: python tests/test_mock.py"""
import os, sys, tempfile, threading, base64, time
os.environ.update(DATA_DIR=tempfile.mkdtemp(), FEED_KEY="k123", PUBLIC_BASE_URL="https://rss.example.com", PORT="18001")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import httpx

STATE = {"mp_list": "ok", "wr_articles": "ok", "page": "ok"}
BIZ = base64.b64encode(b"3076555400").decode()
ARTICLE = f"""<html><head><meta property="og:title" content="测试文章"><meta property="og:article:author" content="作者A"></head>
<body><strong id="js_name">测试公众号</strong><div id="js_content"><p style="x">正文段落</p><img data-src="https://mmbiz.qpic.cn/a.jpg" src="data:image/gif;base64,xx"><script>bad()</script></div>
<script>var biz = "{BIZ}"; var ct = "1765400000";</script></body></html>"""

def handler(req: httpx.Request):
    u = req.url; p = u.path
    if u.host == "mp.weixin.qq.com" and p.startswith("/s"):
        if STATE["page"] == "blocked":
            return httpx.Response(200, text="<html>当前环境异常，完成验证后即可继续访问</html>")
        return httpx.Response(200, text=ARTICLE)
    if p == "/cgi-bin/bizlogin" and u.params.get("action") == "startlogin":
        return httpx.Response(200, json={"base_resp": {"ret": 0}}, headers={"set-cookie": "uuid=abc; Path=/"})
    if p == "/cgi-bin/scanloginqrcode" and u.params.get("action") == "getqrcode":
        return httpx.Response(200, content=b"\x89PNG..", headers={"content-type": "image/png"})
    if p == "/cgi-bin/scanloginqrcode" and u.params.get("action") == "ask":
        return httpx.Response(200, json={"status": 1, "base_resp": {"ret": 0}})
    if p == "/cgi-bin/bizlogin" and u.params.get("action") == "login":
        return httpx.Response(200, json={"base_resp": {"ret": 0}, "redirect_url": "/cgi-bin/home?t=home/index&lang=zh_CN&token=987654"},
                              headers={"set-cookie": "slave_sid=s1; Path=/"})
    if p == "/cgi-bin/appmsg":
        assert u.params["token"] == "987654" and u.params["fakeid"] == BIZ, u
        if STATE["mp_list"] == "freq":
            return httpx.Response(200, json={"base_resp": {"ret": 200013, "err_msg": "freq control"}})
        if STATE["mp_list"] == "invalid":
            return httpx.Response(200, json={"base_resp": {"ret": 200003, "err_msg": "invalid session"}})
        return httpx.Response(200, json={"base_resp": {"ret": 0}, "app_msg_list": [
            {"aid": "1", "title": "后台文章一", "link": "http://mp.weixin.qq.com/s?__biz=X&mid=1&idx=1&sn=a", "create_time": 1765300000, "digest": "摘要1", "cover": "https://c/1.jpg"},
            {"aid": "2", "title": "微读文章一", "link": "http://mp.weixin.qq.com/s?__biz=X&mid=2&idx=1&sn=b", "create_time": 1765200000}]})
    if p == "/cgi-bin/searchbiz":
        return httpx.Response(200, json={"base_resp": {"ret": 0}, "list": [{"fakeid": BIZ, "nickname": "测试公众号", "alias": "test", "round_head_img": "https://h"}]})
    if u.host == "weread.qq.com":
        ck = req.headers.get("cookie", "")
        if p == "/api/auth/getLoginUid":
            return httpx.Response(200, json={"uid": "u-1"})
        if p == "/api/auth/getLoginInfo":
            # like the real server: short wr_skey cookie, long refreshToken in JSON
            return httpx.Response(200, json={"succeed": True, "webLoginVid": 555, "accessToken": "short1", "refreshToken": "web@LONG/rt"},
                                  headers={"set-cookie": "wr_skey=short1; Domain=.weread.qq.com; Path=/"})
        if p == "/web/shelf/sync":
            ok = "wr_rt=web%40LONG%2Frt" in ck and "wr_vid=555" in ck and STATE.get("wr_session") != "dead"
            return httpx.Response(200, json={"synckey": 1, "books": []} if ok else {"errCode": -2012, "errMsg": "登录超时"})
        if p == "/web/login/renewal":
            if "wr_rt=" not in ck:
                return httpx.Response(200, json={"errCode": -2013, "errMsg": "鉴权失败"})
            return httpx.Response(200, json={"succ": 1}, headers={"set-cookie": "wr_skey=fresh2; Domain=.weread.qq.com; Path=/"})
        if p == "/web/mp/articles":
            assert u.params["bookId"] == "MP_WXS_3076555400"
            STATE["list_calls"] = STATE.get("list_calls", 0) + 1
            return httpx.Response(200, json={"errCode": -2041, "errMsg": "-2041"})
        if p == "/api/mp/cover":
            assert "wr_rt=" in ck
            if STATE["wr_articles"] == "expired":
                STATE["wr_session"] = "dead"
                return httpx.Response(200, json={"errCode": -2012, "errMsg": "登录超时"})
            if STATE["wr_articles"] == "quota":
                return httpx.Response(200, json={"errCode": -2041, "errMsg": "-2041"})
            return httpx.Response(200, json={"reviewId": "MP_WXS_3076555400_tok~en1", "title": "微读文章一", "pic": "https://c/2.jpg", "digest": "微读摘要"})
    raise AssertionError(f"unexpected {req.method} {u}")

_Orig = httpx.Client
class MockClient(_Orig):
    def __init__(self, *a, **kw):
        kw["transport"] = httpx.MockTransport(handler); super().__init__(*a, **kw)
httpx.Client = MockClient

from wxrss import db, jobs, mp, weread, feed, app
from wxrss.config import settings
settings.account_delay = (0, 0); settings.article_delay = (0, 0)

# 1. WeRead login
svg = weread.Login.start(); assert svg.startswith(b"<?xml") or b"<svg" in svg[:300], svg[:80]
print("weread poll:", weread.Login.poll()); assert weread.logged_in()
ck = weread.session()["cookies"]; print("weread cookies:", sorted(ck)); assert ck["wr_rt"] == "web%40LONG%2Frt"
# 2. MP login
assert mp.Login.start().startswith(b"\x89PNG")
print("mp poll:", mp.Login.poll()); assert mp.logged_in() and mp.session()["token"] == "987654"
# 3. add by link (imports article with content) and by search
acct = jobs.add_by_link("https://mp.weixin.qq.com/s/abcDEF")
print("added:", acct["id"], acct["name"]); assert acct["id"] == "3076555400" and acct["biz"] == BIZ
print("search:", mp.search("测试"))
# 4. run: weread first
res = jobs.run("test"); print(res)
assert weread.session()["cookies"]["wr_skey"] == "fresh2", weread.session()  # renewed at run start
res2 = jobs.run("again"); assert STATE["list_calls"] == 1, STATE  # deprecated list API not retried
rows = db.q("SELECT link,title,source,content_state,substr(content_html,1,80) c FROM articles ORDER BY published DESC")
for r in rows: print(" ", dict(r))
assert any(r["link"] == "https://mp.weixin.qq.com/s/tok_en1" for r in rows)
assert db.q("SELECT published FROM articles WHERE link LIKE '%tok_en1'")[0][0] == 1765400000  # time from page
assert all(r["content_state"] == 1 for r in rows)
assert "data:image" not in rows[0]["c"] and "<script" not in (db.q("select content_html from articles")[0][0])
# 5. weread expired -> falls back to mp; dedupe by title
STATE["wr_articles"] = "expired"
res = jobs.run("test2"); print(res); assert "公众号后台" in res[0] and "新增 1" in res[0], res
assert not weread.logged_in()
# 6. mp freq control -> cooldown, account error
STATE["mp_list"] = "freq"
res = jobs.run("test3"); print(res); assert jobs.cooling("mp")
res = jobs.run("test4"); print(res); assert "冷却中" in res[0]
# 7. content blocked -> cooldown content
db.x("UPDATE articles SET content_state=0, content_html=NULL WHERE source='mp'"); STATE["page"]="blocked"
jobs.fetch_bodies(); assert jobs.cooling("content")
# 8. feed: only ready items, valid XML
import xml.dom.minidom
x = feed.render("t", "u", feed.items()); xml.dom.minidom.parseString(x.encode())
print("feed items:", x.count("<item>"))
# 9. HTTP server: admin local only, feed key checked
srv = app.ThreadingHTTPServer(("127.0.0.1", 18001), app.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
c = _Orig(base_url="http://127.0.0.1:18001")
print("admin local:", c.get("/").status_code, "| admin via CF:", c.get("/", headers={"Cf-Ray": "1", "Host": "rss.example.com"}).status_code,
      "| feed ok:", c.get("/feed/k123/all.xml", headers={"Cf-Ray": "1"}).status_code,
      "| feed bad key:", c.get("/feed/nope/all.xml").status_code,
      "| per-account:", c.get("/feed/k123/3076555400.xml").status_code,
      "| post via CF:", c.post("/run", headers={"Cf-Ray": "1"}).status_code)
assert "测试公众号" in c.get("/").text
r = c.post("/accounts/add", data={"q": "测试"}); assert "添加" in r.text and r.status_code == 200
print("ALL OK")
# 10. WeRead -2041 while the session still verifies -> treated as rate limit, not expiry
STATE.update(wr_session="ok", wr_articles="quota"); db.put("cooldown:mp", {"until": 0, "level": 0})
weread.Login.start(); assert weread.Login.poll()["state"] == "ok"
res = jobs.run("quota"); print(res); assert jobs.cooling("weread") and weread.logged_in(), res
print("ALL OK (weread)")
# 11. Remote admin behind Cloudflare Access: only with a valid JWT on ADMIN_HOST
import jwt as pyjwt
from types import SimpleNamespace
from cryptography.hazmat.primitives.asymmetric import rsa
from wxrss import access
priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
settings.admin_host, settings.cf_access_team, settings.cf_access_aud = "admin.example.com", "team.cloudflareaccess.com", "aud123"
settings.admin_emails = ["me@example.com"]
access._jwks = SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=priv.public_key()))
def tok(**kw):
    claims = {"aud": ["aud123"], "iss": "https://team.cloudflareaccess.com", "email": "me@example.com", "exp": int(time.time()) + 600, **kw}
    return pyjwt.encode(claims, priv, algorithm="RS256")
H = {"Host": "admin.example.com", "Cf-Ray": "1"}
print("access ok:", c.get("/", headers={**H, "Cf-Access-Jwt-Assertion": tok()}).status_code,
      "| cookie ok:", c.get("/", headers={**H, "Cookie": "a=b; CF_Authorization=" + tok()}).status_code,
      "| no jwt:", c.get("/", headers=H).status_code,
      "| wrong aud:", c.get("/", headers={**H, "Cf-Access-Jwt-Assertion": tok(aud=["other"])}).status_code,
      "| wrong email:", c.get("/", headers={**H, "Cf-Access-Jwt-Assertion": tok(email="x@y.z")}).status_code,
      "| feed host:", c.get("/", headers={"Host": "rss.example.com", "Cf-Ray": "1", "Cf-Access-Jwt-Assertion": tok()}).status_code,
      "| POST same-site:", c.post("/accounts/1/toggle", headers={**H, "Cf-Access-Jwt-Assertion": tok(), "Origin": "https://admin.example.com"}).status_code,
      "| POST cross-site:", c.post("/accounts/1/toggle", headers={**H, "Cf-Access-Jwt-Assertion": tok(), "Origin": "https://evil.com"}).status_code)
assert c.get("/", headers={**H, "Cf-Access-Jwt-Assertion": tok()}).status_code == 200
assert c.get("/", headers={**H, "Cf-Access-Jwt-Assertion": tok(aud=["other"])}).status_code == 404
assert c.post("/accounts/1/toggle", headers={**H, "Cf-Access-Jwt-Assertion": tok(), "Origin": "https://evil.com"}).status_code == 404
settings.cf_access_team = settings.cf_access_aud = ""  # discovery mode: denied, values logged
assert c.get("/", headers={**H, "Cf-Access-Jwt-Assertion": tok()}).status_code == 404
print("ALL OK (access)")
# 12. Filters: rules, manual remove / publish, feed and body fetching follow them
from wxrss import filters
settings.cf_access_team = settings.cf_access_aud = ""; settings.admin_host = ""
now = db.now()
for i, (t, d) in enumerate([("招聘启事：诚聘编辑", "欢迎加入"), ("深度：AI 芯片的未来", "芯片行业分析"),
                            ("课程推广 限时优惠", ""), ("周末随笔", "关于读书")]):
    db.x("""INSERT INTO articles(link, account_id, title, digest, published, source, content_html, content_state, created_at)
            VALUES(?, '3076555400', ?, ?, ?, 'mp', ?, 1, ?)""",
         (f"https://mp.weixin.qq.com/s/f{i}", t, d, now - i * 60, f"<p>正文 {t} <b>Machine Learning</b></p>", now))
filters.apply()
def visible():
    return {r["title"] for r in feed.items(limit=999)}
assert {"招聘启事：诚聘编辑", "周末随笔"} <= visible()
filters.add_rule(None, "exclude", "title", "招聘， 课程推广,招聘"); filters.apply()
assert filters.rules()[0]["pattern"] == "招聘，课程推广"
v = visible(); assert "招聘启事：诚聘编辑" not in v and "课程推广 限时优惠" not in v and "周末随笔" in v, v
assert db.q("SELECT filter_reason FROM articles WHERE link LIKE '%/f0'")[0][0] == "标题含「招聘」"
# include rule on full text, case-insensitive, scoped to this account
r = filters.add_rule("3076555400", "include", "text", "machine learning, 芯片"); filters.apply()
v = visible(); assert "深度：AI 芯片的未来" in v and "周末随笔" in v, v  # every body mentions Machine Learning
db.x("UPDATE rules SET pattern = '芯片' WHERE id = ?", (r["id"],)); filters.apply()
v = visible(); assert v == {"深度：AI 芯片的未来"}, v
print("hit counts:", filters.hit_counts(filters.rules()))
print("test:", filters.test(None, "exclude", "text", "/AI\\s*芯片/")[0])
try: filters.normalize("/[/"); raise SystemExit("bad regex accepted")
except ValueError as e: print("bad regex:", e)
# manual choices beat rules; HTTP routes
c2 = _Orig(base_url="http://127.0.0.1:18001")
r = c2.post("/articles/publish", data={"row": "https://mp.weixin.qq.com/s/f3", "back": "/articles?show=filtered"})
assert r.status_code == 303 and r.headers["location"] == "/articles?show=filtered", r
assert "周末随笔" in visible()
r = c2.post("/articles/remove", data={"link": ["https://mp.weixin.qq.com/s/f1", "https://mp.weixin.qq.com/s/f3"], "back": "//evil"})
assert r.headers["location"] == "/articles"
assert visible() == set(), visible()
c2.post("/articles/auto", data={"row": "https://mp.weixin.qq.com/s/f1"}); assert visible() == {"深度：AI 芯片的未来"}
# store() of a new matching article is filtered immediately; removed/excluded ones don't get bodies fetched
from wxrss.base import Entry
jobs.store("3076555400", [Entry(link="https://mp.weixin.qq.com/s/new2", title="又一则招聘", digest=None, cover=None, author=None, published=now)], "mp")
assert db.q("SELECT filtered FROM articles WHERE link LIKE '%new2'")[0][0] == 1
STATE["page"] = "ok"; db.put("cooldown:content", {"until": 0, "level": 0})
jobs.fetch_bodies()
assert db.q("SELECT content_state FROM articles WHERE link LIKE '%new2'")[0][0] == 0  # skipped
# pages render
for path in ("/", "/articles", "/articles?show=filtered&q=芯片", "/articles?account=3076555400&page=2", "/rules",
             "/rules?test=1&action=exclude&field=text&pattern=芯片", "/rules?test=1&pattern=/[/"):
    r = c2.get(path); assert r.status_code == 200, (path, r.status_code)
assert "<mark>芯片</mark>" in c2.get("/rules?test=1&action=exclude&field=text&pattern=芯片").text
assert "正则表达式有误" in c2.post("/rules/add", data={"action": "exclude", "field": "title", "pattern": "/[/"}).text
assert c2.post("/rules/add", data={"action": "exclude", "field": "title", "pattern": "随笔"}).status_code == 303
rid = filters.rules()[-1]["id"]
c2.post(f"/rules/{rid}/toggle"); c2.post(f"/rules/{rid}/delete"); assert all(x["id"] != rid for x in filters.rules())
x = feed.render("t", "u", feed.items()); xml.dom.minidom.parseString(x.encode())
print("ALL OK (filters)")
