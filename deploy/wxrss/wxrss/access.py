"""Optional: admin page over the internet, behind Cloudflare Access.

Cloudflare Access puts a signed JWT on every request it lets through
(header Cf-Access-Jwt-Assertion, cookie CF_Authorization). We verify the
signature against the team's public keys, the audience tag and the issuer, so
a request that did not pass Access cannot reach the admin page even if it
reaches the tunnel some other way.
"""
from __future__ import annotations

import logging
import threading

import jwt

from .config import settings

log = logging.getLogger("wxrss")

_lock = threading.Lock()
_jwks: jwt.PyJWKClient | None = None


def enabled() -> bool:
    return bool(settings.admin_host)


def _discover(token: str) -> None:
    """ADMIN_HOST set but AUD / team domain not yet: print them from the (unverified) token, allow nothing."""
    try:
        seen = jwt.decode(token, options={"verify_signature": False})
    except Exception as e:  # noqa: BLE001
        log.warning("收到的 Cloudflare Access 令牌无法解析: %s", e)
        return
    aud = seen.get("aud")
    aud = aud[0] if isinstance(aud, list) and aud else aud
    team = str(seen.get("iss") or "").removeprefix("https://")
    log.warning("还没配置 Cloudflare Access，管理页暂不开放。把下面两行加进 .env 后重启即可：\n"
                "CF_ACCESS_TEAM_DOMAIN=%s\nCF_ACCESS_AUD=%s", team, aud)


def user(token: str | None) -> str | None:
    """Email of the Access user if `token` is a valid Access JWT for this app, else None."""
    global _jwks
    if not enabled() or not token:
        return None
    if not (settings.cf_access_team and settings.cf_access_aud):
        _discover(token)
        return None
    issuer = f"https://{settings.cf_access_team}"
    try:
        with _lock:
            if _jwks is None:
                _jwks = jwt.PyJWKClient(f"{issuer}/cdn-cgi/access/certs", cache_keys=True, lifespan=3600)
            key = _jwks.get_signing_key_from_jwt(token)
        claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=settings.cf_access_aud, issuer=issuer)
    except Exception as e:  # noqa: BLE001 - any failure means "not allowed"
        # Show what the token says (unverified) so a wrong AUD / team domain in .env is easy to fix.
        try:
            seen = jwt.decode(token, options={"verify_signature": False})
            hint = f"；令牌里的 aud={seen.get('aud')} iss={seen.get('iss')}"
        except Exception:  # noqa: BLE001
            hint = ""
        log.warning("Cloudflare Access 验证失败: %s%s", e, hint)
        return None
    email = (claims.get("email") or "").lower()
    if settings.admin_emails and email not in settings.admin_emails:
        log.warning("Cloudflare Access 用户不在 ADMIN_EMAILS 里: %s", email)
        return None
    return email or claims.get("sub")
