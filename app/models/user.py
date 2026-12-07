from datetime import datetime

from werkzeug.security import check_password_hash, generate_password_hash

from app import db

ROLES = {"admin": "Quản lý", "staff": "Nhân viên"}
_HASH_PREFIXES = ("scrypt:", "pbkdf2:")


def is_password_hash(value):
    return bool(value) and value.startswith(_HASH_PREFIXES)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)  # password hash
    role = db.Column(db.String(20), nullable=False, default="staff")
    full_name = db.Column(db.String(100))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def set_password(self, raw_password):
        self.password = generate_password_hash(raw_password)

    def check_password(self, raw_password):
        if not raw_password or not is_password_hash(self.password):
            return False
        return check_password_hash(self.password, raw_password)

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def display_name(self):
        return self.full_name or self.username

    @property
    def role_label(self):
        return ROLES.get(self.role, self.role)
