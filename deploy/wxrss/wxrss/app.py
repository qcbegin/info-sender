"""HTTP server: public feeds under /feed/<FEED_KEY>/, a small local-only admin page for the rest."""
from __future__ import annotations

import hmac
import json
import logging
import re
import threading
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import access, db, feed, filters, jobs, mp, notify, ui, weread
from .base import SourceError
from .config import settings

log = logging.getLogger("wxrss")

class Handler(BaseHTTPRequestHandler):
    server_version = "wxrss"

    def log_message(self, fmt_: str, *args) -> None:  # quieter access log
        log.debug("%s - %s", self.address_string(), fmt_ % args)

    # -- helpers --
    def _local(self) -> bool:
        """May this request use the admin page? Local browser, or Cloudflare Access on ADMIN_HOST."""
        ui.ctx.email = None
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
        email = access.user(token)
        if not email:
            return False
        ui.ctx.email = email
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
        """Form fields; a field sent several times (checkboxes) keeps all values under "<name>[]"."""
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode() if n else ""
        out: dict = {}
        for k, v in parse_qs(raw).items():
            out[k] = v[0]
            out[k + "[]"] = v
        return out

    def _back(self, form: dict, default: str) -> str:
        """Where to go after a POST: the page the form came from, if it is one of ours."""
        to = form.get("back") or ""
        return to if re.fullmatch(r"/(articles|rules)(\?[^\s]*)?", to) else default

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
        query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        try:
            if path == "/":
                return self._send(200, ui.dashboard())
            if path == "/articles":
                return self._send(200, ui.articles_page(query))
            if path == "/rules":
                return self._send(200, ui.rules_page(query))
            if path == "/login/mp":
                return self._send(200, ui.login_page("公众号后台扫码登录", [
                    "用<b>你管理的公众号</b>绑定的管理员微信扫码", "在手机上选择公众号并确认登录"],
                    "/login/mp/qr", "/login/mp/status"))
            if path == "/login/mp/qr":
                return self._send(200, mp.Login.start(), "image/png")
            if path == "/login/mp/status":
                res = mp.Login.poll()
                if res["state"] == "ok":
                    notify.clear("expired:mp")
                return self._json(res)
            if path == "/login/weread":
                return self._send(200, ui.login_page("微信读书扫码登录", [
                    "用微信扫描下方二维码", "在手机上确认登录微信读书网页版"],
                    "/login/weread/qr", "/login/weread/status"))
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
            return self._send(502, ui.error_page(str(e)))
        except Exception as e:  # noqa: BLE001
            log.exception("request failed: %s", path)
            if path.endswith("/status"):
                return self._json({"state": "error", "msg": f"出错：{e}"})
            return self._send(500, ui.error_page(str(e)))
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
                    return self._send(200, ui.dashboard(f"已添加 <b>{escape(acct['name'])}</b>，并导入了这篇文章。"))
                return self._send(200, ui.search_page(q, mp.search(q)))
            if path == "/accounts/add_biz":
                acct = jobs.upsert_account(form["biz"], form.get("name") or "未命名公众号", form.get("avatar") or None)
                return self._send(200, ui.dashboard(f"已添加 <b>{escape(acct['name'])}</b>，下次抓取时会拉取文章。"))
            m = re.fullmatch(r"/accounts/(\d+)/(toggle|delete)", path)
            if m:
                if m.group(2) == "toggle":
                    db.x("UPDATE accounts SET enabled = 1 - enabled WHERE id = ?", (m.group(1),))
                else:
                    db.x("DELETE FROM articles WHERE account_id = ?", (m.group(1),))
                    db.x("DELETE FROM rules WHERE account_id = ?", (m.group(1),))
                    db.x("DELETE FROM accounts WHERE id = ?", (m.group(1),))
                return self._redirect()
            m = re.fullmatch(r"/articles/(remove|publish|auto)", path)
            if m:
                links = [form["row"]] if form.get("row") else form.get("link[]", [])
                manual = {"remove": 0, "publish": 1, "auto": None}[m.group(1)]
                for link in links:
                    db.x("UPDATE articles SET manual = ? WHERE link = ?", (manual, link))
                return self._redirect(self._back(form, "/articles"))
            if path == "/rules/add":
                filters.add_rule(form.get("account") or None, form.get("action", ""), form.get("field", ""),
                                 form.get("pattern", ""))
                filters.apply()
                return self._redirect("/rules?added=1")
            m = re.fullmatch(r"/rules/(\d+)/(toggle|delete)", path)
            if m:
                if m.group(2) == "toggle":
                    db.x("UPDATE rules SET enabled = 1 - enabled WHERE id = ?", (m.group(1),))
                else:
                    db.x("DELETE FROM rules WHERE id = ?", (m.group(1),))
                filters.apply()
                return self._redirect("/rules")
        except ValueError as e:
            if path.startswith("/rules"):
                return self._send(200, ui.rules_page(form, escape(str(e)), "bad"))
            return self._send(200, ui.dashboard(escape(str(e)), "bad"))
        except SourceError as e:
            return self._send(200, ui.dashboard(escape(str(e)), "bad"))
        except Exception as e:  # noqa: BLE001
            log.exception("request failed: %s", path)
            return self._send(200, ui.dashboard(f"出错：{escape(str(e))}", "bad"))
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
