from datetime import datetime

from app import db


class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    table_id = db.Column(db.Integer, nullable=False, index=True)
    # One customer's conversation (secret token kept in their browser session). Messages of different
    # customers who sat at the same table never mix. NULL = messages from before this existed.
    conversation = db.Column(db.String(32), index=True)
    sender = db.Column(db.String(100), nullable=False)
    message = db.Column(db.String(1000), nullable=False)
    from_staff = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now, index=True)

    @property
    def conversation_key(self):
        return self.conversation or f"legacy-{self.table_id}"

    def to_dict(self):
        return {
            "id": self.id,
            "conversation": self.conversation_key,
            "table_id": self.table_id,
            "sender": self.sender,
            "message": self.message,
            "from_staff": bool(self.from_staff),
            "time": self.created_at.strftime("%H:%M") if self.created_at else "",
        }
