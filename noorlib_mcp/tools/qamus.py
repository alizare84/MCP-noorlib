import json
from typing import Annotated

from pydantic import Field

from ..core import _cap, _err, _pos, _required_text, _tool
from ..siteclient import SiteError
from ..textutil import (
    strip_em,
)


@_tool()
async def qamus_search(
    text: str,
    category: str = "vocabulary",
    page_index: Annotated[int, Field(ge=1)] = 1,
    page_limit: Annotated[int, Field(ge=1, le=20)] = 10,
    search_in: str = "fa",
) -> str:
    """جستجوی واژه در لغت‌نامه قاموس نور (۳۶۹ هزار واژه، ۱۶۳ فرهنگ).

    Returns headwords with meanings from classical Persian/Arabic
    dictionaries (معین، دهخوار، قرشی...).

    Args:
        text: واژه (مثل «نور» یا «توحید»)
        category: vocabulary (واژه) | term (اصطلاح) | name (نام) — مقدار نامعتبر خطا می‌دهد
        page_index: شماره صفحه نتایج
        page_limit: تعداد نتیجه
        search_in: زبان ورودی: fa (پیش‌فرض) | ar (واژه عربی)
    """
    from .. import server

    if err := _required_text(text, "text"):
        return err
    page_index = _pos(page_index)
    page_limit = _cap(page_limit, 10, 20)
    try:
        data = await server._mcl().search(
            text,
            category=category,
            page_index=page_index,
            page_limit=page_limit,
            search_in=search_in,
        )
    except (SiteError, ValueError) as exc:
        return _err(exc)
    hws = data.get("headWords") or []
    qty = data.get("quantity") or {}
    out = []
    for h in hws:
        words = []
        for w in h.get("words") or []:
            descs = []
            for d in (w.get("descriptions") or [])[:3]:
                parts = [dd.get("text") for dd in (d.get("descriptionDetails") or [])[:3]]
                descs.append(" | ".join(x for x in parts if x))
            words.append({"word": w.get("text"), "meanings": descs[:3]})
        out.append(
            {
                "headWordId": h.get("id"),
                "headWord": strip_em(h.get("text") or ""),
                "conformity": h.get("conformity"),
                "words": words,
            }
        )
    return json.dumps(
        {
            "query": text,
            "category": category,
            "counts": qty,
            "returned": len(out),
            "headWords": out,
            "hint": "برای معانی کامل‌تر headWordId را به qamus_word بدهید",
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def qamus_word(head_word_id: str) -> str:
    """معانی کامل یک واژه از قاموس نور (ریشه، جمع، مثال‌ها، فرهنگ‌ها).

    Args:
        head_word_id: شناسه واژه از qamus_search (مثل 4J781M)
    """
    from .. import server

    if err := _required_text(head_word_id, "head_word_id"):
        return err
    try:
        d = await server._mcl().word(head_word_id)
    except SiteError as exc:
        return _err(exc)
    meanings = []
    for m in d.get("meaning") or []:
        descs = []
        for dd in (m.get("descriptions") or [])[:4]:
            parts = [x.get("text") for x in (dd.get("descriptionDetails") or [])[:4]]
            descs.append(" | ".join(x for x in parts if x))
        meanings.append({"word": m.get("text"), "meanings": descs})
    return json.dumps(
        {
            "headWordId": d.get("id"),
            "headWord": (d.get("headWord") or "").strip(),
            "phonetic": d.get("phoneticTitle"),
            "plural": d.get("pluralWord"),
            "root": d.get("root"),
            "meanings": meanings,
            "url": f"https://qamus.inoor.ir/fa/word/{head_word_id}",
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def qamus_dictionaries(
    page_number: Annotated[int, Field(ge=1)] = 1,
    page_size: Annotated[int, Field(ge=1, le=50)] = 20,
    query: str = "",
) -> str:
    """فهرست فرهنگ‌های موجود در قاموس نور (۱۶۳ فرهنگ عمومی و تخصصی).

    Args:
        page_number: شماره صفحه
        page_size: تعداد نتیجه
        query: فیلتر عنوان فرهنگ (مثل «قرشی»)
    """
    from .. import server

    page_number = _pos(page_number)
    page_size = _cap(page_size, 20, 50)
    try:
        data = await server._mcl().dictionaries(
            page_number=page_number, page_size=page_size, query=query
        )
    except SiteError as exc:
        return _err(exc)
    rows = data.get("resultList") or []
    return json.dumps(
        {
            "total": data.get("resultListTotalCount"),
            "returned": len(rows),
            "dictionaries": [
                {
                    "bookId": b.get("bookId"),
                    "title": strip_em(b.get("title") or ""),
                    "link": b.get("link"),
                    "creators": [c.get("name") for c in (b.get("creatorList") or [])],
                    "language": [lang.get("name") for lang in (b.get("languageList") or [])],
                    "hasText": b.get("hasTextContent"),
                }
                for b in rows
            ],
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def qamus_autocomplete(word: str, lang: str = "fa") -> str:
    """پیشنهاد واژه‌ها برای املای نادرست/ناقص (قاموس نور).

    Args:
        word: پیشوند یا قسمتی از واژه
        lang: fa | ar
    """
    from .. import server

    if err := _required_text(word, "word"):
        return err
    try:
        rows = await server._mcl().autocomplete(word, lang=lang)
    except SiteError as exc:
        return _err(exc)
    return json.dumps(
        {
            "word": word,
            "suggestions": rows[:20] if isinstance(rows, list) else [],
        },
        ensure_ascii=False,
        indent=1,
    )
