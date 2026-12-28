import json
from typing import Annotated

from pydantic import Field

from ..core import _budget, _cap, _clip, _err, _pos, _positive_id, _required_text, _tool
from ..hadith_client import HadithError
from ..textutil import (
    clean_hadith_text,
    fold_arabic,
    strip_em,
)


@_tool()
async def hadith_search(
    text: str,
    page_number: Annotated[int, Field(ge=1)] = 1,
    page_size: Annotated[int, Field(ge=1, le=20)] = 10,
    source_ids: list[int] | None = None,
    search_in: str = "hadith",
    search_type: str = "and",
    is_erab: bool = True,
    translate: bool = False,
    explanation: bool = False,
) -> str:
    """جستجوی متن حدیث در پایگاه جامع‌الاحادیث (hadith.inoor.ir).

    Searches 350+ shi'a hadith sources (کافی، بحار، وسائل، نهج‌البلاغه...).
    Returns highlighted snippets + hadithId + sourceId + volume/page +
    link to the same hadith in noorlib.

    NOTE: this tool does NOT validate sanad/rejal grading — treat results
    as raw source text, not as verified hadith.

    Args:
        text: عبارت جستجو (عربی/فارسی)، مثل «العقل» یا «خیر الناس»
        page_number: صفحه نتایج
        page_size: تعداد نتیجه (5-20)
        source_ids: فهرست sourceId برای محدود کردن به منابع خاص (از hadith_sources)
        search_in: hadith | translate | explanation | all
        search_type: and | or | exact
        is_erab: جستجو با اعراب
        translate: جستجو در ترجمه‌ها
        explanation: جستجو در شرح‌ها
    """
    from .. import server

    if err := _required_text(text, "text"):
        return err
    page_number = _pos(page_number)
    page_size = _cap(page_size, 10, 20)
    try:
        data = await server._hcl().search(
            text,
            page_number,
            page_size,
            source_ids,
            search_in,
            search_type,
            is_erab=is_erab,
            translate=translate,
            explanation=explanation,
        )
    except HadithError as exc:
        return _err(exc)

    results = []
    for r in data.get("resultList", []):
        hl = r.get("highLight") or []
        snippet = strip_em(hl[0]) if hl else ""
        results.append(
            {
                "hadithId": r.get("hadithId"),
                "sourceId": r.get("sourceId"),
                "book": r.get("bookTitleShort") or r.get("bookTitle"),
                "author": r.get("authorTitle"),
                "vol": r.get("vol"),
                "page": r.get("pageNum"),
                "snippet": snippet,
                "noorlibLink": r.get("noorLibLink"),
            }
        )
    return json.dumps(
        {
            "query": text,
            "hadithCount": data.get("hadithCount"),
            "groupCount": data.get("groupCount"),
            "returned": len(results),
            "results": results,
            "hint": "برای متن کامل حدیث و سند، hadithId را به hadith_by_id بدهید",
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def hadith_by_id(
    hadith_id: Annotated[int, Field(ge=1)],
    search_phrase: str = "",
    max_chars: Annotated[int, Field(ge=0, le=30000)] = 12000,
) -> str:
    """متن کامل یک حدیث + سند + مسیر کتاب (hadith.inoor.ir).

    Returns the full text (with narrator chain preserved in `narrators`),
    TOC path (کتاب/باب), translations list and the same-hadith occurrences
    in other sources (groupTogetherList).

    NOTE: sanad/rejal grading is NOT validated here.

    Args:
        hadith_id: شناسه حدیث از hadith_search
        search_phrase: عبارت جستجو برای هایلایت (اختیاری)
        max_chars: سقف طول متن حدیث (پیش‌فرض 12000؛ 0 = بی‌سقف)
    """
    from .. import server

    if err := _positive_id(hadith_id, "hadith_id"):
        return err
    max_chars = _budget(max_chars, 12000)
    try:
        rows = await server._hcl().hadith_by_id([hadith_id], "arabic", search_phrase)
    except HadithError as exc:
        return _err(exc)
    if not rows:
        return _err(HadithError(f"hadith {hadith_id} not found"))
    r = rows[0]
    plain, structure = clean_hadith_text(r.get("text") or "")
    toc_path = [t.get("title") for t in (r.get("tocInfo") or []) if t.get("title")]
    together = [
        {
            "hadithId": g.get("hadithId"),
            "sourceId": g.get("sourceId"),
            "source": g.get("sourceMainTitle"),
            "vol": g.get("vol"),
            "page": g.get("pageNum"),
        }
        for g in (r.get("groupTogetherList") or [])
    ]
    plain, truncated = _clip(plain, max_chars)
    result: dict = {
        "hadithId": r.get("hadithId"),
        "sourceId": r.get("sourceId"),
        "book": r.get("bookTitleShort") or r.get("bookTitle"),
        "author": r.get("authorTitle"),
        "vol": r.get("vol"),
        "page": r.get("pageNum"),
        "tocPath": toc_path,
        "text": plain,
        "narrators": structure.get("Narrator", []),
        "infallible": structure.get("Innocent", []),
        "sourceBook": structure.get("Book", []),
        "sameHadithInOtherSources": together,
        "noorlibLink": r.get("noorLibLink"),
        "url": f"https://hadith.inoor.ir/fa/hadith/{hadith_id}",
    }
    translations = [
        {
            "language": t.get("languageTitle") or t.get("language"),
            "text": clean_hadith_text(t.get("text") or "")[0],
        }
        for t in (r.get("translateList") or [])
    ]
    if translations:
        result["translations"] = translations
    if truncated:
        result["truncated"] = True
    return json.dumps(result, ensure_ascii=False, indent=1)


@_tool()
async def hadith_sources(
    query: str = "",
    page_size: Annotated[int, Field(ge=1, le=100)] = 50,
    page_number: Annotated[int, Field(ge=1)] = 1,
) -> str:
    """فهرست منابع حدیثی hadith.inoor.ir (۳۵۰+ کتاب) با sourceId هرکدام.

    Filtering is Unicode-folded (ك↔ک, ي↔ی, alef/heh forms, tashkeel) so
    both Arabic and Persian letter forms match.

    NOTE: sourceId comes back as a STRING — pass it through as-is.

    Args:
        query: فیلتر عنوان/نویسنده (مثل «کافی» یا «مجلسی»؛ خالی = همه)
        page_size: تعداد نتیجه (پیش‌فرض 50)
        page_number: صفحه نتایج
    """
    from .. import server

    page_number = _pos(page_number)
    page_size = _cap(page_size, 50, 100)
    try:
        rows = await server._hcl().sources(page_size=900)
    except HadithError as exc:
        return _err(exc)
    q = fold_arabic(query)
    if q:
        rows = [
            s
            for s in rows
            if q
            in fold_arabic(
                " ".join(
                    x
                    for x in (
                        s.get("title"),
                        s.get("shortTitle"),
                        s.get("author"),
                    )
                    if x
                )
            )
        ]
    total = len(rows)
    start = (page_number - 1) * page_size
    rows = rows[start : start + page_size]
    return json.dumps(
        {
            "total": total,
            "returned": len(rows),
            "sources": [
                {
                    "sourceId": s.get("id"),
                    "title": s.get("title"),
                    "shortTitle": s.get("shortTitle"),
                    "author": s.get("author"),
                    "publisher": s.get("publisher"),
                    "publishYear": s.get("publishYear"),
                    "wikinoorUrl": s.get("wikinoorUrl"),
                }
                for s in rows
            ],
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def hadith_toc(source_id: Annotated[int, Field(ge=1)]) -> str:
    """فهرست مطالب یک منبع حدیثی (کتاب‌ها و ابواب).

    Args:
        source_id: شناسه منبع از hadith_sources (رشته؛ مثلا '2643' = الروضة من الكافي). منابع بدون TOC، فهرست خالی می‌دهند.
    """
    from .. import server

    if err := _positive_id(source_id, "source_id"):
        return err
    try:
        nodes = await server._hcl().toc(source_id)
    except HadithError as exc:
        return _err(exc)
    return json.dumps(
        {
            "sourceId": source_id,
            "count": len(nodes),
            "nodes": [
                {
                    "id": n.get("id"),
                    "parentId": n.get("parentId"),
                    "title": n.get("title"),
                    "level": n.get("levelNum"),
                    "hadithCount": n.get("hadithCount"),
                    "childCount": n.get("childCount"),
                }
                for n in nodes
            ],
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def hadith_related(
    hadith_id: Annotated[int, Field(ge=1)], source_id: Annotated[int, Field(ge=1)]
) -> str:
    """حدیث‌های مشابه یک حدیث (RelatedHadith در hadith.inoor.ir).

    Args:
        hadith_id: شناسه حدیث از hadith_search
        source_id: شناسه منبع همان حدیث
    """
    from .. import server

    if err := _positive_id(hadith_id, "hadith_id"):
        return err
    if err := _positive_id(source_id, "source_id"):
        return err
    try:
        rows = await server._hcl().related(hadith_id, source_id)
    except HadithError as exc:
        return _err(exc)
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        out.append(
            {
                "hadithId": r.get("hadithId"),
                "sourceId": r.get("sourceId"),
                "book": r.get("bookTitleShort") or r.get("bookTitle"),
                "vol": r.get("vol"),
                "page": r.get("pageNum"),
                "snippet": strip_em(r.get("text") or "")[:300],
            }
        )
    return json.dumps(
        {
            "hadithId": hadith_id,
            "returned": len(out),
            "related": out,
            "hint": "hadithId را به hadith_by_id بدهید برای متن کامل",
        },
        ensure_ascii=False,
        indent=1,
    )
