"""Shared tool registration, validation and error envelopes."""

import functools
import inspect
import json
import logging

from .siteclient import SiteError

logger = logging.getLogger("noorlib_mcp")
_TOOL_FUNCTIONS = {}


def _tool():
    def decorate(fn):
        fn.__doc__ = inspect.cleandoc(fn.__doc__ or "")

        @functools.wraps(fn)
        async def safe(*args, **kwargs):
            try:
                return await fn(*args, **kwargs)
            except (ValueError, SiteError) as exc:
                return _err(exc)
            except Exception as exc:
                logger.exception("tool %s failed", fn.__name__)
                return _err(exc)

        _TOOL_FUNCTIONS[fn.__name__] = safe
        return safe

    return decorate


def _clip(value: str, limit: int) -> tuple[str, bool]:
    """Truncate long text to `limit` chars; returns (text, truncated)."""
    if limit and len(value) > limit:
        return value[:limit] + " …", True
    return value, False


def _pos(value: int, default: int = 1) -> int:
    """Page numbers and ids are 1-based. Invalid values fall back to `default`."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number >= 1 else default


def _nonneg(value: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return number if number >= 0 else 0


def _cap(value: int, default: int, high: int) -> int:
    """Keep list sizes inside a range an LLM context can hold."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    if number < 1:
        return default
    return min(number, high)


def _budget(value: int, default: int, high: int = 30000) -> int:
    """0 keeps the documented unlimited sentinel; positive values are bounded."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    if number <= 0:
        return 0
    return min(number, high)


def _required_text(value: str, label: str) -> str | None:
    if not str(value or "").strip():
        return _err(ValueError(f"{label} خالی است"))
    return None


def _positive_id(value: int, label: str) -> str | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return _err(ValueError(f"{label} نامعتبر است"))
    if number < 1:
        return _err(ValueError(f"{label} باید بزرگ‌تر از صفر باشد"))
    return None


def _err(exc: Exception) -> str:
    message = str(exc)
    transient = any(t in message for t in ("HTTP 429", "HTTP 5", "network error", "transient API"))
    code = (
        "INVALID_ARGUMENT"
        if isinstance(exc, ValueError)
        else "UPSTREAM"
        if isinstance(exc, SiteError)
        else "INTERNAL"
    )
    return json.dumps({"error": message, "code": code, "retryable": transient}, ensure_ascii=False)
