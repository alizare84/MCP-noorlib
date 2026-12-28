"""MCP transport policy. Direct Python calls keep their original JSON text API."""

import functools
import inspect
import json
import time
from collections import OrderedDict
from datetime import datetime, timezone

from mcp.types import CallToolResult, TextContent

profiles = {
    "all": (),
    "fiqh": ("fatwa_", "risalah_"),
    "quran": ("quran_",),
    "hadith": ("hadith_",),
    "research": ("research_", "verify_", "noorlib_", "citation_"),
    "library": ("noorlib_", "verify_", "citation_"),
}
TTL = {
    "quran_surahs": 2592000,
    "quran_surah_text": 2592000,
    "hadith_sources": 604800,
    "ganjoor_poets": 604800,
    "qamus_dictionaries": 604800,
    "fatwa_search": 3600,
    "fatwa_get": 3600,
    "risalah_get_issue": 3600,
}


def citation(name, data):
    site = name.split("_")[0]
    if site in ("fatwa", "risalah"):
        site = "sistani"
    return {
        "source": site,
        "title": data.get("title") or data.get("book"),
        "author": data.get("author") or data.get("marja") or data.get("poet"),
        "volume": data.get("volumeNumber", data.get("vol")),
        "section": data.get("sectionNumber", data.get("sectionId")),
        "page": data.get("pageNumber", data.get("page") if site == "hadith" else None),
        "edition": None,
        "url": data.get("url"),
        **{
            k: data[k]
            for k in ("ref", "bookId", "hadithId", "poemId", "thesisId", "issueNumber")
            if k in data
        },
    }


def endpoint(fn, mode, cache):
    name = fn.__name__
    ttl = TTL.get(
        name,
        900
        if name.endswith("_search") and name not in ("research_search", "noorlib_search")
        else 0,
    )
    sig = inspect.signature(fn)
    cached = cache is not None and ttl

    @functools.wraps(fn)
    async def invoke(*args, **kwargs):
        refresh = kwargs.pop("refresh", False)
        if cached:
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            key = (name, json.dumps(bound.arguments, sort_keys=True))
            if refresh:
                cache.pop(key, None)
            if key in cache and cache[key][0] > time.monotonic():
                cache.move_to_end(key)
                return cache[key][1]
        data = json.loads(await fn(*args, **kwargs))
        if isinstance(data, dict):
            if "error" in data:
                return CallToolResult(
                    content=[TextContent(type="text", text=json.dumps(data, ensure_ascii=False))],
                    isError=True,
                )
            if name not in (
                "research_search",
                "verify_quote",
                "citation_export",
                "noorlib_read_range",
            ) and any(k in data for k in ("url", "ref", "text")):
                data.setdefault("citation", citation(name, data))
            if name == "fatwa_get":
                for answer in data.get("answers", []):
                    answer["citation"] = citation(name, dict(answer, marja=data.get("marja")))
            if mode == "compact" and not data.get("truncated") and "validation" not in data:
                data.pop("hint", None)
            if mode == "full":
                data["tool"] = name
            if cached or mode == "full":
                data["retrievedAt"] = datetime.now(timezone.utc).isoformat()
        result = json.dumps(
            data,
            ensure_ascii=False,
            **({"separators": (",", ":")} if mode == "compact" else {"indent": 1}),
        )
        if cached and len(result) < 100000 and len(key[1]) < 2048:
            cache[key] = (time.monotonic() + ttl, result)
            if len(cache) > 128:
                cache.popitem(last=False)
        return result

    params = list(sig.parameters.values())
    if cached:
        params.append(
            inspect.Parameter(
                "refresh", inspect.Parameter.KEYWORD_ONLY, annotation=bool, default=False
            )
        )
    invoke.__signature__ = sig.replace(parameters=params)
    if mode == "compact":
        invoke.__doc__ = fn.__doc__.split("\n\n")[0]
    return invoke


def register_tools(mcp, functions, annotations, profile, mode, cache_enabled):
    cache = OrderedDict() if cache_enabled else None
    kw = {"annotations": annotations}
    if "structured_output" in inspect.signature(mcp.tool).parameters:
        kw["structured_output"] = False
    for name, fn in functions.items():
        if profile == "all" or name.startswith(profiles[profile]):
            mcp.tool(**kw)(endpoint(fn, mode, cache))
