"""HTTP transport, SSRF/size guards, retry helper, and ISBN validation utilities."""

import json
import logging
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional

logger = logging.getLogger("smte.isbn")

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
_SSL_CONTEXT = ssl.create_default_context()
_MAX_HTTP_BYTES = 2_000_000
_SAFE_PROVIDER_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block HTTP 30x redirects to prevent SSRF to loopback/LAN endpoints."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(
            req.full_url, code, f"HTTP redirect blocked ({code})", headers, fp
        )


_ORIG_URLOPEN = urllib.request.urlopen
_NO_REDIRECT_OPENER = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=_SSL_CONTEXT),
    _NoRedirectHandler(),
)


def _open_url(req: urllib.request.Request, timeout: float) -> Any:
    if urllib.request.urlopen is not _ORIG_URLOPEN:
        return urllib.request.urlopen(req, timeout=timeout, context=_SSL_CONTEXT)
    return _NO_REDIRECT_OPENER.open(req, timeout=timeout)


def _read_capped(resp: Any, max_bytes: int = _MAX_HTTP_BYTES) -> bytes:
    try:
        raw = resp.read(max_bytes + 1)
    except TypeError:
        raw = resp.read()
    if len(raw) > max_bytes:
        raise ValueError(f"HTTP response exceeds {max_bytes} byte limit")
    return raw


def _validate_provider_id(raw_id: Any) -> Optional[str]:
    if raw_id is None:
        return None
    s = str(raw_id).strip()
    if not s or not _SAFE_PROVIDER_ID_RE.fullmatch(s):
        return None
    return urllib.parse.quote(s, safe="")


def normalize_isbn(raw: str) -> str:
    """Strip whitespace and hyphens from raw ISBN and convert to uppercase."""
    return "".join(raw.split()).replace("-", "").upper() if raw else ""


def is_valid_isbn(isbn: str) -> bool:
    """Validate whether normalized ISBN is a valid 10 or 13-character ASCII string."""
    if not isbn or not isbn.isascii():
        return False
    if len(isbn) == 13:
        return isbn.isdigit()
    return len(isbn) == 10 and isbn[:-1].isdigit() and (isbn[-1].isdigit() or isbn[-1] == "X")


def is_arabic_isbn(raw: str) -> bool:
    """Validate that raw ISBN contains only Arabic digits and optional ISBN-10 check digit."""
    if not raw or not raw.strip():
        return False
    clean = "".join(raw.split()).replace("-", "")
    if not clean:
        return False
    if all(c in "0123456789" for c in clean):
        return True
    return len(clean) == 10 and all(c in "0123456789" for c in clean[:9]) and clean[9] in "Xx"


def _http_get_text(url: str, timeout: float = 5.0, extra_headers: Optional[dict] = None) -> str:
    """Fetch decoded response body from URL with standard User-Agent and SSL context."""
    headers = {"User-Agent": USER_AGENT}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    t0 = time.monotonic()
    try:
        with _open_url(req, timeout=timeout) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            body = _read_capped(resp).decode(charset, errors="replace")
    except Exception as exc:
        logger.warning(
            "http GET %s failed after %.2fs (timeout=%.1fs): %s: %s",
            url, time.monotonic() - t0, timeout, type(exc).__name__, exc,
        )
        raise
    logger.debug(
        "http GET %s -> %s in %.2fs",
        url, getattr(resp, "status", "?"), time.monotonic() - t0,
    )
    return body


def _fetch_with_retry(
    fetch_fn: Any,
    label: str,
    url: str,
    timeout: float,
    extra_headers: dict,
    failure_result: Any = None,
) -> Any:
    """Call fetch_fn(url, timeout=..., extra_headers=...) with one 0.5s retry on failure."""
    for attempt in range(2):
        try:
            result = fetch_fn(url, timeout=timeout, extra_headers=extra_headers)
            if result is not failure_result:
                return result
            if attempt == 0:
                logger.warning("%s %s failed (attempt 1) — retrying in 0.5s", label, url)
                time.sleep(0.5)
            else:
                logger.warning("%s %s failed (attempt 2)", label, url)
        except Exception as exc:
            if attempt == 0:
                logger.warning(
                    "%s %s failed (attempt 1): %s: %s — retrying in 0.5s",
                    label, url, type(exc).__name__, exc,
                )
                time.sleep(0.5)
            else:
                logger.warning(
                    "%s %s failed (attempt 2): %s: %s",
                    label, url, type(exc).__name__, exc,
                )
    return failure_result


def _fetch_json(url: str, timeout: float = 5.0, extra_headers: Optional[dict] = None) -> dict:
    """Fetch JSON from URL with User-Agent header and default SSL context."""
    return json.loads(_http_get_text(url, timeout=timeout, extra_headers=extra_headers))


def _fetch_text(url: str, timeout: float = 5.0, extra_headers: Optional[dict] = None) -> Optional[str]:
    """Fetch HTML/text from URL with standard User-Agent; returns decoded body or None."""
    try:
        return _http_get_text(url, timeout=timeout, extra_headers=extra_headers)
    except Exception:
        return None
