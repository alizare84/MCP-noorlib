import json
import re
from typing import Annotated

from pydantic import Field

from ..core import _budget, _cap, _clip, _err, _pos, _positive_id, _required_text, _tool
from ..siteclient import SiteError
from ..textutil import (
    html_to_text,
    strip_em,
)


@_tool()
async def quran_search(
    text: str,
    source: str = "quran",
    page_number: Annotated[int, Field(ge=1)] = 1,
    page_size: Annotated[int, Field(ge=1, le=20)] = 10,
    exact: bool = False,
    root_only: bool = False,
) -> str:
    """جستجو در قرآن (quran.inoor.ir): متن عربی آیات یا ترجمه‌های فارسی.

    source='quran' searches the Arabic text; source='translation' searches
    150+ translations. By default root/stem/synonym expansion is ON —
    results may NOT contain the literal word. Set exact=True when the
    model must claim "the word X appears in verse Y".

    Args:
        text: عبارت جستجو (مثل «نور» یا «توحید»)
        source: quran | translation
        page_number: صفحه نتایج
        page_size: تعداد نتیجه (5-20)
        root_only: جست‌وجوی ریشه بدون گسترش مترادف‌ها
        exact: true = فقط تطبیق لفظی خود کلمه (بدون ریشه/مشتق/مترادف)
    """
    from .. import server

    if exact and root_only:
        return _err(ValueError("exact و root_only هم‌زمان مجاز نیستند"))
    if err := _required_text(text, "text"):
        return err
    page_number = _pos(page_number)
    page_size = _cap(page_size, 10, 20)
    try:
        data = await server._qcl().search(
            text,
            source=source,
            page_number=page_number,
            page_size=page_size,
            exact=exact,
            **({"root_only": True} if root_only else {}),
        )
    except SiteError as exc:
        return _err(exc)
    results = []
    for r in data.get("resultList") or []:
        results.append(
            {
                "surahId": r.get("surahId"),
                "surah": r.get("surahTitle"),
                "ayahNumber": r.get("ayahNumber"),
                "text": strip_em(r.get("text") or ""),
                "link": r.get("link"),
            }
        )
    return json.dumps(
        {
            "query": text,
            "source": source,
            "exact": exact,
            "rootOnly": root_only,
            "total": data.get("resultListTotalCount"),
            "returned": len(results),
            "results": results,
            "hint": "برای ترجمه/تفسیر/احادیث این آیه از quran_ayah_* با surahId+ayahNumber استفاده کنید",
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def quran_surahs() -> str:
    """فهرست ۱۱۴ سوره قرآن با شماره، نام و تعداد آیات.

    شمارهٔ سوره (`surahId`) را به quran_surah_text، و برای یک آیه به
    quran_ayah_translations / quran_ayah_commentary / quran_ayah_hadiths بدهید.
    """
    from .. import server

    try:
        rows = await server._qcl().surahs()
    except SiteError as exc:
        return _err(exc)
    return json.dumps(
        {
            "count": len(rows),
            "surahs": [
                {
                    "surahId": s.get("Id"),
                    "title": s.get("Title"),
                    "names": s.get("PopularNames"),
                    "ayahCount": s.get("AyahCount"),
                    "juz": s.get("JuzNumber"),
                }
                for s in rows
            ],
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def quran_surah_text(
    surah_id: Annotated[int, Field(ge=1, le=114)],
    orthography_id: int = 4,
    ayah_from: Annotated[int, Field(ge=1)] = 1,
    ayah_to: Annotated[int, Field(ge=1, le=286)] | None = None,
    max_chars: Annotated[int, Field(ge=0, le=30000)] = 20000,
) -> str:
    """متن آیات یک سوره قرآن با بازه‌ی دلخواه و سقف خروجی.

    متن آیات verbatim است؛ مدل نباید آن را بازنویسی کند. برای سوره‌های
    بزرگ (بقره، آل‌عمران...) بازه ayah_from/ayah_to بدهید.

    Args:
        surah_id: شماره سوره 1-114 (از quran_surahs)
        orthography_id: نوع خط؛ 4=عثمان طه (پیش‌فرض)، 2=ساده، 5=املایی، 7=مصحف ایران
        ayah_from: اولین آیه (1-based)
        ayah_to: آخرین آیه (None = تا آخر سوره)
        max_chars: سقف مجموع طول متن آیات (پیش‌فرض 20000)
    """
    from .. import server

    if not 1 <= _pos(surah_id, 0) <= 114:
        return _err(ValueError("surah_id باید بین ۱ و ۱۱۴ باشد"))
    ayah_from = _pos(ayah_from)
    if ayah_to is not None and int(ayah_to) < ayah_from:
        return _err(ValueError("ayah_to باید بزرگ‌تر یا مساوی ayah_from باشد"))
    max_chars = _budget(max_chars, 20000)
    try:
        rows = await server._qcl().surah_text(surah_id, orthography_id)
    except SiteError as exc:
        return _err(exc)
    if not rows:
        return _err(SiteError(f"no verses for surah {surah_id}"))
    upper = ayah_to if ayah_to is not None else 10**9
    verses, total_len, truncated = [], 0, False
    valid = {}
    skipped = 0
    for v in rows:
        num = v.get("AyahNum") if isinstance(v, dict) else None
        if not str(num).isdecimal() or len(str(num)) > 3 or not 1 <= int(num) <= 286:
            skipped += 1
            continue
        num = int(num)
        if not ayah_from <= num <= upper:
            continue
        if not isinstance(v.get("Text"), str) or not v["Text"].strip():
            skipped += 1
            continue
        if num in valid:
            if valid[num]["Text"] != v["Text"]:
                return _err(SiteError(f"conflicting ayah {surah_id}:{num}"))
            skipped += 1
            continue
        valid[num] = v
    for num, v in sorted(valid.items()):
        if num != ayah_from + len(verses):
            return _err(SiteError(f"missing ayah {surah_id}:{ayah_from + len(verses)}"))
        t = (v.get("Text") or "").strip()
        over = bool(max_chars and total_len + len(t) > max_chars)
        if over and verses:
            truncated = True
            break
        if over:
            # The first verse is longer than the whole budget: return it
            # clipped instead of reporting an empty range.
            t, truncated = _clip(t, max_chars)
        total_len += len(t)
        verses.append(
            {
                "ayahNum": num,
                "text": t,
                "juz": v.get("JuzNumber"),
                "page": v.get("PageNumber"),
                "hasProstration": v.get("HasProstration"),
            }
        )
        if over:
            break
    if not verses:
        return _err(
            SiteError(
                f"no verses in range {ayah_from}-{ayah_to if ayah_to else '?'} for surah {surah_id}"
            )
        )
    ref = f"{surah_id}:{verses[0]['ayahNum']}"
    if len(verses) > 1:
        ref += f"-{verses[-1]['ayahNum']}"
    return json.dumps(
        {
            "surahId": surah_id,
            "orthographyId": orthography_id,
            "ref": ref,
            "returnedAyahs": len(verses),
            "skippedRows": skipped,
            "incompleteRange": ayah_to is not None and verses[-1]["ayahNum"] < ayah_to,
            "truncated": truncated,
            "url": f"https://quran.inoor.ir/fa/surah/{surah_id}",
            "verses": verses,
            "hint": (
                "متن آیات عیناً از پایگاه برگردانده شده؛ ارجاع استاندارد فیلد ref است"
                if not truncated
                else "خروجی به سقف max_chars رسید؛ برای بقیه‌ی آیات از ayah_from/ayah_to استفاده کنید"
            ),
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def quran_ayah_translations(
    surah_id: Annotated[int, Field(ge=1, le=114)],
    ayah_number: Annotated[int, Field(ge=1, le=286)],
    page_size: Annotated[int, Field(ge=1, le=20)] = 10,
    page_number: Annotated[int, Field(ge=1)] = 1,
    book_ids: str = "",
    language_ids: str = "",
) -> str:
    """ترجمه‌های یک آیه قرآن از ده‌ها ترجمه (quran.inoor.ir).

    Args:
        surah_id: شماره سوره (1-114)
        ayah_number: شماره آیه داخل سوره
        page_size: چند ترجمه (پیش‌فرض 10)
        page_number: صفحه نتایج (برای دیدن ترجمه‌های بیشتر)
        book_ids: شناسه کتاب(های) ترجمه جدا شده با کاما برای انتخاب ترجمه خاص
        language_ids: شناسه زبان(ها) برای ترجمه‌های غیر فارسی
    """
    from .. import server

    if err := _positive_id(surah_id, "surah_id"):
        return err
    if err := _positive_id(ayah_number, "ayah_number"):
        return err
    page_number = _pos(page_number)
    page_size = _cap(page_size, 10, 20)
    try:
        data = await server._qcl().ayah_translations(
            surah_id,
            ayah_number,
            page_size=page_size,
            page_number=page_number,
            book_ids=book_ids,
            language_ids=language_ids,
        )
    except SiteError as exc:
        return _err(exc)
    rows = data.get("ResultSet1") or []
    return json.dumps(
        {
            "surahId": surah_id,
            "ayahNumber": ayah_number,
            "ref": f"{surah_id}:{ayah_number}",
            "total": rows[0].get("ResultCount") if rows else 0,
            "page": page_number,
            "translations": [
                {
                    "text": strip_em(r.get("Text") or ""),
                    "book": r.get("BookTitle"),
                    "author": r.get("AuthorFullName"),
                    "noorlibId": r.get("NoorlibId"),
                }
                for r in rows
            ],
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def quran_ayah_commentary(
    surah_id: Annotated[int, Field(ge=1, le=114)],
    ayah_number: Annotated[int, Field(ge=1, le=286)],
    page_size: Annotated[int, Field(ge=1, le=10)] = 5,
    page_number: Annotated[int, Field(ge=1)] = 1,
    book_ids: str = "",
    author_ids: str = "",
    max_chars: Annotated[int, Field(ge=0, le=30000)] = 6000,
) -> str:
    """تفاسیر یک آیه قرآن (المیزان، نور الثقلین، مجمع البیان...) — با فیلتر.

    Args:
        surah_id: شماره سوره (1-114)
        ayah_number: شماره آیه داخل سوره
        page_size: چند تفسیر (پیش‌فرض 5)
        page_number: صفحه نتایج
        book_ids: شناسه کتاب(های) تفسیر جدا شده با کاما برای انتخاب تفسیر خاص
        author_ids: شناسه مؤلف(ها) جدا شده با کاما
        max_chars: سقف طول هر متن تفسیر (پیش‌فرض 6000)
    """
    from .. import server

    if err := _positive_id(surah_id, "surah_id"):
        return err
    if err := _positive_id(ayah_number, "ayah_number"):
        return err
    page_number = _pos(page_number)
    page_size = _cap(page_size, 5, 10)
    max_chars = _budget(max_chars, 6000)
    try:
        data = await server._qcl().ayah_commentary(
            surah_id,
            ayah_number,
            page_size=page_size,
            page_number=page_number,
            book_ids=book_ids,
            author_ids=author_ids,
        )
    except SiteError as exc:
        return _err(exc)
    rows = data.get("ResultSet1") or []
    commentaries = []
    for r in rows:
        t, tclip = _clip(strip_em(r.get("Text") or ""), max_chars)
        item: dict = {
            "bookId": r.get("BookId"),
            "book": r.get("BookTitle") or r.get("BookName"),
            "text": t,
        }
        if tclip:
            item["truncated"] = True
        commentaries.append(item)
    return json.dumps(
        {
            "surahId": surah_id,
            "ayahNumber": ayah_number,
            "ref": f"{surah_id}:{ayah_number}",
            "commentaries": commentaries,
            "hint": "برای انتخاب یک تفسیر خاص book_ids همان کتاب را بفرستید؛ شناسه‌ها را می‌توانید از ویکی‌نور (wikinoor_page، فیلد کد کتابخانه) بگیرید",
        },
        ensure_ascii=False,
        indent=1,
    )


@_tool()
async def quran_ayah_hadiths(
    surah_id: Annotated[int, Field(ge=1, le=114)],
    ayah_number: Annotated[int, Field(ge=1, le=286)],
    page_size: Annotated[int, Field(ge=1, le=10)] = 5,
    page_number: Annotated[int, Field(ge=1)] = 1,
    book_ids: str = "",
    max_chars: Annotated[int, Field(ge=0, le=30000)] = 6000,
) -> str:
    """احادیث مرتبط با یک آیه قرآن (روایت‌های تفسیری از منابع حدیثی).

    Each item is a group of narrations; hadithId inside the text links to
    hadith.inoor.ir (use hadith_by_id for the full hadith).

    Args:
        surah_id: شماره سوره (1-114)
        ayah_number: شماره آیه داخل سوره
        page_size: چند گروه حدیث (پیش‌فرض 5)
        page_number: صفحه نتایج
        book_ids: شناسه منبع(های) حدیثی جدا شده با کاما
        max_chars: سقف طول هر گروه متن (پیش‌فرض 6000)
    """
    from .. import server

    if err := _positive_id(surah_id, "surah_id"):
        return err
    if err := _positive_id(ayah_number, "ayah_number"):
        return err
    page_number = _pos(page_number)
    page_size = _cap(page_size, 5, 10)
    max_chars = _budget(max_chars, 6000)
    try:
        data = await server._qcl().ayah_hadiths(
            surah_id,
            ayah_number,
            page_size=page_size,
            page_number=page_number,
            book_ids=book_ids,
        )
    except SiteError as exc:
        return _err(exc)
    rows = data.get("ResultSet1") or []
    out = []
    for r in rows:
        raw = r.get("Text") or ""
        ids = re.findall(r'hadithId="(\d+)"', raw)
        plain = html_to_text(raw)
        plain, tclip = _clip(plain, max_chars)
        item: dict = {"id": r.get("Id"), "text": plain, "hadithIds": ids}
        if tclip:
            item["truncated"] = True
        out.append(item)
    return json.dumps(
        {
            "surahId": surah_id,
            "ayahNumber": ayah_number,
            "ref": f"{surah_id}:{ayah_number}",
            "hadithGroups": out,
            "hint": "hadithIds را به hadith_by_id بدهید تا متن کامل و سند حدیث را بگیرید",
        },
        ensure_ascii=False,
        indent=1,
    )
