from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for

from app.models.order import Order
from app.models.product import Product, sort_categories
from app.services import order_service
from app.services.ai_recommend import popular_items, recommend_by_message

customer_bp = Blueprint("customer", __name__)


def _get_order_or_404(code):
    return Order.query.filter_by(public_code=code).first_or_404()


@customer_bp.route("/menu", methods=["GET"])
def menu():
    products = Product.query.order_by(Product.name.asc()).all()
    categories = sort_categories({p.category or "Khác" for p in products})
    return render_template(
        "customer/menu.html",
        products=[p.to_dict() for p in products],
        categories=categories,
        table=request.args.get("table", type=int) or "",
    )


@customer_bp.route("/customer/menu", methods=["GET"])
def legacy_menu():
    return redirect(url_for("customer.menu", **request.args))


@customer_bp.route("/customer/order", methods=["POST"])
def create_order():
    """Accepts a JSON body {table, note, items:[{product_id, quantity, note}]} or a classic form."""
    payload = request.get_json(silent=True)
    if payload is not None:
        table_raw = payload.get("table")
        note_raw = payload.get("note")
        raw_items = payload.get("items") or []
        my_codes = payload.get("my_orders") or []
        product_ids = [i.get("product_id") for i in raw_items if isinstance(i, dict)]
        quantities = [i.get("quantity") for i in raw_items if isinstance(i, dict)]
        item_notes = [i.get("note") for i in raw_items if isinstance(i, dict)]
    else:
        table_raw = request.form.get("table")
        note_raw = request.form.get("note")
        product_ids = request.form.getlist("product_id")
        quantities = request.form.getlist("quantity")
        item_notes = request.form.getlist("item_note")
        my_codes = request.form.getlist("my_order")

    try:
        table_id = order_service.parse_table_id(table_raw, current_app.config["TABLE_COUNT"])
        items = order_service.parse_items(product_ids, quantities, item_notes)
        # Only ever add to an order THIS device placed; a new customer at the table never joins
        # (or sees) a previous customer's order – staff can merge bills at the counter if needed.
        own = order_service.find_own_open_order(table_id, my_codes if isinstance(my_codes, list) else [])
        order, merged = order_service.create_order(
            table_id, items, note=order_service.clean_note(note_raw), source="customer",
            separate=own is None, into=own,
        )
    except order_service.OrderError as exc:
        if payload is not None:
            return jsonify({"error": str(exc)}), 400
        flash(str(exc), "error")
        return redirect(url_for("customer.menu", table=table_raw or None))

    status_url = url_for("customer.order_status", code=order.public_code)
    if merged:
        flash("Đã thêm món vào đơn đang mở của bàn bạn.", "success")
    if payload is not None:
        return jsonify({"order": order.to_dict(), "url": status_url, "merged": merged}), 201
    return redirect(status_url)


@customer_bp.route("/api/table/<int:table_id>/open", methods=["GET"])
def api_table_open(table_id):
    """Does THIS device have a running order at the table? (?codes=a,b – codes it placed before).
    Never reveals other customers' orders."""
    codes = [c for c in request.args.get("codes", "").split(",") if c]
    order = order_service.find_own_open_order(table_id, codes)
    if not order:
        return jsonify({"open": False})
    return jsonify({"open": True, "code": order.public_code, "item_count": order.item_count,
                    "status_label": order.status_label})


@customer_bp.route("/order/<code>", methods=["GET"])
def order_status(code):
    return render_template("customer/order_status.html", order=_get_order_or_404(code))


@customer_bp.route("/api/order/<code>", methods=["GET"])
def api_order(code):
    return jsonify(_get_order_or_404(code).to_dict(with_items=True))


@customer_bp.route("/order/<code>/update", methods=["POST"])
def update_order(code):
    order = _get_order_or_404(code)
    quantities, notes = order_service.parse_line_edits(
        request.form.getlist("detail_id"), request.form.getlist("quantity"), request.form.getlist("detail_note")
    )
    try:
        if "note" in request.form:
            order_service.update_order_note(order, request.form.get("note"), by_customer=True)
        if order_service.update_quantities(order, quantities, by_customer=True, notes_by_detail_id=notes):
            flash("Đã cập nhật đơn hàng.", "success")
        else:
            flash("Đơn không còn món nào nên đã được huỷ.", "info")
    except order_service.OrderError as exc:
        flash(str(exc), "error")
    return redirect(url_for("customer.order_status", code=code))


@customer_bp.route("/order/<code>/cancel", methods=["POST"])
def cancel_order(code):
    order = _get_order_or_404(code)
    try:
        order_service.cancel_by_customer(order)
        flash("Đã huỷ đơn hàng.", "info")
    except order_service.OrderError as exc:
        flash(str(exc), "error")
    return redirect(url_for("customer.order_status", code=code))


@customer_bp.route("/api/recommend", methods=["GET", "POST"])
def recommend():
    if request.method == "GET":
        return jsonify({"reply": "Đây là những món được yêu thích nhất ☕", "items": popular_items(limit=3)})

    message = ((request.get_json(silent=True) or {}).get("message") or "")[:200]
    items, matched = recommend_by_message(message, limit=3)
    if not items:
        reply = "Hiện chưa có món phù hợp, bạn thử từ khoá khác nhé."
    elif matched:
        reply = "Mình gợi ý cho bạn mấy món này:"
    elif message.strip():
        reply = "Chưa tìm thấy món khớp yêu cầu, bạn tham khảo món bán chạy nhé:"
    else:
        reply = "Đây là những món được yêu thích nhất ☕"
    return jsonify({"reply": reply, "items": items})
