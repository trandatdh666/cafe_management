from datetime import datetime

from app import db, socketio
from app.models.order import ACTIVE_STATUSES, Order
from app.models.order_detail import clean_item_note
from app.models.product import Product

MAX_QUANTITY = 99
MAX_NOTE_LENGTH = 255


class OrderError(ValueError):
    """Raised for invalid order input; the message is safe to show to users."""


def parse_table_id(raw, table_count=None):
    try:
        table_id = int(str(raw).strip())
    except (TypeError, ValueError):
        raise OrderError("Vui lòng nhập số bàn hợp lệ.")
    if table_id <= 0 or (table_count and table_id > table_count):
        limit = f" (1 – {table_count})" if table_count else ""
        raise OrderError(f"Số bàn không hợp lệ{limit}.")
    return table_id


def parse_items(product_ids, quantities, notes=None):
    """Merge parallel product_id / quantity / note lists into {(product_id, note): quantity}.
    The same product with different notes ("ít đá" vs none) stays separate."""
    notes = list(notes or [])
    items = {}
    for i, (pid_raw, qty_raw) in enumerate(zip(product_ids, quantities)):
        try:
            pid = int(pid_raw)
            qty = int(qty_raw)
        except (TypeError, ValueError):
            continue
        if qty <= 0:
            continue
        key = (pid, clean_item_note(notes[i] if i < len(notes) else None))
        items[key] = min(items.get(key, 0) + qty, MAX_QUANTITY)
    return items


def parse_line_edits(detail_ids, quantities, notes=None):
    """Form rows of an existing order -> ({detail_id: qty}, {detail_id: note})."""
    notes = list(notes) if notes is not None else None
    qty_map, note_map = {}, {}
    for i, (detail_id, qty) in enumerate(zip(detail_ids, quantities)):
        try:
            did = int(detail_id)
            qty_map[did] = int(qty)
        except (TypeError, ValueError):
            continue
        if notes is not None and i < len(notes):
            note_map[did] = notes[i]
    return qty_map, note_map


def clean_note(raw):
    return (raw or "").strip()[:MAX_NOTE_LENGTH] or None


def find_open_order(table_id):
    """The unpaid order currently running for this table (newest if, from old data, there are several)."""
    return (
        Order.query.filter(Order.table_id == table_id, Order.status.in_(ACTIVE_STATUSES))
        .order_by(Order.created_at.desc(), Order.id.desc())
        .first()
    )


def open_orders_for_table(table_id):
    return (
        Order.query.filter(Order.table_id == table_id, Order.status.in_(ACTIVE_STATUSES))
        .order_by(Order.created_at.asc(), Order.id.asc())
        .all()
    )


def _join_notes(*notes):
    return "; ".join(n for n in notes if n)[:MAX_NOTE_LENGTH] or None


def find_own_open_order(table_id, codes):
    """A running order for this table that the customer's own device placed (identified by its codes)."""
    codes = [str(c)[:32] for c in (codes or []) if c][:20]
    if not codes:
        return None
    return (
        Order.query.filter(
            Order.table_id == table_id,
            Order.status.in_(ACTIVE_STATUSES),
            Order.public_code.in_(codes),
        )
        .order_by(Order.created_at.desc(), Order.id.desc())
        .first()
    )


def create_order(table_id, items, note=None, source="staff", created_by=None, separate=False, into=None):
    """Place an order for a table. Returns (order, merged).

    Where the items go:
    - `into`: add to this specific running order (customers: the order their own device placed);
    - `separate=True`: always a brand-new order (customers without an own order, staff "tạo đơn riêng");
    - otherwise (staff POS): add to the table's running order if there is one, else a new order.
    Same product → quantity increases instead of a duplicate line.
    """
    if not items:
        raise OrderError("Vui lòng chọn ít nhất một món.")

    product_ids = {pid for pid, _note in items}
    products_by_id = {p.id: p for p in Product.query.filter(Product.id.in_(product_ids)).all()}
    unavailable = [p.name for pid, p in products_by_id.items() if not p.is_available]
    if unavailable:
        raise OrderError("Món tạm hết: " + ", ".join(unavailable) + ". Vui lòng chọn món khác.")
    chosen = [(products_by_id[pid], qty, item_note) for (pid, item_note), qty in items.items() if pid in products_by_id]
    if not chosen:
        raise OrderError("Vui lòng chọn ít nhất một món.")

    if into is not None and into.is_active and into.table_id == table_id:
        order = into
    elif separate:
        order = None
    else:
        order = find_open_order(table_id)
    merged = order is not None
    if merged:
        order.rounds = (order.rounds or 1) + 1
        order.note = _join_notes(order.note, note)
        if order.status != "pending":
            # New items must go through the bar again; staff see "Chờ xác nhận" + a "gọi thêm" alert.
            order.status = "pending"
    else:
        order = Order(table_id=table_id, note=note, source=source, created_by=created_by, status="pending")
        db.session.add(order)

    for product, qty, item_note in chosen:
        order.add_item(product, qty, MAX_QUANTITY, note=item_note)

    order.recalculate_total()
    db.session.commit()
    notify_order_changed(order, event="order_added" if merged else "order_created")
    return order, merged


def merge_table_orders(order):
    """Move every other open order of the same table into `order` (fixes duplicated bills)."""
    if not order.is_active:
        raise OrderError("Chỉ gộp được đơn chưa thanh toán.")
    others = [o for o in open_orders_for_table(order.table_id) if o.id != order.id]
    if not others:
        return 0
    for other in others:
        for detail in other.details:
            if detail.product is not None:
                order.add_item(detail.product, detail.quantity or 0, MAX_QUANTITY,
                               unit_price=detail.unit_price, note=detail.note)
        order.note = _join_notes(order.note, other.note)
        order.rounds = (order.rounds or 1) + (other.rounds or 1)
        if order.created_at and other.created_at and other.created_at < order.created_at:
            order.created_at = other.created_at
        other.details.clear()
        other.status = "merged"
        other.total_price = 0
        other.note = _join_notes(f"Đã gộp vào đơn #{order.id}", other.note)
    order.status = "pending"
    order.recalculate_total()
    db.session.commit()
    for other in others:
        notify_order_changed(other)
    notify_order_changed(order)
    return len(others)


def update_order_note(order, note, by_customer=False):
    """Edit the whole-order note (staff any time before payment; customers while they may modify)."""
    if by_customer and not order.customer_can_modify:
        raise OrderError(CUSTOMER_LOCKED_MESSAGE)
    if not order.is_active:
        raise OrderError("Đơn đã kết thúc, không sửa ghi chú được nữa.")
    order.note = clean_note(note)
    db.session.commit()
    notify_order_changed(order)
    return order


def update_quantities(order, quantities_by_detail_id, by_customer=False, notes_by_detail_id=None):
    """Apply {detail_id: qty} (qty <= 0 removes the item) and optional {detail_id: note}.
    Returns False if the order became empty."""
    if by_customer and not order.customer_can_modify:
        raise OrderError(CUSTOMER_LOCKED_MESSAGE)
    if not order.is_editable:
        raise OrderError("Đơn đã được xử lý, không thể chỉnh sửa.")

    for detail in order.details:
        if notes_by_detail_id and detail.id in notes_by_detail_id:
            detail.note = clean_item_note(notes_by_detail_id[detail.id])
    for detail in list(order.details):
        if detail.id not in quantities_by_detail_id:
            continue
        qty = quantities_by_detail_id[detail.id]
        if qty <= 0:
            order.details.remove(detail)
        else:
            detail.quantity = min(qty, MAX_QUANTITY)

    if not order.details:
        order.status = "cancelled"
        order.total_price = 0
        db.session.commit()
        notify_order_changed(order)
        return False

    order.recalculate_total()
    db.session.commit()
    notify_order_changed(order)
    return True


def change_status(order, new_status):
    if not order.can_transition(new_status):
        raise OrderError(
            f"Không thể chuyển đơn từ “{order.status_label}” sang trạng thái này."
        )
    order.status = new_status
    if new_status == "paid":
        order.paid_at = datetime.now()
    db.session.commit()
    notify_order_changed(order)
    return order


CUSTOMER_LOCKED_MESSAGE = (
    "Đơn của bàn đã có nhiều lượt gọi món hoặc quán đã bắt đầu chuẩn bị – "
    "vui lòng nhắn hoặc gọi nhân viên để sửa/huỷ."
)


def cancel_by_customer(order):
    if not order.customer_can_modify:
        raise OrderError(CUSTOMER_LOCKED_MESSAGE)
    order.status = "cancelled"
    db.session.commit()
    notify_order_changed(order)


def notify_order_changed(order, event="order_updated"):
    payload = order.to_dict(with_items=True)
    socketio.emit(event, payload, to="staff")
    socketio.emit("order_status", payload, to=f"order_{order.public_code}")
