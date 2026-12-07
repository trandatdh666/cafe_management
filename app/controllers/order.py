from datetime import datetime, timedelta

from flask import Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, send_file, url_for

from app import db
from app.models.order import ACTIVE_STATUSES, ORDER_STATUSES, Order
from app.models.product import Product, sort_categories
from app.security import login_required
from app.services import order_service
from app.services.invoice_service import export

order_bp = Blueprint("order", __name__)


def _menu_payload():
    products = Product.query.order_by(Product.name.asc()).all()
    categories = sort_categories({p.category or "Khác" for p in products})
    return [p.to_dict() for p in products], categories


@order_bp.route("/orders", methods=["GET"])
@login_required
def orders():
    status = request.args.get("status", "").strip()
    table = request.args.get("table", type=int)
    date_from = request.args.get("from", "").strip()
    date_to = request.args.get("to", "").strip()
    page = request.args.get("page", 1, type=int)

    query = Order.query
    if status == "active":
        query = query.filter(Order.status.in_(ACTIVE_STATUSES))
    elif status in ORDER_STATUSES:
        query = query.filter(Order.status == status)
    if table:
        query = query.filter(Order.table_id == table)
    try:
        if date_from:
            query = query.filter(Order.created_at >= datetime.strptime(date_from, "%Y-%m-%d"))
        if date_to:
            end = datetime.strptime(date_to, "%Y-%m-%d") + timedelta(days=1)
            query = query.filter(Order.created_at < end)
    except ValueError:
        flash("Ngày lọc không hợp lệ.", "error")

    pagination = query.order_by(Order.created_at.desc(), Order.id.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    filters = {"status": status, "table": table or "", "from": date_from, "to": date_to}
    return render_template("staff/orders.html", pagination=pagination, filters=filters)


@order_bp.route("/orders/new", methods=["GET"])
@login_required
def new_order():
    products, categories = _menu_payload()
    return render_template(
        "staff/pos.html",
        products=products,
        categories=categories,
        table=request.args.get("table", ""),
    )


@order_bp.route("/orders/create", methods=["POST"])
@login_required
def create():
    try:
        table_id = order_service.parse_table_id(request.form.get("table"), current_app.config["TABLE_COUNT"])
        items = order_service.parse_items(
            request.form.getlist("product_id"), request.form.getlist("quantity"), request.form.getlist("item_note")
        )
        order, merged = order_service.create_order(
            table_id,
            items,
            note=order_service.clean_note(request.form.get("note")),
            source="staff",
            created_by=g.user.username,
            separate=request.form.get("separate") in ("1", "on", "true"),
        )
    except order_service.OrderError as exc:
        flash(str(exc), "error")
        return redirect(url_for("order.new_order", table=request.form.get("table", "")))

    if merged:
        flash(f"Bàn {order.table_id} đang có đơn #{order.id} – đã thêm món vào đơn này.", "success")
    else:
        flash(f"Đã tạo đơn #{order.id} cho bàn {order.table_id}.", "success")
    return redirect(url_for("order.detail", id=order.id))


@order_bp.route("/orders/<int:id>", methods=["GET"])
@login_required
def detail(id):
    order = db.get_or_404(Order, id)
    siblings = []
    if order.is_active:
        siblings = [o for o in order_service.open_orders_for_table(order.table_id) if o.id != order.id]
    return render_template("staff/order_detail.html", order=order, siblings=siblings)


@order_bp.route("/orders/<int:id>/merge", methods=["POST"])
@login_required
def merge(id):
    order = db.get_or_404(Order, id)
    try:
        count = order_service.merge_table_orders(order)
        if count:
            flash(f"Đã gộp {count} đơn khác của bàn {order.table_id} vào đơn #{order.id}.", "success")
        else:
            flash("Bàn này không còn đơn mở nào khác.", "info")
    except order_service.OrderError as exc:
        flash(str(exc), "error")
    return redirect(url_for("order.detail", id=id))


@order_bp.route("/api/tables/<int:table_id>/open-order", methods=["GET"])
@login_required
def api_table_open_order(table_id):
    order = order_service.find_open_order(table_id)
    return jsonify({"order": order.to_dict(with_items=True) if order else None,
                    "open_count": len(order_service.open_orders_for_table(table_id))})


@order_bp.route("/orders/<int:id>/status", methods=["POST"])
@login_required
def change_status(id):
    order = db.get_or_404(Order, id)
    new_status = request.form.get("status", "")
    try:
        order_service.change_status(order, new_status)
        flash(f"Đơn #{order.id}: {order.status_label}.", "success")
    except order_service.OrderError as exc:
        flash(str(exc), "error")
    return redirect(request.referrer or url_for("order.detail", id=id))


@order_bp.route("/orders/<int:id>/items", methods=["POST"])
@login_required
def update_items(id):
    order = db.get_or_404(Order, id)
    quantities, notes = order_service.parse_line_edits(
        request.form.getlist("detail_id"), request.form.getlist("quantity"), request.form.getlist("detail_note")
    )
    try:
        still_open = order_service.update_quantities(order, quantities, notes_by_detail_id=notes)
        flash("Đã cập nhật món." if still_open else "Đơn không còn món nào nên đã được huỷ.", "success")
    except order_service.OrderError as exc:
        flash(str(exc), "error")
    return redirect(url_for("order.detail", id=id))


@order_bp.route("/orders/<int:id>/note", methods=["POST"])
@login_required
def update_note(id):
    order = db.get_or_404(Order, id)
    try:
        order_service.update_order_note(order, request.form.get("note"))
        flash("Đã lưu ghi chú đơn.", "success")
    except order_service.OrderError as exc:
        flash(str(exc), "error")
    return redirect(url_for("order.detail", id=id))


@order_bp.route("/pay/<int:id>", methods=["POST"])
@login_required
def pay(id):
    order = db.get_or_404(Order, id)
    try:
        order_service.change_status(order, "paid")
        flash(f"Đơn #{order.id} đã thanh toán.", "success")
    except order_service.OrderError as exc:
        flash(str(exc), "error")
    return redirect(request.referrer or url_for("admin.dashboard"))


@order_bp.route("/invoice/<int:id>", methods=["GET"])
@login_required
def invoice(id):
    order = db.get_or_404(Order, id)
    cfg = current_app.config
    buffer = export(order, cfg["CAFE_NAME"], cfg["CAFE_ADDRESS"], cfg["CAFE_PHONE"])
    return send_file(
        buffer,
        as_attachment=request.args.get("download") == "1",
        download_name=f"hoa-don-{order.id}.pdf",
        mimetype="application/pdf",
    )


@order_bp.route("/api/orders/active", methods=["GET"])
@login_required
def api_active_orders():
    orders = Order.query.filter(Order.status.in_(ACTIVE_STATUSES)).order_by(Order.created_at.asc()).all()
    return jsonify({"items": [o.to_dict(with_items=True) for o in orders]})
