"""Remote ISBN metadata providers: NLT Primo VE, SE-ED BFF, Open Library, Chulabook, and Nain Book."""

import logging
import time
import urllib.parse
import urllib.request
from typing import Dict, Optional

from core.library.services.isbn_http import (
    USER_AGENT,
    _MAX_HTTP_BYTES,
    _NO_REDIRECT_OPENER,
    _NoRedirectHandler,
    _ORIG_URLOPEN,
    _SAFE_PROVIDER_ID_RE,
    _SSL_CONTEXT,
    _fetch_json,
    _fetch_text,
    _fetch_with_retry,
    _http_get_text,
    _open_url,
    _read_capped,
    _validate_provider_id,
    is_arabic_isbn,
    is_valid_isbn,
    normalize_isbn,
)
from core.library.services.isbn_parsers import (
    NAIIN_ITEMS_RE,
    NAIIN_LD_RE,
    UNKNOWN_PUBS,
    _clean_primo_field,
    _extract_primo_text,
    _match_seed_sku,
    _nain_ld_name,
    parse_chulabook_detail,
    parse_chulabook_products,
    parse_nain_product_ld,
    parse_nain_search_items,
    parse_nlt_primo_json,
    parse_openlibrary_json,
    parse_seed_product,
)
from core.library.services.primo_title_cleaner import compose_primo_title
from core.library.services.seed_detail_parser import (
    DISALLOWED_PREFIXES,
    _collect_label_tokens,
    _collect_lexical_texts,
    _collect_multi_label_tokens,
    _collect_single_label_token,
    _extract_seed_detail,
    _find_multi_text,
    _find_next_text,
    _find_single_text,
    _is_label,
)

logger = logging.getLogger("smte.isbn")

NLT_PRIMO_URL = "https://nlt.primo.exlibrisgroup.com/primaws/rest/pub/pnxs"
SEED_SEARCH_URL = "https://mp-api.se-ed.com/web-bff/search-product"
SEED_DETAIL_URL = "https://mp-api.se-ed.com/web-bff/physical-product"
OPENLIBRARY_URL = "https://openlibrary.org/api/books"
CHULABOOK_API = "https://api.chulabook.com"
CHULABOOK_HEADERS = {
    "Origin": "https://www.chulabook.com",
    "Referer": "https://www.chulabook.com/",
}
NAIIN_BASE = "https://www.naiin.com"
NAIIN_HEADERS = {
    "Referer": "https://www.naiin.com/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

__all__ = [
    "normalize_isbn",
    "is_valid_isbn",
    "is_arabic_isbn",
    "CHULABOOK_API",
    "CHULABOOK_HEADERS",
    "parse_chulabook_products",
    "parse_chulabook_detail",
    "_fetch_chulabook",
    "NAIIN_BASE",
    "NAIIN_HEADERS",
    "parse_nain_search_items",
    "parse_nain_product_ld",
    "_fetch_nain",
    "_fetch_text",
    "parse_nlt_primo_json",
    "parse_seed_product",
    "parse_openlibrary_json",
    "fetch_remote_providers",
    "_fetch_json",
    "_fetch_primo",
    "_fetch_seed",
    "_fetch_openlibrary",
    "_match_seed_sku",
    "_clean_primo_field",
    "_extract_primo_text",
    "_collect_lexical_texts",
    "_is_label",
    "_collect_single_label_token",
    "_collect_multi_label_tokens",
    "_collect_label_tokens",
    "_find_single_text",
    "_find_multi_text",
    "_find_next_text",
    "_extract_seed_detail",
    "DISALLOWED_PREFIXES",
    "UNKNOWN_PUBS",
]


def _fetch_chulabook(isbn: str, timeout: float) -> Optional[Dict[str, str]]:
    """Chulabook store API: exact-barcode search then product detail with one retry."""
    step = min(timeout, 5.0)

    def _get(url: str) -> Optional[dict]:
        return _fetch_with_retry(_fetch_json, "chulabook", url, step, CHULABOOK_HEADERS)

    try:
        q_isbn = urllib.parse.quote(str(isbn), safe="")
        data = _get(f"{CHULABOOK_API}/products?search={q_isbn}&limit=5")
        if not data:
            logger.debug("chulabook search for %s failed after retry, skip", isbn)
            return None
        rows = data.get("rows") or []
        logger.debug("chulabook search %s: %d row(s) returned", isbn, len(rows))
        pid = _validate_provider_id(parse_chulabook_products(data, isbn))
        if not pid:
            logger.debug("chulabook search %s: no exact/valid barcode match, skip", isbn)
            return None
        detail = _get(f"{CHULABOOK_API}/products/{pid}")
        if not detail:
            logger.debug("chulabook detail %s (id=%s) failed after retry, skip", isbn, pid)
            return None
        meta = parse_chulabook_detail(detail, isbn)
        logger.debug(
            "chulabook detail %s (id=%s) -> %s",
            isbn, pid, meta["title"] if meta else "unparseable",
        )
        return meta
    except Exception as exc:
        logger.warning("chulabook fetch %s error: %s: %s", isbn, type(exc).__name__, exc)
        return None


def _fetch_nain(isbn: str, timeout: float) -> Optional[Dict[str, str]]:
    """Nain Book (naiin.com) store: ISBN search on /search-result, then JSON-LD detail."""
    step = min(timeout, 5.0)

    def _get(url: str) -> Optional[str]:
        return _fetch_with_retry(_fetch_text, "nain GET", url, step, NAIIN_HEADERS)

    try:
        page = _get(f"{NAIIN_BASE}/search-result?title={urllib.parse.quote(isbn)}")
        if not page:
            logger.debug("nain search for %s failed after retry, skip", isbn)
            return None
        items = parse_nain_search_items(page)
        if not items:
            logger.debug("nain search %s: no product items in page, skip", isbn)
            return None
        candidates = items[:3]
        for it in candidates:
            pid = _validate_provider_id(it.get("ProductID"))
            if not pid:
                continue
            detail = _get(f"{NAIIN_BASE}/product/detail/{pid}")
            if not detail:
                logger.debug("nain detail %s (ProductID=%s) failed after retry, skip", isbn, pid)
                continue
            meta = parse_nain_product_ld(detail, isbn)
            if meta:
                if not meta["author"]:
                    meta["author"] = str(it.get("AuthorName") or "").strip()
                if not meta["publisher"]:
                    meta["publisher"] = str(it.get("PublisherName") or "").strip()
                logger.debug("nain detail %s (ProductID=%s) -> %s", isbn, pid, meta["title"])
                return meta
            logger.debug("nain detail %s (ProductID=%s): no exact ISBN in JSON-LD", isbn, pid)
        logger.debug(
            "nain search %s: %d candidate(s) checked, no exact ISBN match, skip",
            isbn, len(candidates),
        )
        return None
    except Exception as exc:
        logger.warning("nain fetch %s error: %s: %s", isbn, type(exc).__name__, exc)
        return None


def _fetch_primo(isbn: str, timeout: float) -> Optional[Dict[str, str]]:
    try:
        q_isbn = urllib.parse.quote(str(isbn), safe="")
        url = f"{NLT_PRIMO_URL}?vid=66NLT_INST:66NLT&q=isbn,exact,{q_isbn}&offset=0&limit=1&lang=th"
        data = _fetch_json(url, timeout)
        meta = parse_nlt_primo_json(data, isbn)
        if not meta:
            logger.debug("NLT Primo %s: response had no usable docs/title", isbn)
        return meta
    except Exception as exc:
        logger.warning("NLT Primo %s error: %s: %s", isbn, type(exc).__name__, exc)
        return None


def _fetch_seed_detail(prod_id: str, timeout: float) -> Optional[dict]:
    try:
        safe_id = _validate_provider_id(prod_id)
        return _fetch_json(f"{SEED_DETAIL_URL}/{safe_id}", timeout) if safe_id else None
    except Exception:
        return None


def _fetch_seed(isbn: str, timeout: float) -> Optional[Dict[str, str]]:
    try:
        q_isbn = urllib.parse.quote(str(isbn), safe="")
        s_data = _fetch_json(
            f"{SEED_SEARCH_URL}?filter.keyword={q_isbn}&option.limit=1&option.skip=0",
            timeout,
        )
        prods = s_data.get("products") or []
        if not prods or not isinstance(prods[0], dict):
            logger.debug("SE-ED %s: no product in search response", isbn)
            return None
        pp = (prods[0].get("physicalProduct") or {}).get("physicalProduct") or {}
        d_data = _fetch_seed_detail(prods[0].get("id") or pp.get("id"), timeout)
        meta = parse_seed_product(s_data, d_data, isbn)
        if not meta:
            logger.debug("SE-ED %s: sku/title mismatch after detail fetch", isbn)
        return meta
    except Exception as exc:
        logger.warning("SE-ED %s error: %s: %s", isbn, type(exc).__name__, exc)
        return None


def _fetch_openlibrary(isbn: str, timeout: float) -> Optional[Dict[str, str]]:
    try:
        q_isbn = urllib.parse.quote(str(isbn), safe="")
        url = f"{OPENLIBRARY_URL}?bibkeys=ISBN:{q_isbn}&format=json&jscmd=data"
        data = _fetch_json(url, timeout)
        meta = parse_openlibrary_json(data, isbn)
        if not meta:
            logger.debug("Open Library %s: no book record in response", isbn)
        return meta
    except Exception as exc:
        logger.warning("Open Library %s error: %s: %s", isbn, type(exc).__name__, exc)
        return None


def fetch_remote_providers(isbn: str, timeout: float = 5.0) -> Optional[Dict[str, str]]:
    """Chain remote JSON providers: NLT Primo VE -> SE-ED BFF -> Open Library -> Chulabook -> Nain Book."""
    step = min(timeout, 2.5)
    chain = (
        ("NLT Primo", _fetch_primo, step),
        ("SE-ED", _fetch_seed, step),
        ("Open Library", _fetch_openlibrary, timeout),
        ("Chulabook", _fetch_chulabook, timeout),
        ("Nain Book", _fetch_nain, timeout),
    )
    t0 = time.monotonic()
    for name, fetch, budget in chain:
        start = time.monotonic()
        try:
            meta = fetch(isbn, budget)
        except Exception as exc:  # defensive: providers already catch their own errors
            logger.warning("provider %s raised: %s: %s", name, type(exc).__name__, exc)
            meta = None
        if meta:
            logger.info(
                "isbn %s HIT at %s after %.2fs (%.2fs total) — title=%r",
                isbn, name, time.monotonic() - start, time.monotonic() - t0, meta.get("title", ""),
            )
            return meta
        logger.info("isbn %s miss at %s after %.2fs", isbn, name, time.monotonic() - start)
    logger.info("isbn %s not found by any remote provider (%.2fs total)", isbn, time.monotonic() - t0)
    return None
