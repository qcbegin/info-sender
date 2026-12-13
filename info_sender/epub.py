from __future__ import annotations

from collections import OrderedDict
from datetime import datetime
from html import escape
from pathlib import Path

from ebooklib import epub

from .clean import EpubImage
from .models import Item, SourceReport

CSS = """
body { font-family: serif; line-height: 1.6; margin: 0 0.4em; }
h1 { font-size: 1.6em; margin: 1.2em 0 0.4em; }
h2 { font-size: 1.3em; margin: 0.4em 0 0.2em; line-height: 1.3; }
h3 { font-size: 1.1em; margin: 1em 0 0.3em; }
p, div { margin: 0 0 0.7em; }
img { max-width: 100%; height: auto; display: block; margin: 0.6em auto; }
blockquote { margin: 0.6em 1em; padding-left: 0.6em; border-left: 2px solid #888; }
pre, code { font-family: monospace; font-size: 0.9em; white-space: pre-wrap; }
.meta { font-size: 0.85em; color: #555; margin-bottom: 1em; }
p.rt { font-size: 0.9em; color: #555; margin: 0 0 0.3em; }
hr.post-sep { border: none; border-top: 1px solid #999; margin: 1.4em 0; }
.cover { text-align: center; margin-top: 30%; }
.cover h1 { font-size: 2em; }
ul.toc li { margin-bottom: 0.4em; }
"""


def _meta_line(item: Item, tz) -> str:
    if item.posts:
        return f"{escape(item.source)} · {len(item.posts)} 条"
    parts = [escape(item.source)]
    if item.author and item.author != item.source:
        parts.append(escape(item.author))
    parts.append(item.published.astimezone(tz).strftime("%Y-%m-%d %H:%M"))
    line = " · ".join(parts)
    if item.link:
        line += f' · <a href="{escape(item.link, quote=True)}">原文</a>'
    return line


def build_epub(
    items: list[Item],
    images: list[EpubImage],
    reports: list[SourceReport],
    dropped: list[Item],
    title: str,
    run_time: datetime,
    tz,
    out_path: Path,
) -> Path:
    date_str = run_time.astimezone(tz).strftime("%Y-%m-%d")
    book_title = f"{title} {date_str}"

    book = epub.EpubBook()
    book.set_identifier(f"info-sender-{date_str}-{int(run_time.timestamp())}")
    book.set_title(book_title)
    book.set_language("zh")
    book.add_author("info-sender")

    style = epub.EpubItem(uid="style", file_name="style/main.css", media_type="text/css", content=CSS)
    book.add_item(style)

    # Group items by section, keeping newest-first order inside groups.
    groups: "OrderedDict[str, list[Item]]" = OrderedDict()
    for item in items:
        groups.setdefault(item.group, []).append(item)

    # Cover / overview page with a clickable list
    cover_lines = [
        '<div class="cover">',
        f"<h1>{escape(title)}</h1>",
        f"<p>{date_str}</p>",
        f"<p>{len(items)} 篇 · {len(groups)} 个分组</p>",
        "</div>",
    ]
    cover = epub.EpubHtml(title="封面", file_name="cover.xhtml", lang="zh")
    cover.content = "".join(cover_lines)
    cover.add_item(style)
    book.add_item(cover)

    chapters: list[epub.EpubHtml] = []
    toc: list = [epub.Link("cover.xhtml", "封面", "cover")]
    overview_rows = []
    n = 0
    for group, group_items in groups.items():
        links = []
        overview_rows.append(f"<h3>{escape(group)}</h3><ul class=\"toc\">")
        for item in group_items:
            n += 1
            fname = f"a{n:03d}.xhtml"
            ch = epub.EpubHtml(title=item.title, file_name=fname, lang="zh")
            ch.content = (
                f"<h2>{escape(item.title)}</h2>"
                f'<div class="meta">{_meta_line(item, tz)}</div>'
                f"{item.clean_html or '<p>(正文为空)</p>'}"
            )
            ch.add_item(style)
            book.add_item(ch)
            chapters.append(ch)
            links.append(epub.Link(fname, item.title, f"a{n:03d}"))
            overview_rows.append(f'<li><a href="{fname}">{escape(item.title)}</a> <span class="meta">{escape(item.source)}</span></li>')
        overview_rows.append("</ul>")
        toc.append((epub.Section(group), links))

    overview = epub.EpubHtml(title="目录", file_name="overview.xhtml", lang="zh")
    overview.content = "<h1>目录</h1>" + "".join(overview_rows)
    overview.add_item(style)
    book.add_item(overview)
    toc.insert(1, epub.Link("overview.xhtml", "目录", "overview"))

    # Run report
    rows = []
    for r in reports:
        status = f"失败：{escape(r.error)}" if r.error else f"{r.included} 篇入选 / {r.fetched} 篇新内容"
        if r.notes:
            status += "（" + "；".join(escape(n) for n in r.notes) + "）"
        rows.append(f"<li><strong>{escape(r.name)}</strong>：{status}</li>")
    dropped_html = ""
    if dropped:
        dropped_html = "<h3>因超出单期上限未收录</h3><ul>" + "".join(
            f"<li>{escape(d.title)} <span class=\"meta\">{escape(d.source)}</span></li>" for d in dropped
        ) + "</ul>"
    report = epub.EpubHtml(title="本期来源状态", file_name="report.xhtml", lang="zh")
    report.content = "<h1>本期来源状态</h1><ul>" + "".join(rows) + "</ul>" + dropped_html
    report.add_item(style)
    book.add_item(report)
    toc.append(epub.Link("report.xhtml", "本期来源状态", "report"))

    for img in images:
        book.add_item(epub.EpubItem(uid=img.filename.replace("/", "_").replace(".", "_"), file_name=img.filename, media_type=img.media_type, content=img.data))

    book.toc = toc
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = [cover, overview, *chapters, report]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    epub.write_epub(str(out_path), book)
    return out_path
