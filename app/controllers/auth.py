import time
from collections import defaultdict, deque

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from app import db
from app.models.user import User
from app.security import is_safe_next_url, login_required

auth = Blueprint("auth", __name__)

MAX_FAILED_ATTEMPTS = 5
LOCK_WINDOW_SECONDS = 5 * 60
_failed_attempts = defaultdict(deque)


def _is_locked(key):
    attempts = _failed_attempts[key]
    now = time.monotonic()
    while attempts and now - attempts[0] > LOCK_WINDOW_SECONDS:
        attempts.popleft()
    return len(attempts) >= MAX_FAILED_ATTEMPTS


@auth.route("/login", methods=["GET", "POST"])
def login():
    if g.get("user"):
        return redirect(url_for("admin.dashboard"))

    next_url = request.values.get("next", "")
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        throttle_key = (request.remote_addr or "unknown", username.casefold())

        if _is_locked(throttle_key):
            flash("Bạn đã nhập sai quá nhiều lần. Vui lòng thử lại sau 5 phút.", "error")
            return render_template("login.html", next_url=next_url, username=username), 429

        user = User.query.filter_by(username=username).first()
        if user and user.is_active and user.check_password(password):
            _failed_attempts.pop(throttle_key, None)
            session.clear()
            session.permanent = True
            session["user_id"] = user.id
            flash(f"Xin chào, {user.display_name}!", "success")
            home = url_for("admin.manage") if user.is_admin else url_for("admin.dashboard")
            return redirect(next_url if is_safe_next_url(next_url) else home)

        _failed_attempts[throttle_key].append(time.monotonic())
        flash("Sai tài khoản hoặc mật khẩu.", "error")
        return render_template("login.html", next_url=next_url, username=username), 401

    return render_template("login.html", next_url=next_url, username="")


@auth.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Bạn đã đăng xuất.", "info")
    return redirect(url_for("auth.login"))


@auth.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        if not g.user.check_password(current):
            flash("Mật khẩu hiện tại không đúng.", "error")
        elif len(new) < 6:
            flash("Mật khẩu mới phải có ít nhất 6 ký tự.", "error")
        elif new != confirm:
            flash("Xác nhận mật khẩu không khớp.", "error")
        else:
            g.user.set_password(new)
            db.session.commit()
            flash("Đã đổi mật khẩu.", "success")
            return redirect(url_for("admin.dashboard"))
    return render_template("staff/account.html")
