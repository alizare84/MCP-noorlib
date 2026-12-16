"""Probe public, read-only upstream endpoints with the production clients."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from noorlib_mcp.client import NoorlibClient
from noorlib_mcp.ganjoor_client import GanjoorClient
from noorlib_mcp.hadith_client import HadithClient
from noorlib_mcp.quran_client import QuranClient
from noorlib_mcp.siteclient import SiteClient
from noorlib_mcp.wikinoor_client import WikinoorClient

Client = TypeVar("Client", bound=SiteClient)

# Allow the production retry budget for probes that make multiple requests.
PROBE_TIMEOUT = 240


async def check(
    client_type: type[Client],
    request: Callable[[Client], Awaitable[object]],
    expected: type,
    *,
    route: str = "",
) -> bool:
    name = f"{client_type.name}/{route}" if route else client_type.name
    try:
        client = client_type()
        try:
            result = await asyncio.wait_for(request(client), timeout=PROBE_TIMEOUT)
            if not isinstance(result, expected) or not result:
                raise ValueError(f"expected a non-empty {expected.__name__}")
        finally:
            await client.close()
    except TimeoutError:
        print(f"FAIL {name}: probe exceeded {PROBE_TIMEOUT}s")
        return False
    except Exception as exc:
        print(f"FAIL {name}: {type(exc).__name__}: {exc}")
        return False

    print(f"OK {name}")
    return True


async def noorlib_search(client: NoorlibClient) -> list:
    books = await client.search("نهج البلاغه", page_size=5)
    return books.get("resultList") or []


async def noorlib_snippets(client: NoorlibClient) -> str:
    pages = await client.search_in_book(3542, "الله", page_size=5)
    for row in pages.get("resultList") or []:
        text = ((row.get("snippet") or {}).get("text") or "").strip()
        if text:
            return text
    return ""


async def hadith_search_and_text(client: HadithClient) -> str:
    search = await client.search("الله", page_size=5)
    rows = search.get("resultList") or []
    if not rows or not rows[0].get("hadithId"):
        raise ValueError("Hadith search returned no usable ID")
    records = await client.hadith_by_id([rows[0]["hadithId"]])
    return (records[0].get("text") or "").strip() if records else ""


async def main() -> int:
    results = await asyncio.gather(
        check(NoorlibClient, noorlib_search, list, route="search"),
        check(NoorlibClient, noorlib_snippets, str, route="snippets"),
        check(HadithClient, hadith_search_and_text, str),
        check(GanjoorClient, GanjoorClient.poets, list),
        check(QuranClient, QuranClient.surahs, list),
        check(WikinoorClient, WikinoorClient.statistics, dict),
    )
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
