"""Loading and retrieving product facts for the auction assistant."""

import json
import re
import os
import tempfile
from pathlib import Path


CATALOG_PATH = Path(__file__).resolve().parent / "products.json"


def add_product(product):
    """Publish atomically. The Telegram worker is the catalog's only writer."""
    catalog = load_catalog()
    key = product["id"]
    if key in catalog:
        return catalog[key]  # Retried Telegram updates must not publish twice.
    catalog[key] = product
    write_catalog(catalog)
    return product


def write_catalog(catalog):
    """Replace a complete catalog without exposing a partially written JSON file."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=CATALOG_PATH.parent,
                                         suffix=".tmp", delete=False) as output:
            temporary = output.name
            json.dump(catalog, output, ensure_ascii=False, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, CATALOG_PATH)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def load_catalog():
    with CATALOG_PATH.open(encoding="utf-8") as catalog_file:
        catalog = json.load(catalog_file)
    if not isinstance(catalog, dict):
        raise ValueError("Product catalog must be a JSON object.")
    return catalog


def _normalize(text):
    return (
        str(text)
        .replace("ي", "ی")
        .replace("ك", "ک")
        .replace("ۀ", "ه")
        .lower()
    )


def select_relevant_products(query, history, catalog, limit=4):
    """Select matching items; use the full small catalog for broad questions."""
    recent_user_text = " ".join(
        item["content"] for item in history[-8:] if item.get("role") == "user"
    )
    text = _normalize(f"{query} {recent_user_text}")
    terms = {term for term in re.findall(r"[\w]+", text, flags=re.UNICODE) if len(term) > 1}

    scored = []
    for key, product in catalog.items():
        title_text = _normalize(f"{key} {product.get('title', '')} {product.get('lotNumber', '')}")
        detail_text = _normalize(" ".join(
            [product.get("expertNote", "")]
            + [f"{spec.get('label', '')} {spec.get('value', '')}" for spec in product.get("specs", [])]
        ))
        score = sum(3 for term in terms if term in title_text)
        score += sum(1 for term in terms if term in detail_text)
        if score:
            scored.append((score, product))

    if not scored:
        return list(catalog.values())

    scored.sort(key=lambda match: match[0], reverse=True)
    return [product for _, product in scored[:limit]]


def format_product_context(products):
    """Return only product facts useful to chat, not images or bidder identities."""
    facts = []
    for product in products:
        facts.append({
            "lot": product.get("lotNumber"),
            "title": product.get("title"),
            "base_price_toman": product.get("basePrice"),
            "displayed_latest_bid_toman": product.get("currentBid"),
            "specifications": product.get("specs", []),
            "site_expert_note": product.get("expertNote", ""),
        })
    return json.dumps(facts, ensure_ascii=False)
