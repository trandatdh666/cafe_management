import sqlite3

import pytest

from app import create_app, db
from app.models import ACTIVE_STATUSES, Order, Product, User
from tests.conftest import get_csrf, login


# --------------------------------------------------------------------------- pages
@pytest.mark.parametrize("url", ["/", "/menu", "/login"])
def test_public_pages(client, url):
    assert client.get(url).status_code == 200


def test_legacy_customer_menu_redirects(client):
    resp = client.get("/customer/menu?table=3")
    assert resp.status_code == 302
    assert "/menu?table=3" in resp.headers["Location"]


@pytest.mark.parametrize(
    "url",
    ["/dashboard", "/orders", "/orders/new", "/chat", "/products", "/employees", "/users", "/account/password"],
)
def test_staff_pages_require_login(client, url):
    resp = client.get(url)
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


@pytest.mark.parametrize(
    "url",
    ["/dashboard", "/orders", "/orders/new", "/chat", "/products", "/employees", "/users",
     "/account/password", "/api/stats?days=30", "/api/orders/active", "/api/chat/threads"],
)
def test_admin_pages_render(admin_client, url):
    assert admin_client.get(url).status_code == 200


def test_staff_cannot_open_admin_pages(staff_client):
    assert staff_client.get("/dashboard").status_code == 200
    for url in ["/products", "/employees", "/users", "/manage", "/manage/export.csv", "/api/stats"]:
        assert staff_client.get(url).status_code == 403, url


def test_staff_dashboard_shows_only_todays_revenue(staff_client):
    html = staff_client.get("/dashboard").get_data(as_text=True)
    assert "Doanh thu hôm nay" in html          # today: allowed
    assert "Tổng doanh thu" not in html          # all-time: managers only
    assert 'id="revenueChart"' not in html       # multi-day chart: managers only
    assert "Trang quản lý" not in html


def test_staff_daily_report_is_locked_to_today(staff_client, app):
    from datetime import date

    today = date.today()
    html = staff_client.get("/reports/daily?date=2020-01-01").get_data(as_text=True)
    assert today.strftime("%d/%m/%Y") in html
    assert "01/01/2020" not in html
    assert "Xem ngày khác" not in html  # no date picker for staff

    resp = staff_client.get("/reports/daily.csv?date=2020-01-01")
    assert resp.status_code == 200
    assert f"doanh-thu_{today.isoformat()}.csv" in resp.headers["Content-Disposition"]
    text = resp.data.decode("utf-8")
    assert "BÁO CÁO DOANH THU NGÀY" in text and today.strftime("%d/%m/%Y") in text

    with app.app_context():
        from app.services.stats_service import report
        revenue = round(report(today, today)["revenue"])
    assert f"Doanh thu (VND),{revenue}" in text


def test_manager_daily_report_any_day(admin_client):
    from datetime import date, timedelta

    day = date.today() - timedelta(days=3)
    html = admin_client.get(f"/reports/daily?date={day.isoformat()}").get_data(as_text=True)
    assert day.strftime("%d/%m/%Y") in html
    resp = admin_client.get(f"/reports/daily.csv?date={day.isoformat()}")
    assert f"doanh-thu_{day.isoformat()}.csv" in resp.headers["Content-Disposition"]


def test_daily_report_requires_login(client):
    assert client.get("/reports/daily").status_code == 302
    assert client.get("/reports/daily.csv").status_code == 302


def test_staff_login_lands_on_dashboard(client):
    resp = login(client, "staff", "staff123")
    assert resp.headers["Location"].endswith("/dashboard")


@pytest.mark.parametrize("query", ["", "?range=today", "?range=yesterday", "?range=7d", "?range=30d",
                                   "?range=month", "?range=last_month", "?from=2020-01-01&to=2020-01-31",
                                   "?from=2030-05-10&to=2030-05-01", "?from=sai-ngay"])
def test_manage_page_renders(admin_client, query):
    resp = admin_client.get("/manage" + query)
    assert resp.status_code == 200
    assert "Trang quản lý" in resp.get_data(as_text=True)


def test_manage_report_numbers(app):
    from datetime import date, timedelta
    from app.services.stats_service import report

    with app.app_context():
        today = date.today()
        r = report(today - timedelta(days=6), today)
        paid = [o for o in Order.query.filter_by(status="paid").all()
                if o.paid_at and today - timedelta(days=6) <= o.paid_at.date() <= today]
        assert r["paid_orders"] == len(paid)
        assert round(r["revenue"]) == round(sum(o.total_price for o in paid))
        assert round(sum(d["revenue"] for d in r["by_day"])) == round(r["revenue"])
        assert round(sum(h["revenue"] for h in r["by_hour"])) == round(r["revenue"])
        assert round(sum(c["revenue"] for c in r["by_category"])) == round(r["revenue"])
        assert round(sum(s["revenue"] for s in r["by_source"])) == round(r["revenue"])
        assert len(r["by_day"]) == 7


def test_manage_export_csv(admin_client):
    resp = admin_client.get("/manage/export.csv?range=30d")
    assert resp.status_code == 200
    assert resp.mimetype == "text/csv"
    text = resp.data.decode("utf-8")
    assert text.startswith("﻿Mã đơn")
    assert len(text.strip().splitlines()) > 1


def test_404_page(client):
    resp = client.get("/khong-ton-tai")
    assert resp.status_code == 404
    assert "Không tìm thấy" in resp.get_data(as_text=True)


# --------------------------------------------------------------------------- auth
def test_login_wrong_password(client):
    assert login(client, "admin", "sai").status_code == 401


def test_passwords_are_hashed(app):
    with app.app_context():
        user = User.query.filter_by(username="admin").first()
        assert user.password.startswith(("scrypt:", "pbkdf2:"))
        assert user.check_password("admin123")


def test_login_throttled_after_failures(client):
    for _ in range(5):
        login(client, "staff", "wrong")
    assert login(client, "staff", "staff123").status_code == 429


def test_post_without_csrf_rejected(admin_client, app):
    with app.app_context():
        product_count = Product.query.count()
    resp = admin_client.post("/products/add", data={"name": "X", "price": "10000", "category": "Khác"})
    assert resp.status_code == 302
    with app.app_context():
        assert Product.query.count() == product_count


def test_logout_requires_post(admin_client):
    assert admin_client.get("/logout").status_code == 405
    token = get_csrf(admin_client, "/dashboard")
    admin_client.post("/logout", data={"csrf_token": token})
    assert admin_client.get("/dashboard").status_code == 302


def test_change_password(admin_client, app):
    token = get_csrf(admin_client, "/account/password")
    admin_client.post(
        "/account/password",
        data={"csrf_token": token, "current_password": "admin123", "new_password": "newpass1", "confirm_password": "newpass1"},
    )
    with app.app_context():
        assert User.query.filter_by(username="admin").first().check_password("newpass1")


def test_open_redirect_blocked(client):
    token = get_csrf(client)
    resp = client.post(
        "/login",
        data={"username": "admin", "password": "admin123", "csrf_token": token, "next": "//evil.com"},
    )
    assert resp.headers["Location"].endswith("/manage")  # managers land on their own page


# --------------------------------------------------------------------------- orders
def _first_products(app, n=2):
    with app.app_context():
        return [(p.id, p.price) for p in Product.query.filter_by(is_available=True).order_by(Product.id).limit(n)]


def test_staff_creates_and_pays_order(admin_client, app):
    (p1, price1), (p2, price2) = _first_products(app)
    token = get_csrf(admin_client, "/orders/new")
    resp = admin_client.post(
        "/orders/create",
        data={"csrf_token": token, "table": "4", "note": "ít đá", "product_id": [p1, p2, p1], "quantity": ["1", "2", "1"]},
    )
    assert resp.status_code == 302
    order_id = int(resp.headers["Location"].rstrip("/").split("/")[-1])

    with app.app_context():
        order = db.session.get(Order, order_id)
        assert order.total_price == price1 * 2 + price2 * 2
        assert order.status == "pending"
        assert order.note == "ít đá"

    # Price change must not alter existing orders.
    with app.app_context():
        db.session.get(Product, p1).price = 999999
        db.session.commit()

    for status in ("preparing", "served", "paid"):
        admin_client.post(f"/orders/{order_id}/status", data={"csrf_token": token, "status": status})

    with app.app_context():
        order = db.session.get(Order, order_id)
        assert order.status == "paid"
        assert order.paid_at is not None
        assert order.total_price == price1 * 2 + price2 * 2

    # Paid orders cannot go back.
    admin_client.post(f"/orders/{order_id}/status", data={"csrf_token": token, "status": "pending"})
    with app.app_context():
        assert db.session.get(Order, order_id).status == "paid"

    pdf = admin_client.get(f"/invoice/{order_id}")
    assert pdf.status_code == 200
    assert pdf.mimetype == "application/pdf"
    assert pdf.data.startswith(b"%PDF")


def test_order_validation(admin_client, app):
    token = get_csrf(admin_client, "/orders/new")
    (pid, _), = _first_products(app, 1)
    before = None
    with app.app_context():
        before = Order.query.count()
    admin_client.post("/orders/create", data={"csrf_token": token, "table": "0", "product_id": pid, "quantity": "1"})
    admin_client.post("/orders/create", data={"csrf_token": token, "table": "2"})
    admin_client.post("/orders/create", data={"csrf_token": token, "table": "999", "product_id": pid, "quantity": "1"})
    with app.app_context():
        assert Order.query.count() == before


def test_unavailable_product_rejected(client, app):
    with app.app_context():
        product = Product.query.first()
        product.is_available = False
        db.session.commit()
        pid = product.id
    token = get_csrf(client, "/menu")
    resp = client.post(
        "/customer/order",
        json={"table": 2, "items": [{"product_id": pid, "quantity": 1}]},
        headers={"X-CSRFToken": token},
    )
    assert resp.status_code == 400
    assert "tạm hết" in resp.get_json()["error"]


def _customer_order(client, table, items):
    token = get_csrf(client, "/menu")
    return client.post(
        "/customer/order",
        json={"table": table, "items": [{"product_id": p, "quantity": q} for p, q in items]},
        headers={"X-CSRFToken": token},
    )


def _customer_order_with(client, table, items, my_orders):
    token = get_csrf(client, "/menu")
    return client.post(
        "/customer/order",
        json={"table": table, "my_orders": my_orders,
              "items": [{"product_id": p, "quantity": q} for p, q in items]},
        headers={"X-CSRFToken": token},
    )


def test_new_customer_never_joins_previous_customers_order(app):
    """A new customer at a table that still has someone else's unpaid order gets their OWN order."""
    (p1, price1), (p2, price2) = _first_products(app)
    old_customer = app.test_client()
    old = _customer_order(old_customer, 4, [(p1, 1)]).get_json()["order"]

    new_customer = app.test_client()
    # The menu must not reveal the other order to the new device.
    assert new_customer.get("/api/table/4/open").get_json() == {"open": False}
    data = _customer_order(new_customer, 4, [(p2, 2)]).get_json()
    assert data["merged"] is False
    assert data["order"]["id"] != old["id"]
    with app.app_context():
        assert {d.product_id: d.quantity for d in db.session.get(Order, old["id"]).details} == {p1: 1}
        mine = db.session.get(Order, data["order"]["id"])
        assert {d.product_id: d.quantity for d in mine.details} == {p2: 2}


def test_same_customer_reorder_adds_to_own_order(app):
    (p1, price1), (p2, price2) = _first_products(app)
    customer = app.test_client()
    first = _customer_order(customer, 8, [(p1, 1)]).get_json()["order"]
    with app.app_context():
        db.session.get(Order, first["id"]).status = "served"
        db.session.commit()

    status = customer.get(f"/api/table/8/open?codes={first['code']}").get_json()
    assert status["open"] is True and status["code"] == first["code"]

    data = _customer_order_with(customer, 8, [(p1, 2), (p2, 1)], [first["code"]]).get_json()
    assert data["merged"] is True and data["order"]["id"] == first["id"]
    with app.app_context():
        order = db.session.get(Order, first["id"])
        assert {d.product_id: d.quantity for d in order.details} == {p1: 3, p2: 1}
        assert order.rounds == 2 and order.status == "pending"
        assert order.total_price == price1 * 3 + price2
        assert order.customer_can_modify is False

    # Somebody else's code for another table is ignored.
    data = _customer_order_with(app.test_client(), 9, [(p1, 1)], [first["code"]]).get_json()
    assert data["merged"] is False


def test_staff_pos_adds_to_table_open_order(admin_client, app):
    (p1, price1), = _first_products(app, 1)
    token = get_csrf(admin_client, "/orders/new")
    ids = []
    for _ in range(2):
        r = admin_client.post("/orders/create", data={"csrf_token": token, "table": "10", "product_id": [p1], "quantity": ["1"]})
        ids.append(int(r.headers["Location"].rstrip("/").split("/")[-1]))
    assert ids[0] == ids[1]
    with app.app_context():
        order = db.session.get(Order, ids[0])
        assert order.rounds == 2 and {d.product_id: d.quantity for d in order.details} == {p1: 2}


def test_staff_can_force_separate_order(admin_client, app):
    (p1, _), = _first_products(app, 1)
    token = get_csrf(admin_client, "/orders/new")
    ids = []
    for separate in ("", "1"):
        data = {"csrf_token": token, "table": "11", "product_id": [p1], "quantity": ["1"]}
        if separate:
            data["separate"] = "1"
        r = admin_client.post("/orders/create", data=data)
        ids.append(int(r.headers["Location"].rstrip("/").split("/")[-1]))
    assert ids[0] != ids[1]


def test_merge_existing_open_orders_of_a_table(admin_client, app):
    (p1, price1), (p2, price2) = _first_products(app)
    token = get_csrf(admin_client, "/orders/new")
    ids = []
    for pid in (p1, p2, p1):
        r = admin_client.post("/orders/create", data={"csrf_token": token, "table": "12", "separate": "1",
                                                      "product_id": [pid], "quantity": ["1"]})
        ids.append(int(r.headers["Location"].rstrip("/").split("/")[-1]))

    page = admin_client.get(f"/orders/{ids[0]}").get_data(as_text=True)
    assert "đang có 3 đơn chưa thanh toán" in page

    admin_client.post(f"/orders/{ids[0]}/merge", data={"csrf_token": token})
    with app.app_context():
        target = db.session.get(Order, ids[0])
        assert {d.product_id: d.quantity for d in target.details} == {p1: 2, p2: 1}
        assert target.total_price == price1 * 2 + price2
        for other in ids[1:]:
            o = db.session.get(Order, other)
            assert o.status == "merged" and o.total_price == 0 and not o.details
        open_ids = [o.id for o in Order.query.filter(Order.table_id == 12, Order.status.in_(ACTIVE_STATUSES))]
        assert open_ids == [ids[0]]


def test_table_open_order_apis(admin_client, app):
    with app.app_context():
        busy = Order.query.filter(Order.status.in_(ACTIVE_STATUSES)).first().table_id
    staff_view = admin_client.get(f"/api/tables/{busy}/open-order").get_json()
    assert staff_view["order"] is not None
    # Without the device's own codes, customers learn nothing about other orders.
    assert app.test_client().get(f"/api/table/{busy}/open").get_json() == {"open": False}


def test_dashboard_flags_stale_open_orders(admin_client, app):
    from datetime import datetime, timedelta

    with app.app_context():
        order = Order.query.filter(Order.status.in_(ACTIVE_STATUSES)).first()
        order.created_at = datetime.now() - timedelta(hours=10)
        db.session.commit()
        oid = order.id
    html = admin_client.get("/dashboard").get_data(as_text=True)
    assert "đã mở hơn 4 giờ mà chưa thanh toán" in html
    assert f"/orders/{oid}" in html


def test_item_notes_from_pos_keep_separate_lines(admin_client, app):
    (p1, price1), = _first_products(app, 1)
    token = get_csrf(admin_client, "/orders/new")
    r = admin_client.post("/orders/create", data={
        "csrf_token": token, "table": "13", "note": "mang ra cùng lúc",
        "product_id": [p1, p1, p1], "quantity": ["1", "2", "1"],
        "item_note": ["ít đá", "", "  ít   đá "],
    })
    oid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    with app.app_context():
        order = db.session.get(Order, oid)
        lines = sorted((d.note or "", d.quantity) for d in order.details)
        assert lines == [("", 2), ("ít đá", 2)]  # same note merged, different note separate
        assert order.note == "mang ra cùng lúc"
        assert order.total_price == price1 * 4

    page = admin_client.get(f"/orders/{oid}").get_data(as_text=True)
    assert 'value="ít đá"' in page and "mang ra cùng lúc" in page
    assert admin_client.get(f"/invoice/{oid}").status_code == 200


def test_customer_item_notes_and_editing(app):
    (p1, _), (p2, _) = _first_products(app)
    c = app.test_client()
    token = get_csrf(c, "/menu")
    data = c.post("/customer/order", headers={"X-CSRFToken": token}, json={
        "table": 14, "note": "dị ứng đậu phộng",
        "items": [{"product_id": p1, "quantity": 1, "note": "không đường"}, {"product_id": p2, "quantity": 1}],
    }).get_json()
    code = data["order"]["code"]
    with app.app_context():
        order = Order.query.filter_by(public_code=code).first()
        notes = {d.product_id: d.note for d in order.details}
        assert notes == {p1: "không đường", p2: None}
        ids = [d.id for d in order.details]
    page = c.get(f"/order/{code}").get_data(as_text=True)
    assert "không đường" in page and "dị ứng đậu phộng" in page

    # Customer edits notes while the order is still pending.
    c.post(f"/order/{code}/update", data={
        "csrf_token": token, "detail_id": ids, "quantity": ["1", "1"],
        "detail_note": ["ít đá", "nóng"], "note": "mang ra cùng lúc",
    })
    with app.app_context():
        order = Order.query.filter_by(public_code=code).first()
        assert sorted(d.note for d in order.details) == ["nóng", "ít đá"]
        assert order.note == "mang ra cùng lúc"


def test_staff_edits_notes_and_paid_order_is_locked(admin_client, app):
    (p1, _), = _first_products(app, 1)
    token = get_csrf(admin_client, "/orders/new")
    r = admin_client.post("/orders/create", data={"csrf_token": token, "table": "17", "product_id": [p1], "quantity": ["1"]})
    oid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    with app.app_context():
        did = db.session.get(Order, oid).details[0].id

    admin_client.post(f"/orders/{oid}/items", data={"csrf_token": token, "detail_id": [did], "quantity": ["2"], "detail_note": ["ít ngọt"]})
    admin_client.post(f"/orders/{oid}/note", data={"csrf_token": token, "note": "khách quen"})
    with app.app_context():
        order = db.session.get(Order, oid)
        assert order.details[0].note == "ít ngọt" and order.details[0].quantity == 2
        assert order.note == "khách quen"

    admin_client.post(f"/pay/{oid}", data={"csrf_token": token})
    admin_client.post(f"/orders/{oid}/note", data={"csrf_token": token, "note": "sửa sau khi trả tiền"})
    with app.app_context():
        assert db.session.get(Order, oid).note == "khách quen"

    csv_text = admin_client.get("/manage/export.csv?range=today").data.decode("utf-8")
    assert "(ít ngọt)" in csv_text and "khách quen" in csv_text


def test_customer_order_flow(client, app):
    (p1, price1), (p2, price2) = _first_products(app)
    token = get_csrf(client, "/menu")
    resp = client.post(
        "/customer/order",
        json={"table": 7, "note": "ít ngọt", "items": [{"product_id": p1, "quantity": 2}, {"product_id": p2, "quantity": 1}]},
        headers={"X-CSRFToken": token},
    )
    assert resp.status_code == 201
    data = resp.get_json()
    code = data["order"]["code"]
    assert data["order"]["total_price"] == price1 * 2 + price2
    assert data["url"] == f"/order/{code}"

    page = client.get(f"/order/{code}")
    assert page.status_code == 200
    assert "Quán đã nhận đơn" in page.get_data(as_text=True)

    # Numeric ids are not accepted for customer pages.
    assert client.get(f"/order/{data['order']['id']}").status_code == 404

    with app.app_context():
        order = Order.query.filter_by(public_code=code).first()
        detail_ids = [d.id for d in order.details]
    client.post(
        f"/order/{code}/update",
        data={"csrf_token": token, "detail_id": detail_ids, "quantity": ["1", "0"]},
    )
    with app.app_context():
        order = Order.query.filter_by(public_code=code).first()
        assert len(order.details) == 1
        assert order.total_price == price1

    client.post(f"/order/{code}/cancel", data={"csrf_token": token})
    with app.app_context():
        assert Order.query.filter_by(public_code=code).first().status == "cancelled"


def test_customer_cannot_cancel_after_preparing(admin_client, app):
    with app.app_context():
        order = Order.query.filter_by(status="preparing").first()
        code = order.public_code
    token = get_csrf(admin_client, "/menu")
    admin_client.post(f"/order/{code}/cancel", data={"csrf_token": token})
    with app.app_context():
        assert Order.query.filter_by(public_code=code).first().status == "preparing"


def test_customer_json_order_requires_csrf(client):
    client.get("/menu")
    resp = client.post("/customer/order", json={"table": 1, "items": [{"product_id": 1, "quantity": 1}]})
    assert resp.status_code == 400


# --------------------------------------------------------------------------- admin CRUD
def test_product_crud(admin_client, app):
    token = get_csrf(admin_client, "/products")
    admin_client.post("/products/add", data={"csrf_token": token, "name": "Cà phê dừa", "price": "45000", "category": "Cà phê", "is_available": "1"})
    admin_client.post("/products/add", data={"csrf_token": token, "name": "cà phê  DỪA", "price": "45000", "category": "Cà phê"})
    with app.app_context():
        matches = Product.query.filter(Product.name.ilike("%dừa%")).all()
        assert len(matches) == 1
        pid = matches[0].id

    admin_client.post(f"/products/update/{pid}", data={"csrf_token": token, "name": "Cà phê dừa", "price": "49000.0", "category": "Cà phê"})
    with app.app_context():
        product = db.session.get(Product, pid)
        assert product.price == 49000
        assert product.is_available is False  # checkbox not sent

    admin_client.post(f"/products/{pid}/toggle", data={"csrf_token": token})
    with app.app_context():
        assert db.session.get(Product, pid).is_available is True

    admin_client.post(f"/products/delete/{pid}", data={"csrf_token": token})
    with app.app_context():
        assert db.session.get(Product, pid) is None


def test_product_used_in_order_cannot_be_deleted(admin_client, app):
    with app.app_context():
        pid = Order.query.first().details[0].product_id
    token = get_csrf(admin_client, "/products")
    admin_client.post(f"/products/delete/{pid}", data={"csrf_token": token})
    with app.app_context():
        assert db.session.get(Product, pid) is not None


def test_employee_crud(admin_client, app):
    from app.models import Employee

    token = get_csrf(admin_client, "/employees")
    admin_client.post("/employees/add", data={"csrf_token": token, "name": "Võ Thị Hoa", "role": "Pha chế", "salary": "9000000", "phone": "0909"})
    with app.app_context():
        emp = Employee.query.filter_by(name="Võ Thị Hoa").first()
        assert emp is not None
        eid = emp.id
    admin_client.post(f"/employees/update/{eid}", data={"csrf_token": token, "name": "Võ Thị Hoa", "role": "Quản lý", "salary": "12000000"})
    with app.app_context():
        assert db.session.get(Employee, eid).role == "Quản lý"
    admin_client.post(f"/employees/delete/{eid}", data={"csrf_token": token})
    with app.app_context():
        assert db.session.get(Employee, eid) is None


def test_user_management_keeps_last_admin(admin_client, app):
    token = get_csrf(admin_client, "/users")
    admin_client.post("/users/add", data={"csrf_token": token, "username": "barista", "password": "secret1", "role": "staff"})
    with app.app_context():
        assert User.query.filter_by(username="barista").first().check_password("secret1")
        admin_id = User.query.filter_by(username="admin").first().id
    # Admin cannot demote/lock themselves.
    admin_client.post(f"/users/update/{admin_id}", data={"csrf_token": token, "role": "staff", "is_active": "1"})
    with app.app_context():
        assert db.session.get(User, admin_id).role == "admin"


# --------------------------------------------------------------------------- recommendations & chat
def test_recommendations(client):
    data = client.get("/api/recommend").get_json()
    assert len(data["items"]) == 3
    token = get_csrf(client, "/menu")
    data = client.post("/api/recommend", json={"message": "ca phe"}, headers={"X-CSRFToken": token}).get_json()
    assert data["items"]
    assert all("Cà phê" == i["category"] or "cà phê" in i["name"].lower() for i in data["items"])


def test_socket_staff_receives_new_orders(app):
    from app import socketio

    flask_client = app.test_client()
    login(flask_client)
    staff = socketio.test_client(app, flask_test_client=flask_client, auth={"role": "staff"})
    staff.get_received()

    (pid, _), = _first_products(app, 1)
    token = get_csrf(flask_client, "/menu")
    flask_client.post(
        "/customer/order", json={"table": 2, "items": [{"product_id": pid, "quantity": 1}]}, headers={"X-CSRFToken": token}
    )
    events = [r["name"] for r in staff.get_received()]
    assert "order_created" in events


def _chat_events(client):
    return [r["args"][0] for r in client.get_received() if r["name"] == "chat_message"]


def _post_chat(client, url, text, csrf_page="/menu", **extra):
    token = get_csrf(client, csrf_page)
    return client.post(url, json={"message": text, **extra}, headers={"X-CSRFToken": token})


def test_customer_and_staff_chat_over_http(app):
    """Chat must work with plain HTTP only (no socket at all)."""
    customer = app.test_client()
    staff = app.test_client()
    login(staff)

    r = _post_chat(customer, "/api/chat/6", "Cho xin menu")
    assert r.status_code == 200
    first = r.get_json()["message"]
    conv = r.get_json()["conversation"]
    assert first["sender"] == "Bàn 6" and first["from_staff"] is False and first["conversation"] == conv

    # Staff polls for updates and sees it.
    updates = staff.get(f"/api/staff/chat/updates?after={first['id'] - 1}").get_json()["items"]
    assert [m["message"] for m in updates] == ["Cho xin menu"]

    r = _post_chat(staff, "/api/staff/chat/6", "Dạ có ngay", csrf_page="/chat", conversation=conv)
    assert r.status_code == 200
    assert r.get_json()["message"]["from_staff"] is True

    # Customer polls and gets the reply.
    items = customer.get(f"/api/chat/6?after={first['id']}").get_json()["items"]
    assert [(m["message"], m["from_staff"]) for m in items] == [("Dạ có ngay", True)]


def test_new_customer_at_same_table_does_not_see_previous_chat(app):
    """Customer B sits at the table after customer A: B must not see A's chat (or the replies to A)."""
    staff = app.test_client()
    login(staff)
    a = app.test_client()
    conv_a = _post_chat(a, "/api/chat/3", "Cho mình thêm đá").get_json()["conversation"]
    _post_chat(staff, "/api/staff/chat/3", "Dạ, mang ra ngay", csrf_page="/chat", conversation=conv_a)

    b = app.test_client()
    history = b.get("/api/chat/3").get_json()
    assert history == {"items": [], "conversation": None}

    conv_b = _post_chat(b, "/api/chat/3", "Cho xin hoá đơn").get_json()["conversation"]
    assert conv_b != conv_a
    _post_chat(staff, "/api/staff/chat/3", "Vâng, đợi chút ạ", csrf_page="/chat", conversation=conv_b)

    seen_by_b = [m["message"] for m in b.get("/api/chat/3").get_json()["items"]]
    seen_by_a = [m["message"] for m in a.get("/api/chat/3").get_json()["items"]]
    assert seen_by_b == ["Cho xin hoá đơn", "Vâng, đợi chút ạ"]
    assert seen_by_a == ["Cho mình thêm đá", "Dạ, mang ra ngay"]

    # Staff see two separate threads for table 3.
    threads = staff.get("/api/chat/threads").get_json()["items"]
    keys = {t["conversation"] for t in threads if t["table_id"] == 3}
    assert {conv_a, conv_b} <= keys


def test_staff_reply_needs_an_existing_conversation(app):
    staff = app.test_client()
    login(staff)
    r = _post_chat(staff, "/api/staff/chat/15", "Xin chào", csrf_page="/chat")
    assert r.status_code == 400
    other = _post_chat(app.test_client(), "/api/chat/16", "hi").get_json()["conversation"]
    # A conversation from another table cannot be used to write into table 15.
    assert _post_chat(staff, "/api/staff/chat/15", "x", csrf_page="/chat", conversation=other).status_code == 400


def test_customer_conversation_restarts_on_other_table(app):
    c = app.test_client()
    conv1 = _post_chat(c, "/api/chat/2", "bàn 2").get_json()["conversation"]
    assert c.get("/api/chat/4").get_json()["conversation"] is None
    conv2 = _post_chat(c, "/api/chat/4", "bàn 4").get_json()["conversation"]
    assert conv1 != conv2


def test_chat_send_requires_csrf(client):
    client.get("/menu")
    assert client.post("/api/chat/3", json={"message": "x"}).status_code == 400


def test_staff_send_requires_login(client):
    token = get_csrf(client, "/menu")
    r = client.post("/api/staff/chat/3", json={"message": "giả làm quán"}, headers={"X-CSRFToken": token})
    assert r.status_code in (302, 401)


def test_customer_tab_in_logged_in_browser_stays_customer(admin_client):
    """Same browser logged in as staff: the customer page endpoint still sends as the table."""
    msg = _post_chat(admin_client, "/api/chat/2", "Tính tiền").get_json()["message"]
    assert msg["sender"] == "Bàn 2"
    assert msg["from_staff"] is False


def test_chat_validation_and_rate_limit(client):
    assert _post_chat(client, "/api/chat/9999", "x").status_code == 400
    assert _post_chat(client, "/api/chat/4", "   ").status_code == 400
    codes = [_post_chat(client, "/api/chat/4", f"m{i}").status_code for i in range(10)]
    assert codes[:8] == [200] * 8
    assert 429 in codes[8:]


def test_chat_push_over_socket(app):
    """When sockets work, both sides get the message instantly – and only the right customer does."""
    from app import socketio

    staff_http = app.test_client()
    login(staff_http)
    staff_sock = socketio.test_client(app, flask_test_client=staff_http, auth={"role": "staff"})
    customer_http = app.test_client()
    conv = _post_chat(customer_http, "/api/chat/5", "Cho thêm đá").get_json()["conversation"]
    customer_sock = socketio.test_client(app, flask_test_client=customer_http)
    customer_sock.emit("join_conversation", {"conversation": conv})
    other_sock = socketio.test_client(app)  # another customer, same table, different conversation
    other_sock.emit("join_conversation", {"conversation": "khong-hop-le"})
    staff_sock.get_received(), customer_sock.get_received(), other_sock.get_received()

    _post_chat(customer_http, "/api/chat/5", "Nhanh giúp mình")
    _post_chat(staff_http, "/api/staff/chat/5", "Vâng ạ", csrf_page="/chat", conversation=conv)

    def msgs(c):
        return [r["args"][0]["message"] for r in c.get_received() if r["name"] == "chat_message"]

    assert msgs(staff_sock) == ["Nhanh giúp mình", "Vâng ạ"]
    assert msgs(customer_sock) == ["Nhanh giúp mình", "Vâng ạ"]
    assert msgs(other_sock) == []


def test_socket_without_login_is_not_staff(app):
    from app import socketio

    fake = socketio.test_client(app, auth={"role": "staff"})  # claims staff, not logged in
    fake.get_received()
    customer = app.test_client()
    _post_chat(customer, "/api/chat/7", "riêng tư")
    assert not [r for r in fake.get_received() if r["name"] == "chat_message"]


def test_qr_codes_page(admin_client, app):
    html = admin_client.get("/tables/qr").get_data(as_text=True)
    assert html.count('class="qr-svg"') == app.config["TABLE_COUNT"]
    # Opened via localhost -> QR must not point at an address phones cannot reach.
    assert "http://localhost/menu?table=1" not in html
    assert "/menu?table=1<" in html or "/menu?table=1\"" in html

    single = admin_client.get("/tables/qr?table=3&base=http://192.168.1.50:5000").get_data(as_text=True)
    assert single.count('class="qr-svg"') == 1
    assert "http://192.168.1.50:5000/menu?table=3" in single

    svg = admin_client.get("/tables/qr/4.svg?base=https://menu.example.vn")
    assert svg.mimetype == "image/svg+xml"
    assert b"<svg" in svg.data
    assert "qr-ban-4.svg" in svg.headers["Content-Disposition"]


def test_qr_codes_require_login(client):
    assert client.get("/tables/qr").status_code == 302


def test_healthz(client):
    assert client.get("/healthz").get_json() == {"ok": True}


# --------------------------------------------------------------------------- migration
def test_legacy_database_is_upgraded(tmp_path):
    path = tmp_path / "legacy.db"
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE user (id INTEGER PRIMARY KEY, username VARCHAR(50), password VARCHAR(50), role VARCHAR(20));
        CREATE TABLE employee (id INTEGER PRIMARY KEY, name VARCHAR(100), role VARCHAR(50), salary FLOAT);
        CREATE TABLE product (id INTEGER PRIMARY KEY, name VARCHAR(100), price FLOAT, category VARCHAR(50) DEFAULT 'Khac');
        CREATE TABLE "order" (id INTEGER PRIMARY KEY, table_id INTEGER, total_price FLOAT, status VARCHAR(50));
        CREATE TABLE order_detail (id INTEGER PRIMARY KEY, order_id INTEGER, product_id INTEGER, quantity INTEGER);
        INSERT INTO user VALUES (1, 'admin', 'admin123', 'admin'), (2, 'admin', 'admin123', 'admin');
        INSERT INTO product VALUES (1, 'Ca phe den', 25000, 'Ca phe');
        INSERT INTO "order" VALUES (1, 3, 50000, 'paid');
        INSERT INTO order_detail VALUES (1, 1, 1, 2);
        INSERT INTO order_detail VALUES (2, 1, 1, 1);
        """
    )
    con.commit()
    con.close()

    app = create_app({"TESTING": True, "SECRET_KEY": "x", "SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}"})
    with app.app_context():
        users = User.query.all()
        assert len(users) == 1 and users[0].check_password("admin123")
        assert db.session.get(Product, 1).category == "Cà phê"
        order = db.session.get(Order, 1)
        assert order.public_code and order.paid_at is not None
        assert order.details[0].unit_price == 25000
        assert len(order.details) == 1 and order.details[0].quantity == 3  # duplicate lines merged
        db.session.remove()
        db.engine.dispose()
