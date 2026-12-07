from datetime import datetime

from app import db

CATEGORY_ORDER = ["Cà phê", "Trà", "Trà sữa", "Đá xay", "Nước ép", "Bánh", "Khác"]


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    price = db.Column(db.Float, nullable=False, default=0)
    category = db.Column(db.String(50), default="Khác")
    description = db.Column(db.String(255))
    is_available = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "price": self.price or 0,
            "category": self.category or "Khác",
            "description": self.description or "",
            "is_available": bool(self.is_available),
        }


def sort_categories(categories):
    """Known categories first (in menu order), then the rest alphabetically."""
    known = [c for c in CATEGORY_ORDER if c in categories]
    others = sorted(c for c in categories if c not in CATEGORY_ORDER)
    return known + others
