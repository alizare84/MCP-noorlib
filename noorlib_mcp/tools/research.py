"""Cross-source discovery and bounded evidence retrieval."""

import asyncio
import json
import re
from difflib import SequenceMatcher
from typing import Annotated, Literal

from pydantic import Field

from ..core import _tool
from ..protocol import citation
from ..textutil import fold_arabic

Positive = Annotated[int, Field(ge=1)]
Source = Literal[
    "quran", "hadith", "noorlib", "qamus", "wikinoor", "noordoc", "tarikh", "ganjoor", "fatwa"
]
ROUTES = {
    "quran": ("results", "page_size"),
    "hadith": ("results", "page_size"),
    "noorlib": ("books", "page_size"),
    "qamus": ("headWords", "page_limit"),
    "wikinoor": ("results", "limit"),
    "noordoc": ("theses", "page_size"),
    "tarikh": ("events", "page_size"),
    "ganjoor": ("poems", "page_size"),
    "fatwa": ("topics", "limit"),
}


def normalize(text):
    return " ".join(fold_arabic(text).replace("ـ", "").replace("\u200c", " ").split())


@_tool()
async def research_search(
    query: Annotated[str, Field(max_length=300)],
    sources: list[Source] | None = None,
    limit_per_source: Annotated[int, Field(ge=1, le=10)] = 5,
    mode: Literal["native", "exact", "normalized", "variants", "fuzzy", "root"] = "native",
) -> str:
    """جست‌وجوی هم‌زمان در منابع. exact روی متن بازگشتی اعمال می‌شود. root فقط برای قرآن است."""
    from .. import server

    if not normalize(query).strip("،؛.:!?؟«»") or sources == []:
        raise ValueError("عبارت یا فهرست منابع خالی است")
    chosen = list(
        dict.fromkeys(
            sources or (["quran"] if mode == "root" else ["quran", "hadith", "noorlib", "qamus"])
        )
    )
    if mode == "root" and chosen != ["quran"]:
        raise ValueError("root فقط برای قرآن است")
    queries = [query]
    if mode in ("variants", "normalized", "fuzzy"):
        folded = normalize(query)
        queries = (
            [folded]
            if mode == "normalized"
            else list(dict.fromkeys([query, folded, folded.translate(str.maketrans("کی", "كي"))]))
        )

    async def search(site):
        field, limit = ROUTES[site]
        rows = []
        errors = []
        for term in queries:
            options = {limit: limit_per_source}
            if site == "quran":
                options.update(exact=mode == "exact", root_only=mode == "root")
            data = json.loads(await getattr(server, site + "_search")(term, **options))
            if "error" in data:
                errors.append(data)
                continue
            if not isinstance(data.get(field), list):
                errors.append(
                    {"error": "ساختار پاسخ نامعتبر است", "code": "UPSTREAM", "retryable": False}
                )
                continue
            for row in data[field]:
                if mode in ("exact", "fuzzy") and not any(
                    (
                        query in value
                        if mode == "exact"
                        else evidence(value[:1500], query, "fuzzy") is not None
                    )
                    for k, value in row.items()
                    if isinstance(value, str) and k not in ("link", "url")
                ):
                    continue
                if row not in rows:
                    rows.append(row)
                if len(rows) >= limit_per_source:
                    break
            if len(rows) >= limit_per_source:
                break
        return {"results": rows, "errors": errors}

    groups = dict(zip(chosen, await asyncio.gather(*(search(s) for s in chosen))))
    out = {"query": query, "mode": mode, "sources": groups}
    if all(len(g["errors"]) == len(queries) for g in groups.values()):
        out.update(
            error="همهٔ منابع خطا دادند",
            code="UPSTREAM",
            retryable=any(e.get("retryable") for g in groups.values() for e in g["errors"]),
        )
    return json.dumps(out, ensure_ascii=False)


@_tool()
async def noorlib_read_range(
    book_id: Positive,
    start_page: Positive,
    end_page: Positive,
    volume: Positive = 1,
    section_number: Positive = 1,
    max_chars: Annotated[int, Field(ge=1, le=30000)] = 20000,
) -> str:
    """مطالعهٔ حداکثر ده صفحهٔ متوالی از یک بخش. شمارهٔ صفحه نسبت به بخش است."""
    from .. import server

    if (
        not 1 <= end_page - start_page + 1 <= 10
        or min(book_id, start_page, volume, section_number, max_chars) < 1
    ):
        raise ValueError("بازه باید یک تا ده صفحه از یک بخش باشد")
    pages = []
    resume = None
    for number in range(start_page, end_page + 1):
        if max_chars <= 0:
            resume = number
            break
        page = json.loads(
            await server.noorlib_book_page(book_id, number, volume, section_number, max_chars=0)
        )
        if "error" in page:
            if not pages:
                return json.dumps(page, ensure_ascii=False)
            pages.append(page | {"requestedPage": number})
            resume = number
            break
        if str(page.get("pageNumber")) != str(number) or str(page.get("sectionNumber")) != str(
            section_number
        ):
            return server._err(server.SiteError("شناسهٔ صفحه یا بخش با درخواست تطابق ندارد"))
        page["citation"] = citation("noorlib_book_page", page)
        text = page.get("text") or ""
        if len(text) > max_chars:
            page.update(text=text[:max_chars], truncated=True)
            resume = number
        pages.append(page)
        if resume or (
            not text
            and not page.get("images")
            and (page.get("validation") or {}).get("type") != "successful"
        ):
            resume = number
            break
        max_chars -= len(text)
    return json.dumps(
        {"pages": pages, "resumePage": resume, "truncated": resume is not None}, ensure_ascii=False
    )


def evidence(text, quote, mode):
    if mode == "exact":
        index = text.find(quote)
        if index >= 0:
            return index, index + len(quote), 1.0
        return None
    words = list(re.finditer(r"\S+", text))
    needle = normalize(quote).strip("،؛.:!?؟«»")
    width = len(needle.split())
    best = None
    for i, word in enumerate(words):
        if i + width > len(words):
            break
        end = words[i + width - 1].end()
        candidate = normalize(text[word.start() : end]).strip("،؛.:!?؟«»")
        if candidate == needle:
            return word.start(), end, 1.0
        if mode == "fuzzy" and len(candidate) <= 2 * len(needle):
            score = SequenceMatcher(None, needle, candidate).ratio()
            if score >= 0.8 and (not best or score > best[2]):
                best = word.start(), end, score
    return best


@_tool()
async def verify_quote(
    quote: Annotated[str, Field(max_length=300)],
    book_id: Positive,
    match_mode: Literal["exact", "normalized", "fuzzy"] = "normalized",
    page_number: Positive | None = None,
    volume: Positive = 1,
    section_number: Positive = 1,
) -> str:
    """بررسی نقل‌قول در یک صفحهٔ مشخص یا حداکثر ۱۰ بریدهٔ جست‌وجو. نبود تطابق نفی وجود در کتاب نیست."""
    from .. import server

    if not normalize(quote) or not normalize(quote).strip("،؛.:!?؟«»"):
        raise ValueError("نقل‌قول خالی است")
    if page_number is not None:
        raw = await noorlib_read_range(
            book_id, page_number, page_number, volume, section_number, 30000
        )
        data = json.loads(raw)
        rows = data.get("pages", [])
    else:
        term = quote if match_mode == "exact" else normalize(quote)
        raw = await server.noorlib_search_in_book(book_id, term, page_size=10, volume_number=volume)
        data = json.loads(raw)
        rows = data.get("results", [])[:10]
    if "error" in data:
        return raw
    matches = []
    checked = 0
    for row in rows:
        text = (row.get("text") or "")[:30000]
        if not text:
            continue
        checked += 1
        match = evidence(text, quote, match_mode)
        if match:
            start, end, score = match
            matches.append(
                {
                    "citation": citation("noorlib", dict(row, bookId=book_id)),
                    "before": text[max(0, start - 120) : start],
                    "match": text[start:end],
                    "after": text[end : end + 120],
                    "similarity": round(score, 4),
                    "literal": text[start:end] == quote,
                }
            )
    return json.dumps(
        {
            "scope": "page" if page_number else "snippets",
            "bookId": book_id,
            "volume": volume,
            "page": page_number,
            "section": section_number if page_number else None,
            "checked": checked,
            "mode": match_mode,
            "matches": matches,
            "truncated": data.get("truncated", False),
            "status": "candidate" if matches else "no_match_in_scope" if checked else "no_text",
        },
        ensure_ascii=False,
    )


@_tool()
async def citation_export(
    book_id: Positive,
    style: Literal["hawza", "apa", "chicago", "bibtex", "ris"] = "hawza",
    volume: Positive | None = None,
    page: Positive | None = None,
    section_number: Positive | None = None,
) -> str:
    """پیش‌نویس ارجاع کتاب نورلایب با اطلاعات موجود. شماره‌های ورودی را با نسخهٔ چاپی تطبیق دهید."""
    from .. import server

    raw = await server.noorlib_book_info(book_id)
    info = json.loads(raw)
    if "error" in info:
        return raw

    def clean(value):
        return " ".join(str(value or "").split())

    title = clean(info.get("title"))
    if not title or str(info.get("bookId")) != str(book_id):
        return server._err(server.SiteError("عنوان یا شناسهٔ کتاب قابل تأیید نیست"))
    authors = [
        clean(c["name"])
        for c in info["creators"]
        if c.get("name")
        and normalize(c.get("role") or "") in ("مولف", "نویسنده", "پدیداور", "author")
    ]
    author = "، ".join(authors)
    url = info["url"]
    ref = citation("noorlib", info) | {
        "volume": volume,
        "page": page,
        "section": section_number,
        "author": author or None,
    }
    loc = "، ".join(
        f"{key} {n}" for key, n in (("ج", volume), ("بخش", section_number), ("ص", page)) if n
    )
    if style == "ris":
        fields = [
            ("TY", "BOOK"),
            ("TI", title),
            *(("AU", a) for a in authors),
            ("VL", volume),
            ("N1", loc),
            ("UR", url),
        ]
        result = "\r\n".join(f"{key}  - {v}" for key, v in fields if v) + "\r\nER  -\r\n"
    elif style == "bibtex":
        fields = {
            "title": title,
            "author": " and ".join(authors),
            "volume": volume,
            "note": loc,
            "url": url,
        }

        def escape(value):
            return re.sub(r"([{}%&#_$])", r"\\\1", str(value).replace("\\", " "))

        result = (
            "@book{noorlib"
            + str(book_id)
            + ",\n"
            + ",\n".join(f"  {k} = {{{escape(v)}}}" for k, v in fields.items() if v)
            + "\n}"
        )
    elif style == "hawza":
        result = "، ".join(filter(None, [author, title, loc, url]))
    else:
        date = "(n.d.)" if style == "apa" else "n.d."
        parts = [author, date, title] if author and style == "apa" else [author, title, date]
        result = ". ".join(filter(None, [*parts, loc, url]))
    return json.dumps(
        {
            "citation": ref,
            "style": style,
            "formatted": result,
            "draft": True,
            "locatorsProvidedByUser": bool(loc),
            "missing": [k for k in ("author", "edition", "publisher", "year") if not ref.get(k)],
        },
        ensure_ascii=False,
    )
