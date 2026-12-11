"""Exercise the official office page layouts through the MCP tools."""

import json

import httpx
import pytest

from noorlib_mcp import server
from noorlib_mcp.sistani_client import SistaniClient


@pytest.mark.asyncio
async def test_sistani_tools_preserve_source_text_and_identifiers(monkeypatch):
    pages = {
        "/persian/qa/": '<a href="/persian/qa/0893/">خمس</a>',
        "/persian/qa/0893/": """
            <div class="one-qa">
              <a href="/persian/qa/12380/" class="fl qa-num">۱</a>
              <span id="q12380"><span>پرسش</span>: پرسش نمونه
              <div><span>پاسخ</span>: عبارت نمونه با احتیاط واجب.</div>
              <span class="disn">sistani.org/12380</span></span>
            </div>
        """,
        "/persian/book/26575/5505/": """
            <h1 class="header-title">دفتر</h1>
            <h1 class="c">تقلید</h1>
            <div class="baz book-text">
                <b>مسأله ۹.</b> متن مسئلهٔ دیگر<br>
                <b>مسأله ۱۰.</b> متن مسئله با احتیاط واجب.[1]
            </div>
            <div class="baz book-footnote">1. متن یادداشت.</div>
            <div>پیوندهای سایت</div>
        """,
    }
    client = SistaniClient()
    await client.close()
    client.throttle = 0

    def respond(request):
        return httpx.Response(200, text=pages[request.url.path])

    async with httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(respond)
    ) as transport:
        client._client = transport
        monkeypatch.setattr(server, "_scl", lambda: client)
        topics = json.loads(await server.fatwa_search("خمس"))["topics"]
        answer = json.loads(await server.fatwa_get(topics[0]["topicId"], 12380))["answers"][0]
        issue = json.loads(await server.risalah_get_issue(26575, 5505, 10))

    assert topics[0]["topicId"] == "0893"
    assert answer["url"] == "https://www.sistani.org/persian/qa/12380/"
    assert answer["answer"] == "عبارت نمونه با احتیاط واجب."
    assert issue["section"] == "تقلید"
    assert issue["text"] == "متن مسئله با احتیاط واجب.[1]"
    assert issue["sectionFootnotes"] == "1. متن یادداشت."
