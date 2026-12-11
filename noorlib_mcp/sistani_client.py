"""Read the Persian publications of the official office of Ayatollah Sistani."""

from __future__ import annotations

import os
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from .siteclient import SiteClient, SiteError
from .textutil import fold_arabic, html_to_text

OFFICE = "https://www.sistani.org"
MARJA = "آیت‌الله سید علی حسینی سیستانی"
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_QA = re.compile(
    r"پرسش\s*[:：]\s*(?P<question>.*?)پاسخ\s*[:：]\s*(?P<answer>.*?)"
    r"(?:www\.)?sistani\.org/(?P<id>[0-9]+)/?",
    re.S,
)
_ISSUE = re.compile(r"(?m)^[ \t]*مس[اأئ]ل[هۀ]\s+([0-9۰-۹٠-٩]+)\s*[.\-–:ـ]?\s*")


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self.href = ""
        self.label: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href") or ""
            self.label = []

    def handle_data(self, data):
        if self.href:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href, " ".join("".join(self.label).split())))
            self.href = ""


def _div_content(markup: str, class_name: str) -> str:
    opening = re.search(
        rf'<div\b[^>]*\bclass="[^"]*\b{re.escape(class_name)}\b[^"]*"[^>]*>',
        markup,
        re.I,
    )
    if opening is None:
        return ""
    depth = 1
    remainder = markup[opening.end() :]
    for tag in re.finditer(r"</?div\b[^>]*>", remainder, re.I):
        depth += -1 if tag[0].startswith("</") else 1
        if depth == 0:
            return remainder[: tag.start()]
    return ""


def _fold(text: str) -> str:
    return " ".join(fold_arabic(text).replace("\u200c", " ").replace("ـ", "").casefold().split())


class SistaniClient(SiteClient):
    name = "sistani"

    def __init__(self) -> None:
        super().__init__(
            os.environ.get("SISTANI_MCP_BASE_URL", OFFICE),
            timeout=float(os.environ.get("SISTANI_MCP_TIMEOUT", "30")),
            throttle=float(os.environ.get("SISTANI_MCP_THROTTLE", "1.2")),
            retries=int(os.environ.get("SISTANI_MCP_RETRIES", "3")),
            headers={"Accept": "text/html"},
        )

    async def topics(self, query: str) -> list[dict]:
        index = "/persian/qa/"
        parser = _Links()
        parser.feed(await self.get(index, response_text=True))
        topics = {}
        for href, label in parser.links:
            target = urlsplit(urljoin(OFFICE + index, href))
            match = re.fullmatch(r"/persian/qa/([0-9]+)/?", target.path)
            if target.hostname in {"www.sistani.org", "sistani.org"} and match and label:
                topic_id = match[1]
                topics.setdefault(
                    topic_id,
                    {
                        "topicId": topic_id,
                        "title": label,
                        "url": f"{OFFICE}{index}{topic_id}/",
                    },
                )
        if not topics:
            raise SiteError("فهرست موضوعات استفتائات در قالب مورد انتظار پیدا نشد")
        terms = _fold(query).split()
        return [row for row in topics.values() if all(t in _fold(row["title"]) for t in terms)]

    async def answers(self, topic_id: str) -> list[dict]:
        path = f"/persian/qa/{topic_id}/"
        page = html_to_text(await self.get(path, response_text=True))
        answers = [
            {
                "answerId": match["id"],
                "topicId": topic_id,
                "question": match["question"].strip(),
                "answer": match["answer"].strip(),
                "url": f"{OFFICE}/persian/qa/{match['id']}/",
                "topicUrl": OFFICE + path,
            }
            for match in _QA.finditer(page)
            if match["question"].strip() and match["answer"].strip()
        ]
        if not answers:
            raise SiteError("پرسش و پاسخ در قالب مورد انتظار پیدا نشد")
        return answers

    async def issue(self, book_id: int, section_id: int, issue_number: int) -> dict:
        path = f"/persian/book/{book_id}/{section_id}/"
        markup = await self.get(path, response_text=True)
        heading = re.search(r'<h1\b[^>]*class="c"[^>]*>(.*?)</h1\s*>', markup, re.I | re.S)
        body_markup = _div_content(markup, "book-text")
        page = html_to_text(body_markup)
        footnotes = html_to_text(_div_content(markup, "book-footnote"))
        issues = list(_ISSUE.finditer(page))
        for index, match in enumerate(issues):
            if int(match[1].translate(_DIGITS)) != issue_number:
                continue
            end = issues[index + 1].start() if index + 1 < len(issues) else len(page)
            body = page[match.end() : end].strip()
            if body:
                return {
                    "bookId": book_id,
                    "sectionId": section_id,
                    "issueNumber": issue_number,
                    "section": html_to_text(heading[1]) if heading else "",
                    "text": body,
                    "url": OFFICE + path,
                    "sectionFootnotes": footnotes,
                }
        raise SiteError("این شمارهٔ مسئله در بخش رساله پیدا نشد")
