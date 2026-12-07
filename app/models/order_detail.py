from app import db

MAX_ITEM_NOTE = 120


def clean_item_note(raw):
    """Normalise a per-item note ("ít đá, ít ngọt"); empty -> None."""
    return " ".join(str(raw or "").split())[:MAX_ITEM_NOTE] or None


class OrderDetail(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    # Price at the time of ordering, so later price changes do not alter old orders.
    unit_price = db.Column(db.Float, nullable=False, default=0)
    # Per-item request, e.g. "ít đá, 50% đường". Same product with a different note = separate line.
    note = db.Column(db.String(MAX_ITEM_NOTE))

    product = db.relationship("Product", lazy="joined")

    @property
    def product_name(self):
        return self.product.name if self.product else f"Món #{self.product_id}"

    @property
    def label(self):
        """Name with its note, for invoices and exports: "Cà phê sữa (ít đá)"."""
        return f"{self.product_name} ({self.note})" if self.note else self.product_name

    @property
    def line_total(self):
        return (self.unit_price or 0) * (self.quantity or 0)

    def to_dict(self):
        return {
            "id": self.id,
            "product_id": self.product_id,
            "name": self.product_name,
            "note": self.note or "",
            "quantity": self.quantity,
            "unit_price": self.unit_price or 0,
            "line_total": self.line_total,
        }
