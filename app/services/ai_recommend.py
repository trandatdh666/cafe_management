"""Simple menu recommendations based on sales history and keyword matching."""
import unicodedata

from sqlalchemy import func

from app import db
from app.models.order import Order
from app.models.order_detail import OrderDetail
from app.models.product import Product

# Free-text hints mapped to categories / keywords (accent-insensitive).
KEYWORD_HINTS = {
    "dang": ["ca phe"],
    "tinh tao": ["ca phe"],
    "cafe": ["ca phe"],
    "coffee": ["ca phe"],
    "mat": ["tra", "nuoc ep", "da xay"],
    "thanh": ["tra", "nuoc ep"],
    "nong": ["latte", "cappuccino", "ca phe"],
    "beo": ["tra sua", "bac xiu", "da xay", "sinh to"],
    "ngot": ["tra sua", "da xay", "banh"],
    "it ngot": ["tra", "nuoc ep", "ca phe den"],
    "an": ["banh"],
    "doi": ["banh"],
    "trai cay": ["nuoc ep", "tra dao", "tra vai", "sinh to"],
    "healthy": ["nuoc ep", "tra"],
}


def normalize(text):
    text = (text or "").lower().replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return " ".join(text.split())


def sold_quantities():
    rows = (
        db.session.query(OrderDetail.product_id, func.sum(OrderDetail.quantity))
        .join(Order, Order.id == OrderDetail.order_id)
        .filter(Order.status != "cancelled")
        .group_by(OrderDetail.product_id)
        .all()
    )
    return {pid: int(qty or 0) for pid, qty in rows}


def _to_items(products, sold, limit):
    items = [dict(p.to_dict(), sold_qty=sold.get(p.id, 0)) for p in products]
    items.sort(key=lambda x: (-x["sold_qty"], x["name"]))
    return items[: int(limit)]


def popular_items(limit=3):
    sold = sold_quantities()
    products = Product.query.filter_by(is_available=True).all()
    return _to_items(products, sold, limit)


def recommend_by_message(message, limit=3):
    """Return (items, matched) – matched is False when we fell back to best sellers."""
    query = normalize(message)
    if not query:
        return popular_items(limit), False

    terms = [t for t in query.split() if len(t) >= 2]
    for hint, expansions in KEYWORD_HINTS.items():
        if hint in query:
            terms.extend(expansions)
    if not terms:
        return popular_items(limit), False

    sold = sold_quantities()
    scored = []
    for product in Product.query.filter_by(is_available=True).all():
        haystack = normalize(f"{product.name} {product.category} {product.description or ''}")
        name = normalize(product.name)
        score = 0
        for term in terms:
            if term in name:
                score += 3
            elif term in haystack:
                score += 1
        if score:
            scored.append((score, product))

    if not scored:
        return popular_items(limit), False

    scored.sort(key=lambda pair: (-pair[0], -sold.get(pair[1].id, 0), pair[1].name))
    products = [p for _, p in scored[: int(limit)]]
    return [dict(p.to_dict(), sold_qty=sold.get(p.id, 0)) for p in products], True
