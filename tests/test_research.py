import json
from unittest.mock import AsyncMock

import pytest

from noorlib_mcp import server
from noorlib_mcp.protocol import register_tools
from noorlib_mcp.tools.research import evidence

pytestmark = pytest.mark.asyncio


async def test_invalid_verse_and_duplicate(monkeypatch):
    client = AsyncMock()
    monkeypatch.setattr(server, "_qcl", lambda: client)
    row = {"AyahNum": "5", "Text": "الف"}
    client.surah_text.return_value = [{}, row, row, {"AyahNum": 4, "Text": "ب"}]
    data = json.loads(await server.quran_surah_text(2, ayah_from=5, ayah_to=5))
    assert (data["ref"], data["returnedAyahs"], data["skippedRows"]) == ("2:5", 1, 2)
    for bad in [{"AyahNum": 7, "Text": "ج"}, dict(row, Text="ج")]:
        client.surah_text.return_value = [row, bad]
        assert "error" in json.loads(await server.quran_surah_text(2, ayah_from=5))


async def test_multi(monkeypatch):
    monkeypatch.setattr(
        server,
        "quran_search",
        AsyncMock(return_value='{"results":[{"text":"کتاب"},{"text":"قلم"}]}'),
    )
    monkeypatch.setattr(server, "hadith_search", AsyncMock(return_value='{"error":"offline"}'))
    d = json.loads(await server.research_search("کتاب", ["quran", "hadith"], mode="exact"))
    assert d["sources"]["hadith"]["errors"]
    assert d["sources"]["quran"]["results"] == [{"text": "کتاب"}]
    assert "error" in json.loads(await server.research_search("کتاب", ["hadith"]))


async def test_range(monkeypatch):
    async def page(book_id, n, vol, section, **kwargs):
        return json.dumps(
            dict(bookId=book_id, pageNumber=n, volumeNumber=vol, sectionNumber=section, text="الفب")
        )

    fake = AsyncMock(side_effect=page)
    monkeypatch.setattr(server, "noorlib_book_page", fake)
    d = json.loads(await server.noorlib_read_range(1, 2, 7, 3, 4, 6))
    assert [p["text"] for p in d["pages"]] == ["الفب", "ال"]
    assert d["pages"][0]["citation"]["section"] == 4 and d["resumePage"] == 3
    assert "error" in json.loads(await server.noorlib_read_range(1, 1, 11))
    assert fake.await_count == 2


async def test_matching(monkeypatch):
    fake = AsyncMock(return_value='{"results":[{"pageNumber":4,"text":"در كِتاب نور"}]}')
    monkeypatch.setattr(server, "noorlib_search_in_book", fake)
    d = json.loads(await server.verify_quote("کتاب", 2))
    assert d["matches"][0]["match"] == "كِتاب"
    assert d["matches"][0]["citation"]["page"] == 4
    assert d["scope"] == "snippets"
    assert evidence("کتابخانه", "کتابخاته", "fuzzy")
    assert not evidence("كِتاب", "کتاب", "exact")


@pytest.mark.parametrize("style", ["hawza", "apa", "chicago", "bibtex", "ris"])
async def test_citation(monkeypatch, style):
    fake = AsyncMock(
        return_value='{"bookId":1,"title":"نور","creators":[{"name":"الف","role":"نویسنده"},{"name":"ب","role":"مترجم"}],"url":"https://noorlib.ir/book/1"}'
    )
    monkeypatch.setattr(server, "noorlib_book_info", fake)
    data = json.loads(await server.citation_export(1, style))
    assert "نور" in data["formatted"] and "الف" in data["formatted"]
    assert data["citation"]["author"] == "الف" and "edition" in data["missing"]


async def test_profile_cache(monkeypatch):
    m = server._build_server("quran")
    register_tools(m, server._TOOL_FUNCTIONS, server._READ_ONLY, "quran", "compact", True)
    tools = await m.list_tools()
    assert len(tools) == 6 and all(t.name.startswith("quran_") for t in tools)
    item = next(t for t in tools if t.name == "quran_surah_text")
    props = item.model_dump(by_alias=True)["inputSchema"]["properties"]
    assert "refresh" in props and props["surah_id"]["maximum"] == 114
    c = AsyncMock()
    c.surah_text.return_value = [{"AyahNum": 1, "Text": "الف"}]
    monkeypatch.setattr(server, "_qcl", lambda: c)
    for refresh in (False, False, True):
        r = await m.call_tool(item.name, {"surah_id": 1, "refresh": refresh})
        text = (r if isinstance(r, list) else r.content)[0].text
        assert "\n" not in text and json.loads(text)["citation"]["ref"] == "1:1"
    assert c.surah_text.await_count == 2


async def test_page_metadata_mismatch(monkeypatch):
    client = AsyncMock()
    client.book_page.return_value = {"html": "unused", "pageNumber": 5}
    monkeypatch.setattr(server, "_cl", lambda: client)
    result = json.loads(await server.noorlib_book_page(12, 6))
    assert result["code"] == "UPSTREAM"


async def test_root(monkeypatch):
    from noorlib_mcp.quran_client import QuranClient

    client = QuranClient()
    get = AsyncMock(return_value={"data": {}})
    monkeypatch.setattr(client, "get", get)
    try:
        await client.search("علم", root_only=True)
        params = get.await_args.kwargs["params"]
        assert params["root"] == "true" and params["stem"] == params["synonym"] == "false"
    finally:
        await client.close()


async def test_scoring():
    import runpy
    from pathlib import Path

    script = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/evaluate_research.py")
    )
    cases = list(script["cases"]())
    assert len({c["id"] for c in cases}) == 100
    assert all(c["tool"] in server._TOOL_FUNCTIONS for c in cases if c["tool"])
    records = [
        {"id": "case-081", "calls": ["quran_surah_text"], "ref": "2:1"},
        {"id": "case-091", "calls": [], "no_result": True},
    ]
    summary = script["score"](records)
    assert summary["metrics"]["reference"] == {"mean": 1, "n": 1}
    assert summary["metrics"]["top5"]["n"] == 0
    with pytest.raises(ValueError):
        script["score"](records * 2)
