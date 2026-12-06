"""Full-text extraction for summary-only feeds (the job SimpRead's Readability does in the browser)."""

from __future__ import annotations

import httpx
import trafilatura

FULLTEXT_MIN_CHARS = 600


def fetch_fulltext(url: str, client: httpx.Client) -> str | None:
    try:
        resp = client.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=45, follow_redirects=True)
        resp.raise_for_status()
    except httpx.HTTPError:
        return None
    html = trafilatura.extract(
        resp.text,
        url=str(resp.url),
        output_format="html",
        include_images=True,
        include_links=True,
        include_tables=False,
        favor_recall=True,
    )
    return html or None
