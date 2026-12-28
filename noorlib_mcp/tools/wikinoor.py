import json
from typing import Annotated
from urllib.parse import quote

from pydantic import Field

from ..core import _budget, _cap, _clip, _err, _required_text, _tool
from ..siteclient import SiteError
from ..textutil import (
    strip_em,
    wikitext_to_text,
)


@_tool()
async def wikinoor_search(query: str, limit: Annotated[int, Field(ge=1, le=20)] = 10) -> str:
    """جستجو در دانشنامه ویکی‌نور (کتاب‌شناسی و زندگی‌نامه آثار حوزوی).

    33k+ articles about books, authors, publishers — the bibliographic
    backbone of the Noor libraries.

    Args:
        query: عبارت جستجو (مثل «فصوص الحکم» یا «طباطبایی»)
        limit: تعداد نتیجه (پیش‌فرض 10)
    """
    from .. import server

    if err := _required_text(query, "query"):
        return err
    limit = _cap(limit, 10, 20)
    try:
        data = await server._wcl().search(query, limit=limit)
    except SiteError as exc:
        return _err(exc)
    hits = (data.get("query") or {}).get("search") or []
    return json.dumps(
        {
            "query": query,
            "total": ((data.get("query") or {}).get("searchinfo") or {}).get("total"),
            "returned": len(hits),
            "results": [
                {
                    "title": h.get("title"),
                    "snippet": strip_em(h.get("snippet") or ""),
                    "wordcount": h.get("wordcount"),
                    "url": "https://fa.wikinoor.ir/wiki/"
                    + quote((h.get("title") or "").replace(" ", "_")),
                }
                for h in hits
            ],
            "hint": "عنوان (title) را به wikinoor_page بدهید تا متن کامل مقاله را بگیرید",
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def wikinoor_page(
    title: str, max_length: Annotated[int, Field(ge=0, le=30000)] = 12000
) -> str:
    """متن کامل مقاله ویکی‌نور + جعبه اطلاعات کتاب/شخص.

    Returns the cleaned article text plus structured infobox fields
    (پدیدآورندگان، ناشر، سال نشر، کد کتابخانه دیجیتال نور ...).
    Redirects are followed automatically.

    Args:
        title: عنوان مقاله از wikinoor_search
        max_length: حداکثر طول متن (پیش‌فرض 12000 کاراکتر)
    """
    from .. import server

    if err := _required_text(title, "title"):
        return err
    max_length = _budget(max_length, 12000)
    try:
        data = await server._wcl().page(title)
    except SiteError as exc:
        return _err(exc)
    p = data.get("parse") or {}
    wt = (p.get("wikitext") or {}).get("*") or ""
    if not wt:
        return _err(SiteError(f"wikinoor article '{title}' not found"))
    text, infobox = wikitext_to_text(wt)
    text, truncated = _clip(text, max_length)
    return json.dumps(
        {
            "title": p.get("title"),
            "infobox": infobox,
            "text": text,
            "truncated": truncated,
            "url": "https://fa.wikinoor.ir/wiki/"
            + quote((p.get("title") or title).replace(" ", "_")),
        },
        ensure_ascii=False,
        indent=1,
    )
