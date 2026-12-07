import os

import click
from flask import Flask, g, render_template, request
from flask_socketio import SocketIO
from flask_sqlalchemy import SQLAlchemy

from app.config import Config, get_or_create_secret_key

db = SQLAlchemy()
socketio = SocketIO()


def format_vnd(value):
    try:
        amount = round(float(value or 0))
    except (TypeError, ValueError):
        amount = 0
    return f"{amount:,.0f}".replace(",", ".") + " ₫"


def format_datetime(value, fmt="%H:%M %d/%m/%Y"):
    return value.strftime(fmt) if value else ""


def _register_template_helpers(app):
    from app.models.order import ORDER_STATUSES
    from app.security import get_csrf_token

    from app.icons import icon

    app.jinja_env.filters["vnd"] = format_vnd
    app.jinja_env.filters["dt"] = format_datetime
    app.jinja_env.globals["icon"] = icon

    @app.context_processor
    def inject_globals():
        return {
            "csrf_token": get_csrf_token,
            "current_user": g.get("user"),
            "cafe_name": app.config["CAFE_NAME"],
            "cafe_address": app.config["CAFE_ADDRESS"],
            "cafe_phone": app.config["CAFE_PHONE"],
            "table_count": app.config["TABLE_COUNT"],
            "ORDER_STATUSES": ORDER_STATUSES,
        }


def _register_error_handlers(app):
    def render_error(code, title, message):
        if request.path.startswith("/api/") or request.is_json:
            return {"error": message}, code
        return render_template("errors/error.html", code=code, title=title, message=message), code

    @app.errorhandler(403)
    def forbidden(_e):
        return render_error(403, "Không có quyền truy cập", "Trang này chỉ dành cho quản trị viên.")

    @app.errorhandler(404)
    def not_found(_e):
        return render_error(404, "Không tìm thấy trang", "Trang bạn tìm không tồn tại hoặc đã bị xoá.")

    @app.errorhandler(500)
    def server_error(_e):
        db.session.rollback()
        return render_error(500, "Có lỗi xảy ra", "Hệ thống gặp sự cố, vui lòng thử lại sau.")


def _register_cli(app):
    @app.cli.command("seed")
    @click.option("--yes", is_flag=True, help="Không hỏi xác nhận.")
    def seed_command(yes):
        """Xoá toàn bộ dữ liệu và nạp lại dữ liệu mẫu."""
        from app.seed import reset_database

        if not yes:
            click.confirm("Lệnh này XOÁ TOÀN BỘ dữ liệu hiện tại. Tiếp tục?", abort=True)
        reset_database()
        click.echo("Đã nạp dữ liệu mẫu. Tài khoản: admin/admin123, staff/staff123")

    @app.cli.command("create-admin")
    @click.argument("username")
    @click.password_option()
    def create_admin_command(username, password):
        """Tạo (hoặc đặt lại mật khẩu cho) tài khoản quản trị."""
        from app.models.user import User

        user = User.query.filter_by(username=username).first()
        if user is None:
            user = User(username=username, full_name=username)
            db.session.add(user)
        user.role = "admin"
        user.is_active = True
        user.set_password(password)
        db.session.commit()
        click.echo(f"Đã lưu tài khoản quản trị '{username}'.")


def _init_database(app):
    from app import models  # noqa: F401  (register models)
    from app.migrations import upgrade_schema
    from app.models.user import User
    from app.seed import seed_demo_data

    with app.app_context():
        db.create_all()
        upgrade_schema()
        if app.config.get("SEED_DEMO_DATA") and User.query.count() == 0:
            seed_demo_data()


def create_app(config_overrides=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = get_or_create_secret_key(app.instance_path)
    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    # Default: only same-origin Socket.IO clients. SOCKETIO_CORS="https://a.com,https://b.com" to extend.
    cors = os.getenv("SOCKETIO_CORS")
    socketio.init_app(
        app,
        cors_allowed_origins=cors.split(",") if cors else None,
        # "gevent" only when run.py has monkey-patched; otherwise plain threads (dev server, tests).
        async_mode=os.getenv("SOCKETIO_ASYNC_MODE", "threading"),
        ping_interval=20,
        ping_timeout=20,
    )

    from app.security import load_current_user, verify_csrf

    app.before_request(load_current_user)
    app.before_request(verify_csrf)

    @app.url_defaults
    def static_cache_buster(endpoint, values):
        # /static/js/app.js?v=<mtime>: browsers and phones always fetch the new file after an update.
        if endpoint == "static" and "filename" in values and "v" not in values:
            path = os.path.join(app.static_folder, values["filename"])
            try:
                values["v"] = int(os.stat(path).st_mtime)
            except OSError:
                pass

    @app.after_request
    def security_headers(response):
        if response.mimetype == "text/html":
            # Pages carry live data and CSRF tokens; never show a stale copy from cache.
            response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    from app.controllers.admin import admin
    from app.controllers.auth import auth
    from app.controllers.chat import chat_bp
    from app.controllers.customer import customer_bp
    from app.controllers.order import order_bp
    from app.controllers.public import public_bp
    from app.controllers.tables import tables_bp

    for blueprint in (public_bp, auth, admin, order_bp, chat_bp, customer_bp, tables_bp):
        app.register_blueprint(blueprint)

    from app.controllers.chat import register_socket_events

    register_socket_events(socketio)

    _register_template_helpers(app)
    _register_error_handlers(app)
    _register_cli(app)
    _init_database(app)
    return app
