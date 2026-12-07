import os
import secrets


def _load_dotenv():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_dotenv(os.path.join(project_root, ".env"))


_load_dotenv()


def get_or_create_secret_key(instance_path):
    """Use SECRET_KEY from env, otherwise persist a random key in the instance folder."""
    env_key = os.getenv("SECRET_KEY")
    if env_key:
        return env_key

    os.makedirs(instance_path, exist_ok=True)
    key_file = os.path.join(instance_path, "secret_key")
    if os.path.exists(key_file):
        with open(key_file, "r", encoding="utf-8") as f:
            key = f.read().strip()
        if key:
            return key

    key = secrets.token_hex(32)
    with open(key_file, "w", encoding="utf-8") as f:
        f.write(key)
    return key


class Config:
    SECRET_KEY = None  # resolved in create_app()
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///cafe_management.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 12  # 12 hours

    CAFE_NAME = os.getenv("CAFE_NAME", "Cafe Manager")
    CAFE_ADDRESS = os.getenv("CAFE_ADDRESS", "")
    CAFE_PHONE = os.getenv("CAFE_PHONE", "")
    TABLE_COUNT = int(os.getenv("TABLE_COUNT", "20"))
    # Address printed in the table QR codes, e.g. https://menu.tenquan.vn (empty = auto-detect LAN IP).
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "")

    # Seed demo data (accounts, menu, employees) when the database is empty.
    SEED_DEMO_DATA = os.getenv("SEED_DEMO_DATA", "1") == "1"
    CSRF_ENABLED = True
