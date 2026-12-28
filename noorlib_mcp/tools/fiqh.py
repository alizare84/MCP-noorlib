import json
import re
from typing import Annotated

from pydantic import Field

from ..core import _cap, _err, _pos, _positive_id, _required_text, _tool
from ..sistani_client import MARJA


@_tool()
async def fatwa_search(query: str, limit: Annotated[int, Field(ge=1, le=50)] = 15) -> str:
    """Search the Persian topic index of Ayatollah Sistani's published Q&A.

    Args:
        query: Persian keywords in the topic title, e.g. «روزه مسافر» or «خمس»
        limit: Maximum matching topics
    """
    from .. import server

    if err := _required_text(query, "عبارت جست‌وجو"):
        return err
    rows = await server._scl().topics(query)
    return json.dumps(
        {"marja": MARJA, "language": "fa", "topics": rows[: _cap(limit, 15, 50)]},
        ensure_ascii=False,
    )


@_tool()
async def fatwa_get(
    topic_id: str, answer_id: int = 0, page: int = 1, limit: Annotated[int, Field(ge=1, le=10)] = 5
) -> str:
    """Read published Persian Q&A from Ayatollah Sistani's office.

    Args:
        topic_id: topicId from fatwa_search, preserving leading zeros
        answer_id: Optional answerId to fetch one question and answer
        page: Page of answers when answer_id is omitted
        limit: Number of answers per page
    """
    from .. import server

    if not re.fullmatch(r"[0-9]{1,10}", topic_id):
        return _err(ValueError("topic_id باید شناسهٔ عددی خروجی fatwa_search باشد"))
    if answer_id < 0:
        return _err(ValueError("answer_id باید نامنفی باشد"))
    rows = await server._scl().answers(topic_id)
    total = len(rows)
    if answer_id:
        rows = [row for row in rows if row["answerId"] == str(answer_id)]
        if not rows:
            return _err(ValueError("این پاسخ در موضوع خواسته‌شده پیدا نشد"))
    else:
        limit = _cap(limit, 5, 10)
        offset = (_pos(page) - 1) * limit
        rows = rows[offset : offset + limit]
    return json.dumps(
        {"marja": MARJA, "language": "fa", "topicTotal": total, "answers": rows},
        ensure_ascii=False,
    )


@_tool()
async def risalah_get_issue(
    book_id: Annotated[int, Field(ge=1)], section_id: Annotated[int, Field(ge=1)], issue_number: int
) -> str:
    """Read one numbered issue from an official Persian Sistani risalah section.

    Args:
        book_id: First numeric ID in /persian/book/{book_id}/{section_id}/
        section_id: Second numeric ID in the official section URL
        issue_number: The printed issue number within that section
    """
    from .. import server

    for value, label in (
        (book_id, "book_id"),
        (section_id, "section_id"),
        (issue_number, "issue_number"),
    ):
        if err := _positive_id(value, label):
            return err
    issue = await server._scl().issue(book_id, section_id, issue_number)
    return json.dumps({"marja": MARJA, "language": "fa", **issue}, ensure_ascii=False)
