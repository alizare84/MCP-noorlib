import json
from typing import Annotated

from pydantic import Field

from ..core import _cap, _err, _pos, _positive_id, _required_text, _tool
from ..siteclient import SiteError


@_tool()
async def noordoc_search(
    text: str,
    page_number: Annotated[int, Field(ge=1)] = 1,
    page_size: Annotated[int, Field(ge=1, le=20)] = 10,
    from_title: bool = True,
    organization: str | None = None,
    education_level: str | None = None,
    has_pdf: int = 0,
) -> str:
    """جستجوی پایان‌نامه‌های علوم اسلامی و انسانی (noordoc.ir — ۱۴۹ هزار پایان‌نامه).

    Returns thesis titles with university, education level, year, advisor.

    Args:
        text: عبارت جستجو (در عنوان پایان‌نامه)
        page_number: شماره صفحه نتایج
        page_size: تعداد نتیجه
        from_title: جستجو در عنوان (true) به‌جای متن کامل
        organization: فیلتر دانشگاه/سازمان (مثل «دانشگاه تهران»)
        education_level: فیلتر مقطع (کارشناسی ارشد | دکتری)
        has_pdf: 1 = فقط پایان‌نامه‌های دارای PDF
    """
    from .. import server

    if err := _required_text(text, "text"):
        return err
    page_number = _pos(page_number)
    page_size = _cap(page_size, 10, 20)
    try:
        data = await server._dcl().search(
            text,
            page_number=page_number,
            page_size=page_size,
            from_title=from_title,
            organization=organization,
            education_level=education_level,
            has_pdf=has_pdf,
        )
    except SiteError as exc:
        return _err(exc)
    rows = (data.get("data") or {}).get("resultList") or []
    out = []
    for r in rows:
        t = (r.get("titles") or [{}])[0]
        out.append(
            {
                "thesisId": r.get("id"),
                "title": t.get("title"),
                "organization": (r.get("organization") or {}).get("title"),
                "educationLevel": (r.get("educationLevel") or {}).get("title"),
                "year": (r.get("defianceDate") or {}).get("original"),
                "pageCount": r.get("pageCount"),
                "hasPdf": r.get("hasPdf"),
                "students": [s.get("fullName") for s in (r.get("students") or [])][:3],
                "teachers": [s.get("fullName") for s in (r.get("teachers") or [])][:3],
            }
        )
    return json.dumps(
        {
            "query": text,
            "total": data.get("totalCount"),
            "returned": len(out),
            "theses": out,
            "hint": "thesisId را به noordoc_thesis بدهید برای چکیده و جزئیات کامل",
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def noordoc_thesis(thesis_id: Annotated[int, Field(ge=1)]) -> str:
    """جزئیات کامل یک پایان‌نامه: چکیده، دانشجو، استاد راهنما، کلیدواژه‌ها.

    Args:
        thesis_id: شناسه پایان‌نامه از noordoc_search
    """
    from .. import server

    if err := _positive_id(thesis_id, "thesis_id"):
        return err
    try:
        d = await server._dcl().thesis(thesis_id)
    except SiteError as exc:
        return _err(exc)
    if not d:
        return _err(SiteError(f"thesis {thesis_id} not found"))
    abstracts = [
        {"lang": a.get("language"), "text": a.get("text")}
        for a in (d.get("abstracts") or [])
        if a.get("text")
    ]
    return json.dumps(
        {
            "thesisId": d.get("id"),
            "title": ((d.get("titles") or [{}])[0]).get("title"),
            "organization": (d.get("organization") or {}).get("title"),
            "college": (d.get("college") or {}).get("title"),
            "field": (d.get("field") or {}).get("title"),
            "educationLevel": (d.get("educationLevel") or {}).get("title"),
            "year": (d.get("defianceDate") or {}).get("original"),
            "pageCount": d.get("pageCount"),
            "hasPdf": d.get("hasPdf"),
            "hasPage": d.get("hasPage"),
            "keywords": [k.get("title") for k in (d.get("keywords") or [])],
            "students": [s.get("fullName") for s in (d.get("students") or [])],
            "teachers": [s.get("fullName") for s in (d.get("teachers") or [])],
            "abstracts": abstracts,
            "url": f"https://noordoc.ir/fa/thesis/view/{thesis_id}",
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def noordoc_thesis_pages(
    thesis_id: Annotated[int, Field(ge=1)], limit: Annotated[int, Field(ge=1, le=50)] = 20
) -> str:
    """فهرست صفحات موجود (اینونتاری) یک پایان‌نامه در noordoc.ir.

    Args:
        thesis_id: شناسه پایان‌نامه از noordoc_search
        limit: حداکثر تعداد ردیف
    """
    from .. import server

    if err := _positive_id(thesis_id, "thesis_id"):
        return err
    limit = _cap(limit, 20, 50)
    try:
        items = await server._dcl().thesis_pages(thesis_id, limit=limit)
    except SiteError as exc:
        return _err(exc)
    return json.dumps(
        {
            "thesisId": thesis_id,
            "returned": len(items),
            "pages": items,
            "url": f"https://noordoc.ir/fa/thesis/view/{thesis_id}",
        },
        ensure_ascii=False,
        indent=1,
    )
