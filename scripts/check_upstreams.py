"""Probe three public, read-only upstream endpoints with the production clients."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from noorlib_mcp.ganjoor_client import GanjoorClient
from noorlib_mcp.quran_client import QuranClient
from noorlib_mcp.siteclient import SiteClient
from noorlib_mcp.wikinoor_client import WikinoorClient

Client = TypeVar("Client", bound=SiteClient)


async def check(
    client_type: type[Client], request: Callable[[Client], Awaitable[object]], expected: type
) -> bool:
    try:
        client = client_type()
        try:
            result = await asyncio.wait_for(request(client), timeout=15)
            if not isinstance(result, expected) or not result:
                raise ValueError(f"expected a non-empty {expected.__name__}")
        finally:
            await client.close()
    except Exception as exc:
        print(f"FAIL {client_type.name}: {type(exc).__name__}: {exc}")
        return False

    print(f"OK {client_type.name}")
    return True


async def main() -> int:
    results = await asyncio.gather(
        check(GanjoorClient, GanjoorClient.poets, list),
        check(QuranClient, QuranClient.surahs, list),
        check(WikinoorClient, WikinoorClient.statistics, dict),
    )
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
