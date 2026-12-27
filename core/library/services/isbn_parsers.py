"""Pure response parsers for NLT Primo VE, SE-ED, Open Library, Chulabook, and Nain Book."""

import html
import json
import re
from typing import Dict, List, Optional

from core.library.services.isbn_http import normalize_isbn
from core.library.services.primo_title_cleaner import compose_primo_title
from core.library.services.seed_detail_parser import _extract_seed_detail

UNKNOWN_PUBS = ("-ไม่ปรากฏสำนักพิมพ์", "ไม่ปรากฏสำนักพิมพ์", "ม.ป.พ.", "ม.ป.ท.")
NAIIN_ITEMS_RE = re.compile(
    r"<product-list[^>]{0,500}?:items='((?:[^']|'(?!\s*:default-error=))*)'\s*:default-error=",
    re.S,
)
NAIIN_LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def _clean_primo_field(val: str) -> str:
    return val.split("$$")[0].strip() if val else ""


def _extract_primo_text(container: dict, *keys: str) -> str:
    for key in keys:
        vals = container.get(key)
        cleaned = (
            _clean_primo_field(str(vals[0]))
            if isinstance(vals, list) and vals and vals[0]
            else ""
        )
        if cleaned:
            return cleaned
    return ""


def parse_nlt_primo_json(data: dict, isbn: str) -> Optional[Dict[str, str]]:
    """Parse NLT Primo VE JSON response to extract book metadata."""
    docs = data.get("docs") or []
    if not docs or not isinstance(docs[0], dict):
        return None
    pnx = docs[0].get("pnx") or {}
    addata, display = pnx.get("addata") or {}, pnx.get("display") or {}
    raw_title = _extract_primo_text(addata, "btitle") or _extract_primo_text(display, "title")
    raw_series = _extract_primo_text(addata, "seriestitle") or _extract_primo_text(display, "series")
    title = compose_primo_title(raw_title, raw_series)
    if not title:
        return None
    author = (
        _extract_primo_text(addata, "au", "creatorfull")
        or _extract_primo_text(display, "creator")
    ).rstrip(".").strip()
    publisher = _extract_primo_text(addata, "pub") or _extract_primo_text(display, "publisher")
    return {"isbn": isbn, "title": title, "author": author or publisher, "publisher": publisher}


def _match_seed_sku(variants: list, isbn: str) -> bool:
    return not variants or any(
        normalize_isbn(str(v.get("sku", ""))) == isbn
        for v in variants
        if isinstance(v, dict)
    )


def parse_seed_product(
    search_data: dict, detail_data: Optional[dict], isbn: str
) -> Optional[Dict[str, str]]:
    """Parse SE-ED search and detail responses to extract book metadata."""
    products = search_data.get("products") or []
    if not products or not isinstance(products[0], dict):
        return None
    pp = (products[0].get("physicalProduct") or {}).get("physicalProduct") or {}
    if not _match_seed_sku(pp.get("variants") or [], isbn):
        return None
    title = re.sub(r"^\[[^\]]+\]\s*", "", str(pp.get("name") or "")).strip()
    if not title:
        return None
    raw_author, publisher = _extract_seed_detail(detail_data)
    pub = "" if publisher in UNKNOWN_PUBS else publisher
    return {"isbn": isbn, "title": title, "author": raw_author or pub, "publisher": pub}


def parse_openlibrary_json(data: dict, isbn: str) -> Optional[Dict[str, str]]:
    """Parse Open Library book data JSON response."""
    book = data.get(f"ISBN:{isbn}")
    if not isinstance(book, dict) or not book.get("title"):
        return None
    title = str(book.get("title", "")).strip()
    authors = ", ".join(
        a.get("name", "").strip()
        for a in book.get("authors", [])
        if isinstance(a, dict) and a.get("name")
    )
    pubs = ", ".join(
        p.get("name", "").strip()
        for p in book.get("publishers", [])
        if isinstance(p, dict) and p.get("name")
    )
    return {"isbn": isbn, "title": title, "author": authors or pubs, "publisher": pubs}


def parse_chulabook_products(data: dict, isbn: str) -> Optional[str]:
    """Return product id of the first row whose barcode exactly matches ISBN (normalized)."""
    target = normalize_isbn(isbn)
    for row in data.get("rows") or []:
        if isinstance(row, dict) and normalize_isbn(str(row.get("barcode") or "")) == target:
            return str(row.get("id"))
    return None


def parse_chulabook_detail(data: dict, isbn: str) -> Optional[Dict[str, str]]:
    """Map a Chulabook product detail record to the standard metadata dict."""
    name = data.get("name")
    if not name:
        return None
    return {
        "isbn": isbn,
        "title": str(name).strip(),
        "author": str(data.get("author") or data.get("translator") or "").strip(),
        "publisher": "",
    }


def parse_nain_search_items(html_text: str) -> List[dict]:
    """Extract the product JSON array embedded in a /search-result page."""
    m = NAIIN_ITEMS_RE.search(html_text)
    if not m:
        return []
    try:
        items = json.loads(html.unescape(m.group(1)))
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(items, list):
        return []
    return [it for it in items if isinstance(it, dict) and it.get("ProductID")]


def _nain_ld_name(value) -> str:
    """Resolve a schema.org field that may be a string, a dict with name, or a list of either."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return str(value.get("name") or "").strip()
    if isinstance(value, list):
        return ", ".join(n for n in (_nain_ld_name(v) for v in value) if n)
    return ""


def parse_nain_product_ld(html_text: str, isbn: str) -> Optional[Dict[str, str]]:
    """Parse schema.org Product/Book JSON-LD block from a /product/detail page."""
    target = normalize_isbn(isbn)
    for block in NAIIN_LD_RE.findall(html_text):
        try:
            data = json.loads(block)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(data, dict):
            continue
        block_types = data.get("@type") or []
        if isinstance(block_types, str):
            block_types = [block_types]
        if "Book" not in block_types and "Product" not in block_types:
            continue
        block_isbn = next(
            (normalize_isbn(str(data[k])) for k in ("isbn", "gtin13", "sku") if data.get(k)),
            "",
        )
        if block_isbn and block_isbn != target:
            continue
        title = str(data.get("name") or "").strip()
        if not title:
            continue
        brand = data.get("brand")
        return {
            "isbn": isbn,
            "title": title,
            "author": _nain_ld_name(data.get("author")),
            "publisher": _nain_ld_name(data.get("publisher")) or _nain_ld_name(brand),
        }
    return None
