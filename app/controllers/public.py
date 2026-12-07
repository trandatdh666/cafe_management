from flask import Blueprint, render_template

from app.models.product import Product, sort_categories
from app.services.ai_recommend import popular_items

public_bp = Blueprint("public", __name__)


@public_bp.route("/healthz", methods=["GET"])
def healthz():
    """Tiny endpoint the pages ping to know whether the server is reachable."""
    return {"ok": True}


@public_bp.route("/", methods=["GET"])
def home():
    featured = popular_items(limit=4)
    categories = sort_categories(
        {p.category or "Khác" for p in Product.query.filter_by(is_available=True).all()}
    )
    return render_template("home.html", featured=featured, categories=categories)
