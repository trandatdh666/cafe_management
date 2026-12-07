import csv
import io
from datetime import date, datetime, timedelta

from flask import Blueprint, Response, flash, g, jsonify, redirect, render_template, request, url_for
from sqlalchemy import func, or_

from app import db
from app.models.employee import Employee
from app.models.order import ACTIVE_STATUSES, Order
from app.models.order_detail import OrderDetail
from app.models.product import Product, sort_categories
from app.models.user import ROLES, User
from app.security import admin_required, login_required
from app.services import stats_service

admin = Blueprint("admin", __name__)
STALE_ORDER_HOURS = 4  # open orders older than this are flagged on the dashboard


def _parse_money(raw):
    try:
        value = float(str(raw if raw is not None else "").strip() or 0)
    except ValueError:
        return None
    return round(value) if 0 <= value < 1e12 else None


def _normalize_name(name):
    return " ".join((name or "").split())


# --------------------------------------------------------------------------- dashboard
@admin.route("/dashboard", methods=["GET"])
@login_required
def dashboard():
    active_orders = (
        Order.query.filter(Order.status.in_(ACTIVE_STATUSES)).order_by(Order.created_at.asc()).all()
    )
    stale_before = datetime.now() - timedelta(hours=STALE_ORDER_HOURS)
    stale_orders = [o for o in active_orders if o.created_at and o.created_at < stale_before]
    return render_template(
        "staff/dashboard.html",
        stats=stats_service.overview(),
        active_orders=active_orders,
        stale_orders=stale_orders,
        stale_hours=STALE_ORDER_HOURS,
        top_products=stats_service.top_products(limit=5),
    )


@admin.route("/api/stats", methods=["GET"])
@admin_required
def api_stats():
    days = request.args.get("days", 7, type=int)
    return jsonify(
        {
            "overview": stats_service.overview(),
            "revenue_by_day": stats_service.revenue_by_day(days),
            "top_products": stats_service.top_products(limit=5, days=days),
        }
    )


# --------------------------------------------------------------------------- manager page
RANGE_PRESETS = {
    "today": "Hôm nay",
    "yesterday": "Hôm qua",
    "7d": "7 ngày",
    "30d": "30 ngày",
    "month": "Tháng này",
    "last_month": "Tháng trước",
}
MAX_RANGE_DAYS = 366


def _resolve_range():
    """(start_date, end_date, preset_key) from ?range=… or ?from=YYYY-MM-DD&to=YYYY-MM-DD."""
    today = date.today()
    preset = request.args.get("range", "")
    raw_from, raw_to = request.args.get("from", ""), request.args.get("to", "")
    if raw_from or raw_to:
        try:
            start = datetime.strptime(raw_from or raw_to, "%Y-%m-%d").date()
            end = datetime.strptime(raw_to or raw_from, "%Y-%m-%d").date()
        except ValueError:
            flash("Ngày không hợp lệ, đang hiển thị 7 ngày gần nhất.", "error")
        else:
            if end < start:
                start, end = end, start
            if (end - start).days >= MAX_RANGE_DAYS:
                start = end - timedelta(days=MAX_RANGE_DAYS - 1)
            return start, end, "custom"

    if preset == "today":
        return today, today, preset
    if preset == "yesterday":
        y = today - timedelta(days=1)
        return y, y, preset
    if preset == "30d":
        return today - timedelta(days=29), today, preset
    if preset == "month":
        return today.replace(day=1), today, preset
    if preset == "last_month":
        last_day = today.replace(day=1) - timedelta(days=1)
        return last_day.replace(day=1), last_day, preset
    return today - timedelta(days=6), today, "7d"


@admin.route("/manage", methods=["GET"])
@admin_required
def manage():
    start, end, preset = _resolve_range()
    return render_template(
        "staff/manage.html",
        report=stats_service.report(start, end),
        preset=preset,
        presets=RANGE_PRESETS,
        live=stats_service.overview(),
        counts={
            "products": Product.query.count(),
            "unavailable": Product.query.filter_by(is_available=False).count(),
            "employees": Employee.query.count(),
            "users": User.query.filter_by(is_active=True).count(),
        },
    )


@admin.route("/manage/export.csv", methods=["GET"])
@admin_required
def manage_export():
    start, end, _ = _resolve_range()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Mã đơn", "Tạo lúc", "Bàn", "Trạng thái", "Nguồn", "Người tạo",
                     "Món", "Số lượng", "Tổng tiền (VND)", "Thanh toán lúc", "Ghi chú"])
    for o in stats_service.orders_in_range(start, end):
        writer.writerow([
            o.id,
            o.created_at.strftime("%Y-%m-%d %H:%M") if o.created_at else "",
            o.table_id,
            o.status_label,
            "Khách tự gọi" if o.source == "customer" else "Nhân viên",
            o.created_by or "",
            "; ".join(f"{d.quantity} x {d.label}" for d in o.details),
            o.item_count,
            round(o.total_price or 0),
            o.paid_at.strftime("%Y-%m-%d %H:%M") if o.paid_at else "",
            o.note or "",
        ])
    filename = f"don-hang_{start.isoformat()}_{end.isoformat()}.csv"
    # UTF-8 BOM so Excel shows Vietnamese correctly.
    return Response(
        "﻿" + out.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --------------------------------------------------------------------------- daily revenue (staff + managers)
def _daily_date():
    """Staff: always today. Managers: ?date=YYYY-MM-DD (defaults to today)."""
    today = date.today()
    raw = request.args.get("date", "")
    if raw and g.user.is_admin:
        try:
            return min(datetime.strptime(raw, "%Y-%m-%d").date(), today)
        except ValueError:
            flash("Ngày không hợp lệ, đang hiển thị hôm nay.", "error")
    return today


def _order_source(o):
    return "Khách tự gọi (QR)" if o.source == "customer" else (o.created_by or "Nhân viên")


@admin.route("/reports/daily", methods=["GET"])
@login_required
def daily_report():
    day = _daily_date()
    return render_template(
        "staff/daily.html",
        day=day,
        is_today=day == date.today(),
        report=stats_service.report(day, day),
        orders=stats_service.paid_orders_on(day),
        source_of=_order_source,
    )


@admin.route("/reports/daily.csv", methods=["GET"])
@login_required
def daily_report_export():
    day = _daily_date()
    r = stats_service.report(day, day)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["BÁO CÁO DOANH THU NGÀY", day.strftime("%d/%m/%Y")])
    w.writerow(["Xuất bởi", g.user.display_name, "Lúc", datetime.now().strftime("%H:%M %d/%m/%Y")])
    w.writerow([])
    w.writerow(["Doanh thu (VND)", round(r["revenue"])])
    w.writerow(["Số đơn đã thanh toán", r["paid_orders"]])
    w.writerow(["Giá trị trung bình / đơn (VND)", round(r["avg_order_value"])])
    w.writerow(["Số món đã bán", r["items_sold"]])
    w.writerow(["Đơn bị huỷ trong ngày", r["cancelled_orders"]])
    w.writerow([])
    w.writerow(["Mã đơn", "Bàn", "Tạo lúc", "Thanh toán lúc", "Người tạo", "Món", "Số lượng", "Tổng tiền (VND)", "Ghi chú"])
    for o in stats_service.paid_orders_on(day):
        w.writerow([
            o.id,
            o.table_id,
            o.created_at.strftime("%H:%M %d/%m") if o.created_at else "",
            o.paid_at.strftime("%H:%M") if o.paid_at else "",
            _order_source(o),
            "; ".join(f"{d.quantity} x {d.label}" for d in o.details),
            o.item_count,
            round(o.total_price or 0),
            o.note or "",
        ])
    w.writerow([])
    w.writerow(["Theo nhóm món", "Số lượng", "Doanh thu (VND)"])
    for c in r["by_category"]:
        w.writerow([c["name"], c["qty"], round(c["revenue"])])
    return Response(
        "﻿" + out.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="doanh-thu_{day.isoformat()}.csv"'},
    )


# --------------------------------------------------------------------------- products
def _product_form_data():
    name = _normalize_name(request.form.get("name"))
    category = _normalize_name(request.form.get("category")) or "Khác"
    description = (request.form.get("description") or "").strip()[:255] or None
    price = _parse_money(request.form.get("price"))
    is_available = request.form.get("is_available") in ("1", "on", "true")
    if not name or price is None or price <= 0:
        return None, "Vui lòng nhập tên món và giá lớn hơn 0."
    return {
        "name": name,
        "category": category,
        "description": description,
        "price": price,
        "is_available": is_available,
    }, None


def _name_taken(name, exclude_id=None):
    query = Product.query.filter(func.lower(Product.name) == name.lower())
    if exclude_id is not None:
        query = query.filter(Product.id != exclude_id)
    return db.session.query(query.exists()).scalar()


@admin.route("/products", methods=["GET"])
@admin_required
def products():
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    query = Product.query
    if q:
        query = query.filter(Product.name.ilike(f"%{q}%"))
    if category:
        query = query.filter(Product.category == category)
    items = query.order_by(Product.category.asc(), Product.name.asc()).all()

    sold_rows = (
        db.session.query(OrderDetail.product_id, func.sum(OrderDetail.quantity))
        .group_by(OrderDetail.product_id)
        .all()
    )
    categories = sort_categories({c for (c,) in db.session.query(Product.category).distinct() if c})
    return render_template(
        "staff/products.html",
        products=items,
        sold={pid: int(qty or 0) for pid, qty in sold_rows},
        categories=categories,
        q=q,
        selected_category=category,
    )


@admin.route("/products/add", methods=["POST"])
@admin_required
def add_product():
    data, error = _product_form_data()
    if error:
        flash(error, "error")
    elif _name_taken(data["name"]):
        flash(f"Món “{data['name']}” đã tồn tại.", "error")
    else:
        db.session.add(Product(**data))
        db.session.commit()
        flash(f"Đã thêm món “{data['name']}”.", "success")
    return redirect(url_for("admin.products"))


@admin.route("/products/update/<int:id>", methods=["POST"])
@admin_required
def update_product(id):
    product = db.get_or_404(Product, id)
    data, error = _product_form_data()
    if error:
        flash(error, "error")
    elif _name_taken(data["name"], exclude_id=id):
        flash(f"Món “{data['name']}” đã tồn tại.", "error")
    else:
        for key, value in data.items():
            setattr(product, key, value)
        db.session.commit()
        flash(f"Đã cập nhật “{product.name}”.", "success")
    return redirect(url_for("admin.products"))


@admin.route("/products/<int:id>/toggle", methods=["POST"])
@admin_required
def toggle_product(id):
    product = db.get_or_404(Product, id)
    product.is_available = not product.is_available
    db.session.commit()
    state = "đang bán" if product.is_available else "tạm hết"
    flash(f"“{product.name}” chuyển sang {state}.", "success")
    return redirect(request.referrer or url_for("admin.products"))


@admin.route("/products/delete/<int:id>", methods=["POST"])
@admin_required
def delete_product(id):
    product = db.get_or_404(Product, id)
    used = db.session.query(OrderDetail.query.filter_by(product_id=id).exists()).scalar()
    if used:
        flash(
            f"“{product.name}” đã có trong đơn hàng nên không thể xoá. "
            "Hãy chuyển sang “tạm hết” để ẩn khỏi menu.",
            "error",
        )
    else:
        db.session.delete(product)
        db.session.commit()
        flash(f"Đã xoá “{product.name}”.", "success")
    return redirect(url_for("admin.products"))


# --------------------------------------------------------------------------- employees
def _employee_form_data():
    name = _normalize_name(request.form.get("name"))
    role = _normalize_name(request.form.get("role"))
    phone = _normalize_name(request.form.get("phone"))[:20] or None
    salary = _parse_money(request.form.get("salary"))
    if not name or not role or salary is None:
        return None, "Vui lòng nhập họ tên, vị trí và mức lương hợp lệ."
    return {"name": name, "role": role, "phone": phone, "salary": salary}, None


@admin.route("/employees", methods=["GET"])
@admin_required
def employees():
    q = request.args.get("q", "").strip()
    query = Employee.query
    if q:
        query = query.filter(or_(Employee.name.ilike(f"%{q}%"), Employee.role.ilike(f"%{q}%")))
    data = query.order_by(Employee.name.asc()).all()
    total_salary = sum(e.salary or 0 for e in Employee.query.all())
    return render_template("staff/employees.html", data=data, q=q, total_salary=total_salary)


@admin.route("/employees/add", methods=["POST"])
@admin_required
def add_employee():
    data, error = _employee_form_data()
    if error:
        flash(error, "error")
    else:
        db.session.add(Employee(**data))
        db.session.commit()
        flash(f"Đã thêm nhân viên {data['name']}.", "success")
    return redirect(url_for("admin.employees"))


@admin.route("/employees/update/<int:id>", methods=["POST"])
@admin_required
def update_employee(id):
    employee = db.get_or_404(Employee, id)
    data, error = _employee_form_data()
    if error:
        flash(error, "error")
    else:
        for key, value in data.items():
            setattr(employee, key, value)
        db.session.commit()
        flash(f"Đã cập nhật nhân viên {employee.name}.", "success")
    return redirect(url_for("admin.employees"))


@admin.route("/employees/delete/<int:id>", methods=["POST"])
@admin_required
def delete_employee(id):
    employee = db.get_or_404(Employee, id)
    db.session.delete(employee)
    db.session.commit()
    flash(f"Đã xoá nhân viên {employee.name}.", "success")
    return redirect(url_for("admin.employees"))


# --------------------------------------------------------------------------- user accounts
@admin.route("/users", methods=["GET"])
@admin_required
def users():
    return render_template(
        "staff/users.html", users=User.query.order_by(User.username.asc()).all(), roles=ROLES
    )


@admin.route("/users/add", methods=["POST"])
@admin_required
def add_user():
    username = request.form.get("username", "").strip()
    full_name = _normalize_name(request.form.get("full_name")) or None
    password = request.form.get("password", "")
    role = request.form.get("role", "staff")
    if not username or len(username) > 50 or not username.replace("_", "").replace(".", "").isalnum():
        flash("Tên đăng nhập chỉ gồm chữ, số, dấu chấm hoặc gạch dưới.", "error")
    elif len(password) < 6:
        flash("Mật khẩu phải có ít nhất 6 ký tự.", "error")
    elif role not in ROLES:
        flash("Vai trò không hợp lệ.", "error")
    elif User.query.filter(func.lower(User.username) == username.lower()).first():
        flash(f"Tài khoản “{username}” đã tồn tại.", "error")
    else:
        user = User(username=username, full_name=full_name, role=role, is_active=True)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash(f"Đã tạo tài khoản {username}.", "success")
    return redirect(url_for("admin.users"))


def _would_remove_last_admin(user, new_role=None, new_active=None):
    if not user.is_admin or not user.is_active:
        return False
    losing_admin = (new_role is not None and new_role != "admin") or new_active is False
    if not losing_admin:
        return False
    return User.query.filter_by(role="admin", is_active=True).count() <= 1


@admin.route("/users/update/<int:id>", methods=["POST"])
@admin_required
def update_user(id):
    user = db.get_or_404(User, id)
    role = request.form.get("role", user.role)
    is_active = request.form.get("is_active") in ("1", "on", "true")
    new_password = request.form.get("password", "")

    if role not in ROLES:
        flash("Vai trò không hợp lệ.", "error")
    elif user.id == g.user.id and (role != user.role or not is_active):
        flash("Bạn không thể tự đổi vai trò hoặc khoá tài khoản của chính mình.", "error")
    elif _would_remove_last_admin(user, new_role=role, new_active=is_active):
        flash("Hệ thống cần ít nhất một quản trị viên đang hoạt động.", "error")
    elif new_password and len(new_password) < 6:
        flash("Mật khẩu mới phải có ít nhất 6 ký tự.", "error")
    else:
        user.full_name = _normalize_name(request.form.get("full_name")) or None
        user.role = role
        user.is_active = is_active
        if new_password:
            user.set_password(new_password)
        db.session.commit()
        flash(f"Đã cập nhật tài khoản {user.username}.", "success")
    return redirect(url_for("admin.users"))
