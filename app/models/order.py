import secrets
from datetime import datetime

from app import db

ORDER_STATUSES = {
    "pending": "Chờ xác nhận",
    "preparing": "Đang pha chế",
    "served": "Đã phục vụ",
    "paid": "Đã thanh toán",
    "cancelled": "Đã huỷ",
    "merged": "Đã gộp",
}
ACTIVE_STATUSES = ("pending", "preparing", "served")

# Status changes staff are allowed to make.
TRANSITIONS = {
    "pending": ("preparing", "paid", "cancelled"),
    "preparing": ("served", "paid", "cancelled"),
    "served": ("paid", "cancelled"),
    "paid": (),
    "cancelled": (),
    "merged": (),
}


def generate_public_code():
    return secrets.token_urlsafe(9)


class Order(db.Model):
    __tablename__ = "order"

    id = db.Column(db.Integer, primary_key=True)
    table_id = db.Column(db.Integer, nullable=False)
    total_price = db.Column(db.Float, nullable=False, default=0)
    status = db.Column(db.String(50), nullable=False, default="pending")
    note = db.Column(db.String(255))
    source = db.Column(db.String(20), default="staff")  # staff | customer
    created_by = db.Column(db.String(50))
    # Unguessable code used in customer-facing URLs instead of the numeric id.
    public_code = db.Column(db.String(32), unique=True, default=generate_public_code)
    created_at = db.Column(db.DateTime, default=datetime.now, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    paid_at = db.Column(db.DateTime)
    # How many times items were ordered into this order (1 = single submission; >1 = "gọi thêm" merged in).
    rounds = db.Column(db.Integer, nullable=False, default=1)

    details = db.relationship(
        "OrderDetail",
        backref="order",
        cascade="all, delete-orphan",
        order_by="OrderDetail.id",
    )

    @property
    def status_label(self):
        return ORDER_STATUSES.get(self.status, self.status)

    @property
    def is_active(self):
        return self.status in ACTIVE_STATUSES

    @property
    def is_editable(self):
        return self.status == "pending"

    @property
    def customer_can_modify(self):
        """Customers may change/cancel only a single-round order that has not been started yet.
        A merged order may contain items ordered by other people at the table – staff handle it."""
        return self.status == "pending" and (self.rounds or 1) == 1

    def add_item(self, product, quantity, max_quantity=99, unit_price=None, note=None):
        """Add a product. Merges into an existing line only when product, price AND note are the same
        (one "Cà phê sữa – ít đá" and one plain "Cà phê sữa" stay two lines for the bar).
        unit_price defaults to the current menu price (pass the old price when moving lines)."""
        from app.models.order_detail import OrderDetail, clean_item_note

        price = (product.price if unit_price is None else unit_price) or 0
        note = clean_item_note(note)
        for detail in self.details:
            if (detail.product_id == product.id and (detail.unit_price or 0) == price
                    and (detail.note or None) == note):
                detail.quantity = min((detail.quantity or 0) + quantity, max_quantity)
                return detail
        detail = OrderDetail(product=product, quantity=min(quantity, max_quantity), unit_price=price, note=note)
        self.details.append(detail)
        return detail

    @property
    def item_count(self):
        return sum(d.quantity or 0 for d in self.details)

    def allowed_transitions(self):
        return TRANSITIONS.get(self.status, ())

    def can_transition(self, new_status):
        return new_status in self.allowed_transitions()

    def recalculate_total(self):
        self.total_price = sum(d.line_total for d in self.details)
        return self.total_price

    def to_dict(self, with_items=False):
        data = {
            "id": self.id,
            "code": self.public_code,
            "table_id": self.table_id,
            "total_price": self.total_price or 0,
            "status": self.status,
            "status_label": self.status_label,
            "note": self.note or "",
            "source": self.source or "staff",
            "created_at": self.created_at.strftime("%H:%M %d/%m/%Y") if self.created_at else "",
            "item_count": self.item_count,
            "rounds": self.rounds or 1,
        }
        if with_items:
            data["items"] = [d.to_dict() for d in self.details]
        return data
