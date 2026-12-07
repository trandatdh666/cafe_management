from datetime import datetime

from app import db


class Employee(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(50), nullable=False)
    salary = db.Column(db.Float, nullable=False, default=0)
    phone = db.Column(db.String(20))
    created_at = db.Column(db.DateTime, default=datetime.now)
