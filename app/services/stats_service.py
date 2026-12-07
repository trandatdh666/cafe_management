from datetime import date, datetime, time, timedelta

from sqlalchemy import func

from app import db
from app.models.order import ACTIVE_STATUSES, Order
from app.models.order_detail import OrderDetail
from app.models.product import Product


def _day_range(day):
    start = datetime.combine(day, time.min)
    return start, start + timedelta(days=1)


def _paid_sum(start, end):
    value = (
        db.session.query(func.coalesce(func.sum(Order.total_price), 0))
        .filter(Order.status == "paid", Order.paid_at >= start, Order.paid_at < end)
        .scalar()
    )
    return float(value or 0)


def overview():
    today = date.today()
    start, end = _day_range(today)
    y_start, y_end = _day_range(today - timedelta(days=1))

    revenue_today = _paid_sum(start, end)
    revenue_yesterday = _paid_sum(y_start, y_end)
    orders_today = Order.query.filter(
        Order.created_at >= start, Order.created_at < end, Order.status.notin_(("cancelled", "merged"))
    ).count()
    paid_today = Order.query.filter(
        Order.status == "paid", Order.paid_at >= start, Order.paid_at < end
    ).count()
    active_orders = Order.query.filter(Order.status.in_(ACTIVE_STATUSES)).count()
    unpaid_value = (
        db.session.query(func.coalesce(func.sum(Order.total_price), 0))
        .filter(Order.status.in_(ACTIVE_STATUSES))
        .scalar()
    )
    total_paid = (
        db.session.query(func.coalesce(func.sum(Order.total_price), 0))
        .filter(Order.status == "paid")
        .scalar()
    )

    change = None
    if revenue_yesterday:
        change = round((revenue_today - revenue_yesterday) / revenue_yesterday * 100, 1)

    return {
        "revenue_today": revenue_today,
        "revenue_yesterday": revenue_yesterday,
        "revenue_change": change,
        "orders_today": orders_today,
        "paid_today": paid_today,
        "avg_order_value": revenue_today / paid_today if paid_today else 0,
        "active_orders": active_orders,
        "unpaid_value": float(unpaid_value or 0),
        "total_paid_revenue": float(total_paid or 0),
        "total_orders": Order.query.count(),
    }


def revenue_by_day(days=7):
    days = max(1, min(int(days), 90))
    today = date.today()
    first_day = today - timedelta(days=days - 1)
    start = datetime.combine(first_day, time.min)

    totals = {first_day + timedelta(days=i): 0.0 for i in range(days)}
    counts = dict.fromkeys(totals, 0)
    rows = (
        db.session.query(Order.paid_at, Order.total_price)
        .filter(Order.status == "paid", Order.paid_at >= start)
        .all()
    )
    for paid_at, total in rows:
        day = paid_at.date()
        if day in totals:
            totals[day] += float(total or 0)
            counts[day] += 1

    return [
        {"date": d.isoformat(), "label": d.strftime("%d/%m"), "revenue": totals[d], "orders": counts[d]}
        for d in sorted(totals)
    ]


def _range_bounds(start_day, end_day):
    return datetime.combine(start_day, time.min), datetime.combine(end_day + timedelta(days=1), time.min)


def _period_totals(start_day, end_day):
    start, end = _range_bounds(start_day, end_day)
    paid = Order.query.filter(Order.status == "paid", Order.paid_at >= start, Order.paid_at < end).all()
    return paid, sum(float(o.total_price or 0) for o in paid)


def report(start_day, end_day):
    """Everything the manager page shows for the inclusive date range [start_day, end_day]."""
    if end_day < start_day:
        start_day, end_day = end_day, start_day
    start, end = _range_bounds(start_day, end_day)
    days = (end_day - start_day).days + 1

    paid_orders, revenue = _period_totals(start_day, end_day)
    _, prev_revenue = _period_totals(start_day - timedelta(days=days), start_day - timedelta(days=1))

    created = Order.query.filter(
        Order.created_at >= start, Order.created_at < end, Order.status != "merged"
    ).all()
    cancelled = [o for o in created if o.status == "cancelled"]

    by_day = {start_day + timedelta(days=i): {"revenue": 0.0, "orders": 0} for i in range(days)}
    by_hour = [{"hour": h, "revenue": 0.0, "orders": 0} for h in range(24)]
    by_source = {}
    for o in paid_orders:
        total = float(o.total_price or 0)
        day = o.paid_at.date()
        if day in by_day:
            by_day[day]["revenue"] += total
            by_day[day]["orders"] += 1
        by_hour[o.paid_at.hour]["revenue"] += total
        by_hour[o.paid_at.hour]["orders"] += 1
        key = "Khách tự gọi (QR)" if o.source == "customer" else (o.created_by or "Nhân viên")
        entry = by_source.setdefault(key, {"name": key, "orders": 0, "revenue": 0.0})
        entry["orders"] += 1
        entry["revenue"] += total

    item_rows = (
        db.session.query(
            Product.id,
            Product.name,
            Product.category,
            func.sum(OrderDetail.quantity),
            func.sum(OrderDetail.quantity * OrderDetail.unit_price),
        )
        .join(OrderDetail, OrderDetail.product_id == Product.id)
        .join(Order, Order.id == OrderDetail.order_id)
        .filter(Order.status == "paid", Order.paid_at >= start, Order.paid_at < end)
        .group_by(Product.id, Product.name, Product.category)
        .all()
    )
    products = [
        {"id": pid, "name": name, "category": cat or "Khác", "qty": int(qty or 0), "revenue": float(rev or 0)}
        for pid, name, cat, qty, rev in item_rows
    ]
    categories = {}
    for p in products:
        c = categories.setdefault(p["category"], {"name": p["category"], "qty": 0, "revenue": 0.0})
        c["qty"] += p["qty"]
        c["revenue"] += p["revenue"]

    change = None
    if prev_revenue:
        change = round((revenue - prev_revenue) / prev_revenue * 100, 1)

    return {
        "start": start_day.isoformat(),
        "end": end_day.isoformat(),
        "days": days,
        "revenue": revenue,
        "prev_revenue": prev_revenue,
        "revenue_change": change,
        "paid_orders": len(paid_orders),
        "avg_order_value": revenue / len(paid_orders) if paid_orders else 0,
        "items_sold": sum(p["qty"] for p in products),
        "created_orders": len(created),
        "cancelled_orders": len(cancelled),
        "cancel_rate": round(len(cancelled) / len(created) * 100, 1) if created else 0,
        "unpaid_active": sum(1 for o in created if o.status in ACTIVE_STATUSES),
        "by_day": [
            {"date": d.isoformat(), "label": d.strftime("%d/%m"), **v} for d, v in sorted(by_day.items())
        ],
        "by_hour": by_hour,
        "by_category": sorted(categories.values(), key=lambda c: -c["revenue"]),
        "top_products": sorted(products, key=lambda p: (-p["qty"], -p["revenue"]))[:10],
        "by_source": sorted(by_source.values(), key=lambda s: -s["revenue"]),
    }


def paid_orders_on(day):
    """Orders paid on this calendar day (what makes up the day's revenue), in payment order."""
    start, end = _range_bounds(day, day)
    return (
        Order.query.filter(Order.status == "paid", Order.paid_at >= start, Order.paid_at < end)
        .order_by(Order.paid_at.asc(), Order.id.asc())
        .all()
    )


def orders_in_range(start_day, end_day):
    start, end = _range_bounds(min(start_day, end_day), max(start_day, end_day))
    return (
        Order.query.filter(Order.created_at >= start, Order.created_at < end)
        .order_by(Order.created_at.asc())
        .all()
    )


def top_products(limit=5, days=30):
    start = datetime.combine(date.today() - timedelta(days=days - 1), time.min)
    rows = (
        db.session.query(
            Product.id,
            Product.name,
            func.sum(OrderDetail.quantity).label("qty"),
            func.sum(OrderDetail.quantity * OrderDetail.unit_price).label("revenue"),
        )
        .join(OrderDetail, OrderDetail.product_id == Product.id)
        .join(Order, Order.id == OrderDetail.order_id)
        .filter(Order.status == "paid", Order.created_at >= start)
        .group_by(Product.id, Product.name)
        .order_by(func.sum(OrderDetail.quantity).desc())
        .limit(limit)
        .all()
    )
    return [
        {"id": pid, "name": name, "qty": int(qty or 0), "revenue": float(revenue or 0)}
        for pid, name, qty, revenue in rows
    ]
