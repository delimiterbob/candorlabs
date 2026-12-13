"""What both live adapters share: key checks, sanitised failure records and transport errors (MI-02)."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx2

from candorlabs.errors import CapabilityError
from candorlabs.providers.base import Billing, ProviderError, timeout_error

REDACTED = "[redacted]"
MAX_DETAIL_CHARS = 500
_SECRET = re.compile(r"(?i)\bbearer\s+\S+|\bsk-[A-Za-z0-9_-]{4,}")
_NEVER_SENT = (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout, httpx2.UnsupportedProtocol)


def require_key(key: str, name: str) -> str:
    """Fail before anything is sent if the credential is absent or malformed. Never echo it."""
    if not key or key != key.strip() or not key.isascii() or not key.isprintable():
        raise CapabilityError(f"{name} is missing or malformed")
    return key


def redact(text: str, key: str) -> str:
    """Remove the key in use and anything else that looks like a credential."""
    return _SECRET.sub(REDACTED, text.replace(key, REDACTED))


def detail(key: str, **facts: Any) -> str:
    """A short JSON record of a failure. Only named facts are kept, never headers or whole bodies."""
    kept = {
        name: redact(value, key)[:MAX_DETAIL_CHARS] if isinstance(value, str) else value
        for name, value in facts.items()
        if isinstance(value, str | int | bool)
    }
    return json.dumps(kept, sort_keys=True, ensure_ascii=False)


def raw_record(reply: dict[str, Any], key: str) -> str:
    """The stored copy of a reply. The key cannot normally be in one, so this is a second barrier."""
    return json.dumps(reply, sort_keys=True, ensure_ascii=False).replace(key, REDACTED)


def retry_after(headers: Mapping[str, str]) -> int | None:
    """Seconds to wait, from either form of the Retry-After header. Rounded up, never negative."""
    value = headers.get("retry-after")
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except ValueError:
            return None
        seconds = (when.replace(tzinfo=when.tzinfo or UTC) - datetime.now(UTC)).total_seconds()
    return max(0, math.ceil(seconds)) if math.isfinite(seconds) else None


def transport_error(error: BaseException | None, key: str) -> ProviderError:
    """Classify a failure without an HTTP reply. If the request left this machine, it may be billed."""
    record = detail(key, type=type(error).__name__)
    if isinstance(error, _NEVER_SENT):
        return ProviderError("CONNECTION_ERROR", retryable=True, billing=Billing.NOT_BILLED, detail=record)
    if isinstance(error, httpx2.TimeoutException):
        return timeout_error(record)
    return ProviderError("CONNECTION_ERROR", retryable=True, billing=Billing.AMBIGUOUS, detail=record)


def malformed_reply(status: int, key: str, why: str) -> ProviderError:
    """A success status with a body that does not follow the documented format."""
    return ProviderError(
        "MALFORMED_REPLY",
        retryable=False,
        billing=Billing.AMBIGUOUS,
        http_status=status,
        detail=detail(key, problem=why),
    )
