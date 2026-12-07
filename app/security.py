import hmac
import secrets
from functools import wraps

from flask import abort, current_app, flash, g, jsonify, redirect, request, session, url_for

CSRF_SESSION_KEY = "_csrf_token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_csrf_token():
    token = session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def _wants_json():
    return request.is_json or request.accept_mimetypes.best == "application/json"


def verify_csrf():
    """Reject state-changing requests that do not carry the session's CSRF token."""
    if not current_app.config.get("CSRF_ENABLED", True):
        return None
    if request.method in SAFE_METHODS:
        return None
    if request.path.startswith("/socket.io"):
        return None

    expected = session.get(CSRF_SESSION_KEY)
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
    if expected and sent and hmac.compare_digest(expected, sent):
        return None

    if _wants_json():
        return jsonify({"error": "Phiên làm việc đã hết hạn, vui lòng tải lại trang."}), 400
    flash("Phiên làm việc đã hết hạn, vui lòng thử lại.", "error")
    return redirect(request.referrer or url_for("public.home"))


def load_current_user():
    from app import db
    from app.models.user import User

    g.user = None
    user_id = session.get("user_id")
    if not user_id:
        return
    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        session.pop("user_id", None)
        return
    g.user = user


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not g.get("user"):
            if _wants_json():
                return jsonify({"error": "Chưa đăng nhập"}), 401
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view_func(*args, **kwargs)

    return wrapped


def admin_required(view_func):
    @wraps(view_func)
    @login_required
    def wrapped(*args, **kwargs):
        if not g.user.is_admin:
            abort(403)
        return view_func(*args, **kwargs)

    return wrapped


def is_safe_next_url(target):
    return bool(target) and target.startswith("/") and not target.startswith("//") and "\\" not in target
