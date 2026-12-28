"""«عرش الرحمان» — one MCP server for the Noor family of sites (stdio).

Currently serves:

* noorlib.ir  — کتابخانه دیجیتال نور (search / TOC / encrypted page decoding)
* hadith.inoor.ir — پایگاه جامع‌الاحادیث (350+ shi'a hadith sources)
* quran.inoor.ir — پایگاه جامع قرآنی (متن، ترجمه، تفسیر)
* wikinoor.ir — دانشنامه ویکی‌نور (کتاب‌شناسی/زندگی‌نامه)
* qamus.inoor.ir — لغت‌نامه قاموس نور
* noordoc.ir — پایگاه پایان‌نامه‌های علوم اسلامی و انسانی
* tarikh.inoor.ir — پایگاه جامع تاریخ
* sistani.org — Persian Q&A and rulings
* ganjoor.net — گنجور (شاعران، کتاب‌ها و متن شعر)

Compatible with the official ``mcp`` SDK 1.x AND 2.x:

* mcp 1.x: ``from mcp.server.fastmcp import FastMCP``
* mcp 2.x: ``from mcp.server.mcpserver import MCPServer`` (FastMCP renamed)

Both expose the same decorator/run API used here.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager, suppress

from .client import NoorlibClient
from .core import _TOOL_FUNCTIONS
from .core import _budget as _budget
from .core import _cap as _cap
from .core import _err as _err
from .ganjoor_client import GanjoorClient
from .hadith_client import HadithClient
from .noordoc_client import NoordocClient
from .protocol import profiles, register_tools
from .qamus_client import QamusClient
from .quran_client import QuranClient
from .sistani_client import SistaniClient
from .siteclient import SiteError as SiteError
from .tarikh_client import TarikhClient
from .tools import fiqh, ganjoor, hadith, noordoc, noorlib, qamus, quran, research, tarikh, wikinoor  # noqa: F401
from .tools.tarikh import _event_type as _event_type
from .wikinoor_client import WikinoorClient

try:  # ToolAnnotations exists in mcp 1.x and 2.x; degrade gracefully
    from mcp.types import ToolAnnotations

    _ann_kwargs = dict(readOnlyHint=True, openWorldHint=True, idempotentHint=True)
    _ann_fields = getattr(ToolAnnotations, "model_fields", {})
    if "destructiveHint" in _ann_fields or "destructive_hint" in _ann_fields:
        _ann_kwargs["destructiveHint"] = False
    _READ_ONLY: "ToolAnnotations | None" = ToolAnnotations(**_ann_kwargs)
except Exception:  # pragma: no cover - very old SDKs
    _READ_ONLY = None

logger = logging.getLogger("noorlib_mcp")


def _get_server_cls():
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore  # mcp 1.x

        return FastMCP
    except ImportError:
        pass
    try:
        from mcp.server.mcpserver import MCPServer  # type: ignore  # mcp 2.x

        return MCPServer
    except ImportError:
        pass
    print(
        "The 'mcp' package is required (pip install mcp). "
        "Neither mcp.server.fastmcp (v1) nor mcp.server.mcpserver (v2) "
        "could be imported.",
        file=sys.stderr,
    )
    raise SystemExit(2)


_Server = _get_server_cls()

_OPEN_CLIENTS: list = []


def _reg(client):
    """Track live clients so the lifespan hook can close them."""
    _OPEN_CLIENTS.append(client)
    return client


@asynccontextmanager
async def _lifespan(_server):
    """Close all httpx clients when the MCP server shuts down."""
    try:
        yield
    finally:
        for c in _OPEN_CLIENTS:
            with suppress(Exception):
                await c.close()
        for key, value in list(globals().items()):
            if any(value is client for client in _OPEN_CLIENTS):
                globals()[key] = None
        _OPEN_CLIENTS.clear()


def _build_server(profile="all"):
    kw = dict(
        instructions=(
            "Use research_search for discovery, verify_quote for bounded evidence, citation_export for draft references. عرش الرحمان — unified tools for the Noor family of sites: "
            "noorlib.ir (کتابخانه دیجیتال نور), hadith.inoor.ir "
            "(جامع‌الاحادیث), quran.inoor.ir (قرآن), wikinoor.ir (دانشنامه), "
            "qamus.inoor.ir (لغت‌نامه), noordoc.ir (پایان‌نامه‌ها), "
            "tarikh.inoor.ir (تاریخ), ganjoor.net (گنجور). "
            "noorlib: noorlib_search -> noorlib_book_info -> noorlib_book_toc -> "
            "noorlib_book_page, or noorlib_search_in_book for snippets. "
            "hadith: hadith_search -> hadith_by_id; hadith_sources lists books; "
            "hadith_related for similar narrations. "
            "quran: quran_search (exact=True برای تطبیق لفظی) -> "
            "quran_surah_text / quran_ayah_translations / "
            "quran_ayah_commentary / quran_ayah_hadiths. "
            "wikinoor: wikinoor_search -> wikinoor_page. "
            "qamus: qamus_search / qamus_autocomplete -> qamus_word. "
            "noordoc: noordoc_search -> noordoc_thesis / noordoc_thesis_pages. "
            "tarikh: tarikh_search / tarikh_event / tarikh_today. "
            "sistani.org: fatwa_search -> fatwa_get; risalah_get_issue for numbered Persian rulings. "
            "ganjoor: ganjoor_search یا ganjoor_poets -> ganjoor_category -> ganjoor_poem."
        ),
        lifespan=_lifespan,
    )
    if profile != "all":
        kw["instructions"] = (
            "عرش الرحمان — " + profile + " | فقط از ابزارهای فهرست‌شده استفاده کنید."
        )
    try:
        return _Server("arsh-alrahman", **kw)
    except TypeError:  # SDK without lifespan support
        kw.pop("lifespan", None)
        return _Server("arsh-alrahman", **kw)


_client: NoorlibClient | None = None
_hadith_client: HadithClient | None = None
_quran_client: QuranClient | None = None
_wikinoor_client: WikinoorClient | None = None
_qamus_client: QamusClient | None = None
_noordoc_client: NoordocClient | None = None
_tarikh_client: TarikhClient | None = None
_ganjoor_client: GanjoorClient | None = None
_sistani_client: SistaniClient | None = None


def _cl() -> NoorlibClient:
    global _client
    if _client is None:
        _client = _reg(NoorlibClient())
    return _client


def _hcl() -> HadithClient:
    global _hadith_client
    if _hadith_client is None:
        _hadith_client = _reg(HadithClient())
    return _hadith_client


def _qcl() -> QuranClient:
    global _quran_client
    if _quran_client is None:
        _quran_client = _reg(QuranClient())
    return _quran_client


def _wcl() -> WikinoorClient:
    global _wikinoor_client
    if _wikinoor_client is None:
        _wikinoor_client = _reg(WikinoorClient())
    return _wikinoor_client


def _mcl() -> QamusClient:
    global _qamus_client
    if _qamus_client is None:
        _qamus_client = _reg(QamusClient())
    return _qamus_client


def _dcl() -> NoordocClient:
    global _noordoc_client
    if _noordoc_client is None:
        _noordoc_client = _reg(NoordocClient())
    return _noordoc_client


def _tcl() -> TarikhClient:
    global _tarikh_client
    if _tarikh_client is None:
        _tarikh_client = _reg(TarikhClient())
    return _tarikh_client


def _gcl() -> GanjoorClient:
    global _ganjoor_client
    if _ganjoor_client is None:
        _ganjoor_client = _reg(GanjoorClient())
    return _ganjoor_client


def _scl() -> SistaniClient:
    global _sistani_client
    if _sistani_client is None:
        _sistani_client = _reg(SistaniClient())
    return _sistani_client


globals().update(_TOOL_FUNCTIONS)
mcp = _build_server()
register_tools(mcp, _TOOL_FUNCTIONS, _READ_ONLY, "all", "standard", False)


async def _run_stdio_with_wakeup() -> None:
    # On some Linux runtimes the SDK's threaded stdio reader can leave the
    # asyncio selector idle with a ready callback. Keep its wait bounded.
    async def wake_selector() -> None:
        while True:
            await asyncio.sleep(0.1)

    wakeup = asyncio.create_task(wake_selector())
    try:
        await mcp.run_stdio_async()
    finally:
        wakeup.cancel()
        with suppress(asyncio.CancelledError):
            await wakeup


def main() -> None:
    global mcp
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=profiles, default="all")
    parser.add_argument(
        "--output-mode", choices=("standard", "compact", "full"), default="standard"
    )
    parser.add_argument(
        "--cache", action="store_true", help="Cache public responses in process memory"
    )
    args = parser.parse_args()
    if args.profile != "all" or args.output_mode != "standard" or args.cache:
        mcp = _build_server(args.profile)
        register_tools(mcp, _TOOL_FUNCTIONS, _READ_ONLY, args.profile, args.output_mode, args.cache)
    level = os.environ.get("NOORLIB_MCP_LOG", "INFO").upper()
    logging.basicConfig(
        level=level,
        stream=sys.stderr,
        format="%(asctime)s noorlib-mcp %(levelname)s %(message)s",
    )
    if level == "DEBUG":
        httpx_logger = logging.getLogger("httpx")
        httpx_logger.setLevel(logging.DEBUG)
    if sys.platform == "linux" and hasattr(mcp, "run_stdio_async"):
        asyncio.run(_run_stdio_with_wakeup())
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    from .server import main as run_server

    run_server()
