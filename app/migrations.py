"""Lightweight, idempotent schema upgrades for databases created by older versions.

`db.create_all()` only creates missing tables; it never adds columns to existing
ones. This module adds the missing columns and backfills data so an existing
database keeps working after the upgrade.
"""
from datetime import datetime

from sqlalchemy import inspect, text

from app import db

# table -> [(column, DDL type/default)]
NEW_COLUMNS = {
    "user": [
        ("full_name", "VARCHAR(100)"),
        ("is_active", "BOOLEAN NOT NULL DEFAULT 1"),
        ("created_at", "DATETIME"),
    ],
    "employee": [
        ("phone", "VARCHAR(20)"),
        ("created_at", "DATETIME"),
    ],
    "product": [
        ("category", "VARCHAR(50) DEFAULT 'Khác'"),
        ("description", "VARCHAR(255)"),
        ("is_available", "BOOLEAN NOT NULL DEFAULT 1"),
        ("created_at", "DATETIME"),
    ],
    "order": [
        ("note", "VARCHAR(255)"),
        ("source", "VARCHAR(20) DEFAULT 'staff'"),
        ("created_by", "VARCHAR(50)"),
        ("public_code", "VARCHAR(32)"),
        ("created_at", "DATETIME"),
        ("updated_at", "DATETIME"),
        ("paid_at", "DATETIME"),
        ("rounds", "INTEGER NOT NULL DEFAULT 1"),
    ],
    "chat_message": [
        ("conversation", "VARCHAR(32)"),
    ],
    "order_detail": [
        ("unit_price", "FLOAT NOT NULL DEFAULT 0"),
        ("note", "VARCHAR(120)"),
    ],
}

# Old versions stored categories without Vietnamese diacritics.
LEGACY_CATEGORY_MAP = {
    "ca phe": "Cà phê",
    "tra": "Trà",
    "tra sua": "Trà sữa",
    "da xay": "Đá xay",
    "nuoc ep": "Nước ép",
    "banh": "Bánh",
    "khac": "Khác",
}


def _q(name):
    return db.engine.dialect.identifier_preparer.quote(name)


def _add_missing_columns():
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    for table, columns in NEW_COLUMNS.items():
        if table not in tables:
            continue
        existing = {c["name"] for c in inspector.get_columns(table)}
        for column, ddl in columns:
            if column not in existing:
                db.session.execute(text(f"ALTER TABLE {_q(table)} ADD COLUMN {column} {ddl}"))
    db.session.commit()


def _widen_password_column():
    # Password hashes need more than the legacy VARCHAR(50). SQLite ignores lengths.
    if db.engine.dialect.name == "mysql":
        db.session.execute(text("ALTER TABLE `user` MODIFY password VARCHAR(255) NOT NULL"))
        db.session.commit()


def _ensure_unique_index(table, column, index_name, nocase=False):
    inspector = inspect(db.engine)
    existing = {idx["name"] for idx in inspector.get_indexes(table)}
    existing |= {uc["name"] for uc in inspector.get_unique_constraints(table)}
    if index_name in existing:
        return
    collate = " COLLATE NOCASE" if nocase and db.engine.dialect.name == "sqlite" else ""
    db.session.execute(
        text(f"CREATE UNIQUE INDEX {index_name} ON {_q(table)} ({column}{collate})")
    )
    db.session.commit()


def _deduplicate_users():
    from app.models.user import User

    seen = {}
    changed = False
    for user in User.query.order_by(User.id.asc()).all():
        key = (user.username or "").strip().casefold()
        if not key or key in seen:
            db.session.delete(user)
            changed = True
            continue
        seen[key] = user
    if changed:
        db.session.commit()


def _hash_plaintext_passwords():
    from app.models.user import User, is_password_hash

    changed = False
    for user in User.query.all():
        if user.password and not is_password_hash(user.password):
            user.set_password(user.password)
            changed = True
        if user.is_active is None:
            user.is_active = True
            changed = True
    if changed:
        db.session.commit()


def _normalize_product_name(name):
    return " ".join((name or "").split())


def _deduplicate_products():
    from app.models.order_detail import OrderDetail
    from app.models.product import Product

    canonical_by_name = {}
    changed = False
    for product in Product.query.order_by(Product.id.asc()).all():
        normalized = _normalize_product_name(product.name) or f"Sản phẩm {product.id}"
        key = normalized.casefold()
        canonical = canonical_by_name.get(key)
        if canonical is None:
            if product.name != normalized:
                product.name = normalized
                changed = True
            canonical_by_name[key] = product
            continue
        OrderDetail.query.filter(OrderDetail.product_id == product.id).update(
            {"product_id": canonical.id}, synchronize_session=False
        )
        db.session.delete(product)
        changed = True
    if changed:
        db.session.commit()


def _backfill_products():
    from app.models.product import Product

    changed = False
    for product in Product.query.all():
        category_key = (product.category or "").strip().casefold()
        mapped = LEGACY_CATEGORY_MAP.get(category_key)
        if not product.category:
            product.category = "Khác"
            changed = True
        elif mapped and mapped != product.category:
            product.category = mapped
            changed = True
        if product.is_available is None:
            product.is_available = True
            changed = True
    if changed:
        db.session.commit()


def _backfill_orders():
    from app.models.order import Order, generate_public_code
    from app.models.order_detail import OrderDetail
    from app.models.product import Product

    now = datetime.now()
    changed = False
    for order in Order.query.all():
        if not order.public_code:
            order.public_code = generate_public_code()
            changed = True
        if order.created_at is None:
            order.created_at = now
            changed = True
        if order.updated_at is None:
            order.updated_at = order.created_at
            changed = True
        if order.status == "paid" and order.paid_at is None:
            order.paid_at = order.created_at
            changed = True
        if not order.source:
            order.source = "staff"
            changed = True

    rows = (
        db.session.query(OrderDetail, Product)
        .join(Product, Product.id == OrderDetail.product_id)
        .filter((OrderDetail.unit_price.is_(None)) | (OrderDetail.unit_price == 0))
        .all()
    )
    for detail, product in rows:
        detail.unit_price = product.price or 0
        changed = True

    if changed:
        db.session.commit()


def _merge_duplicate_order_lines():
    """Old versions could store the same product twice in one order; merge those lines (total unchanged)."""
    from app.models.order_detail import OrderDetail

    seen = {}
    changed = False
    for detail in OrderDetail.query.order_by(OrderDetail.order_id, OrderDetail.id).all():
        key = (detail.order_id, detail.product_id, float(detail.unit_price or 0), detail.note or None)
        keep = seen.get(key)
        if keep is None:
            seen[key] = detail
            continue
        keep.quantity = (keep.quantity or 0) + (detail.quantity or 0)
        db.session.delete(detail)
        changed = True
    if changed:
        db.session.commit()


def upgrade_schema():
    _add_missing_columns()
    _widen_password_column()
    _deduplicate_users()
    _hash_plaintext_passwords()
    _deduplicate_products()
    _backfill_products()
    _backfill_orders()
    _merge_duplicate_order_lines()
    _ensure_unique_index("user", "username", "uq_user_username")
    _ensure_unique_index("product", "name", "uq_product_name_nocase", nocase=True)
    _ensure_unique_index("order", "public_code", "uq_order_public_code")
