import json
from typing import Annotated

from pydantic import Field

from ..core import _cap, _err, _pos, _required_text, _tool
from ..siteclient import SiteError
from ..tarikh_client import decode_tarikh_date
from ..textutil import (
    html_to_text,
    strip_em,
)


def _event_type(row: dict):
    """Prefer the human-readable event type; fall back to the numeric id."""
    title = row.get("EventTypeTitle")
    if title:
        return title
    return row.get("EventTypeId")


# --------------------------------------------------------------- tarikh tools
@_tool()
async def tarikh_search(
    text: str,
    page_number: Annotated[int, Field(ge=1)] = 1,
    page_size: Annotated[int, Field(ge=1, le=20)] = 10,
    event_type_id: int = 0,
    source_id: int = 0,
    start_date: int = 0,
    end_date: int = 0,
) -> str:
    """جستجوی رویدادهای تاریخی (tarikh.inoor.ir — صدها هزار رویداد).

    Returns matching historical events (births, deaths, battles, treaties)
    with their dates. Dates are hejri-qamari per the upstream API.

    Args:
        text: عبارت جستجو (مثل «جنگ جمل» یا «فتح بغداد»)
        page_number: شماره صفحه نتایج
        page_size: تعداد نتیجه
        event_type_id: شناسه نوع رویداد (0 = همه)
        source_id: شناسه منبع (0 = همه)
        start_date: آغاز بازه تاریخ، قالب YYMMDD قمری مثل 610801 = 61/08/01 (0 = بدون فیلتر)
        end_date: پایان بازه تاریخ، همان قالب (0 = بدون فیلتر)
    """
    from .. import server

    if err := _required_text(text, "text"):
        return err
    page_number = _pos(page_number)
    page_size = _cap(page_size, 10, 20)
    try:
        data = await server._tcl().search(
            text,
            page_number=page_number,
            page_size=page_size,
            event_type_id=event_type_id,
            source_id=source_id,
            start_date=start_date,
            end_date=end_date,
        )
    except SiteError as exc:
        return _err(exc)
    rows = data.get("ResultList") or []
    out = []
    for r in rows:
        ev = r.get("SelectedEvent") or r
        out.append(
            {
                "eventId": ev.get("EventId"),
                "title": strip_em(ev.get("EventTitle") or ""),
                "type": _event_type(ev),
                "date": decode_tarikh_date(ev.get("StartDate")),
                "comment": strip_em(ev.get("Comment") or "")[:200],
            }
        )
    return json.dumps(
        {
            "query": text,
            "total": data.get("Count"),
            "returned": len(out),
            "events": out,
            "hint": "eventId را به tarikh_event بدهید برای شرح کامل رویداد",
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def tarikh_event(event_id: str) -> str:
    """شرح کامل یک رویداد تاریخی (توضیح، شخصیت‌ها، منابع گزارش با لینک noorlib).

    Args:
        event_id: شناسه رویداد از tarikh_search (مثل FF5FD)
    """
    from .. import server

    if err := _required_text(event_id, "event_id"):
        return err
    try:
        d = await server._tcl().event(event_id)
    except SiteError as exc:
        return _err(exc)
    if not d:
        return _err(SiteError(f"event {event_id} not found"))
    reports = []
    for r in (d.get("EventDetailReports") or [])[:10]:
        reports.append(
            {
                "source": r.get("BookTitle"),
                "summary": strip_em(r.get("Comment") or ""),
                "quote": html_to_text(r.get("SelectedText") or ""),
                "page": r.get("StartPageNumber"),
                "noorlibLink": r.get("NoorLibLink"),
            }
        )
    persons = [
        {"name": p.get("PersonTitle") or p.get("Title"), "role": p.get("PersonRoleTitle")}
        for p in (d.get("EventDetailPersons") or [])
        if isinstance(p, dict)
    ]
    return json.dumps(
        {
            "eventId": d.get("EventId"),
            "title": strip_em(d.get("EventTitle") or ""),
            "type": _event_type(d),
            "date": decode_tarikh_date(d.get("StartDate")),
            "weekDay": d.get("WeekDayPhrase"),
            "description": html_to_text(d.get("Description") or ""),
            "persons": persons,
            "keywords": [
                k.get("Title") or k.get("KeywordTitle")
                for k in (d.get("EventDetailKeywords") or [])
                if isinstance(k, dict)
            ],
            "reports": reports,
            "url": f"https://tarikh.inoor.ir/fa/event/page/{event_id}",
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def tarikh_today() -> str:
    """رویدادهای امروز در تقویم هجری قمری.

    هر ردیف `eventId` دارد؛ برای شرح کامل آن را به tarikh_event بدهید.
    فیلد `type` عنوان نوع رویداد است و اگر عنوان نباشد شناسهٔ عددی است.
    """
    from .. import server

    try:
        rows = await server._tcl().today()
    except SiteError as exc:
        return _err(exc)
    return json.dumps(
        {
            "count": len(rows),
            "events": [
                {
                    "eventId": e.get("EventId"),
                    "title": strip_em(e.get("EventTitle") or ""),
                    "type": _event_type(e),
                    "date": decode_tarikh_date(e.get("StartDate")),
                    "comment": strip_em(e.get("Comment") or "")[:150],
                }
                for e in rows
            ],
        },
        ensure_ascii=False,
        indent=1,
    )
