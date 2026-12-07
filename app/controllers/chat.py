"""Chat between customers and staff.

Every customer gets their OWN conversation (a secret token stored in their browser session), so a new
customer at a table never sees what the previous customer at that table wrote or was told. Staff see one
thread per conversation and their reply goes to that conversation only.

Messages are SENT with plain HTTP POST and RECEIVED by polling `?after=<last id>`, so chat works wherever
the website loads. Socket.IO only speeds things up: new messages are pushed to the conversation's room.
"""
import secrets
import time
from datetime import datetime, timedelta

from flask import Blueprint, current_app, g, jsonify, render_template, request, session
from flask_socketio import join_room

from app import db, socketio
from app.models.chat_message import ChatMessage
from app.models.order import Order
from app.models.user import User
from app.security import login_required

chat_bp = Blueprint("chat", __name__)

MAX_MESSAGE_LENGTH = 500
HISTORY_LIMIT = 50
CONVERSATION_IDLE_HOURS = 6   # a customer silent for this long starts a fresh conversation
STAFF_FEED_HOURS = 24
CUSTOMER_RATE = (8, 30)       # at most 8 messages per 30 seconds per browser


def _valid_table(raw):
    try:
        table_id = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if 1 <= table_id <= current_app.config["TABLE_COUNT"]:
        return table_id
    return None


def _payload():
    return request.get_json(silent=True) or {}


def _message_text():
    return str(_payload().get("message", "")).strip()[:MAX_MESSAGE_LENGTH]


def _after_id():
    return request.args.get("after", 0, type=int) or 0


def _conversation_filter(key):
    """SQL filter for a conversation key (legacy messages without a conversation: 'legacy-<table>')."""
    if key.startswith("legacy-"):
        try:
            table_id = int(key.split("-", 1)[1])
        except ValueError:
            return None
        return (ChatMessage.conversation.is_(None)) & (ChatMessage.table_id == table_id)
    return ChatMessage.conversation == key


# --------------------------------------------------------------------------- customer conversation
def _customer_conversation(table_id, create=False):
    """This browser's conversation at `table_id` (None if it has none and create=False)."""
    conv = session.get("chat_conv")
    same_table = session.get("chat_conv_table") == table_id
    fresh = time.time() - session.get("chat_conv_at", 0) < CONVERSATION_IDLE_HOURS * 3600
    if conv and same_table and fresh:
        return conv
    if not create:
        return None
    conv = secrets.token_urlsafe(12)
    session["chat_conv"] = conv
    session["chat_conv_table"] = table_id
    session["chat_conv_at"] = time.time()
    return conv


def _save_and_push(table_id, conversation, text, staff_user=None):
    message = ChatMessage(
        table_id=table_id,
        conversation=conversation,
        sender=staff_user.display_name if staff_user else f"Bàn {table_id}",
        message=text,
        from_staff=staff_user is not None,
    )
    db.session.add(message)
    db.session.commit()
    event = message.to_dict()
    try:
        # Only this conversation's customer and the staff receive it.
        socketio.emit("chat_message", event, to=[f"conv_{message.conversation_key}", "staff"])
    except Exception:  # noqa: BLE001 - realtime push is best effort; polling delivers anyway
        current_app.logger.exception("socket push failed")
    return event


@chat_bp.route("/api/chat/<int:table_id>", methods=["GET"])
def chat_history(table_id):
    """The customer's own messages at this table (empty for a new customer)."""
    conv = _customer_conversation(table_id)
    if not conv:
        return jsonify({"items": [], "conversation": None})
    query = ChatMessage.query.filter(ChatMessage.conversation == conv)
    after = _after_id()
    if after:
        messages = query.filter(ChatMessage.id > after).order_by(ChatMessage.id.asc()).limit(HISTORY_LIMIT).all()
    else:
        messages = list(reversed(query.order_by(ChatMessage.id.desc()).limit(HISTORY_LIMIT).all()))
    return jsonify({"items": [m.to_dict() for m in messages], "conversation": conv})


@chat_bp.route("/api/chat/<int:table_id>", methods=["POST"])
def customer_send(table_id):
    """Customer → staff. Always sent as the table, even from a browser that is logged in as staff."""
    table_id = _valid_table(table_id)
    text = _message_text()
    if not table_id:
        return jsonify({"error": "Số bàn không hợp lệ."}), 400
    if not text:
        return jsonify({"error": "Tin nhắn trống."}), 400

    now = time.time()
    limit, window = CUSTOMER_RATE
    recent = [t for t in session.get("chat_sent", []) if now - t < window]
    if len(recent) >= limit:
        return jsonify({"error": "Bạn gửi hơi nhanh, vui lòng đợi vài giây."}), 429
    session["chat_sent"] = recent + [now]

    conv = _customer_conversation(table_id, create=True)
    session["chat_conv_at"] = now
    return jsonify({"ok": True, "conversation": conv, "message": _save_and_push(table_id, conv, text)})


# --------------------------------------------------------------------------- staff
@chat_bp.route("/chat", methods=["GET"])
@login_required
def chat():
    return render_template(
        "staff/chat.html",
        selected_table=request.args.get("table", type=int),
        selected_conversation=request.args.get("c", "")[:40],
    )


@chat_bp.route("/api/chat/threads", methods=["GET"])
@login_required
def chat_threads():
    """One entry per conversation active in the last 24 h: its latest message + when it started."""
    since = datetime.now() - timedelta(hours=STAFF_FEED_HOURS)
    threads = {}
    for m in ChatMessage.query.filter(ChatMessage.created_at >= since).order_by(ChatMessage.id.asc()).all():
        key = m.conversation_key
        entry = threads.setdefault(key, {"started": m.created_at.strftime("%H:%M") if m.created_at else ""})
        entry["last"] = m.to_dict()
    items = sorted(
        ({**t["last"], "started": t["started"]} for t in threads.values()), key=lambda x: -x["id"]
    )
    last_id = db.session.query(db.func.max(ChatMessage.id)).scalar() or 0
    return jsonify({"items": items, "last_id": last_id})


@chat_bp.route("/api/staff/chat/updates", methods=["GET"])
@login_required
def staff_chat_updates():
    """Every message newer than ?after=<id> – the staff side polls this."""
    after = _after_id()
    query = ChatMessage.query.filter(ChatMessage.id > after)
    if after == 0:
        query = query.filter(ChatMessage.created_at >= datetime.now() - timedelta(hours=STAFF_FEED_HOURS))
    messages = query.order_by(ChatMessage.id.asc()).limit(200).all()
    return jsonify({"items": [m.to_dict() for m in messages]})


@chat_bp.route("/api/staff/chat/conversation/<key>", methods=["GET"])
@login_required
def staff_conversation(key):
    flt = _conversation_filter(key[:40])
    if flt is None:
        return jsonify({"items": []})
    messages = list(reversed(ChatMessage.query.filter(flt).order_by(ChatMessage.id.desc()).limit(HISTORY_LIMIT).all()))
    return jsonify({"items": [m.to_dict() for m in messages]})


@chat_bp.route("/api/staff/chat/table/<int:table_id>/latest", methods=["GET"])
@login_required
def staff_latest_conversation(table_id):
    """Most recent conversation at a table (used by 'Mở chat' links that only know the table)."""
    since = datetime.now() - timedelta(hours=STAFF_FEED_HOURS)
    m = (
        ChatMessage.query.filter(ChatMessage.table_id == table_id, ChatMessage.created_at >= since)
        .order_by(ChatMessage.id.desc())
        .first()
    )
    return jsonify({"conversation": m.conversation_key if m else None})


@chat_bp.route("/api/staff/chat/<int:table_id>", methods=["POST"])
@login_required
def staff_send(table_id):
    """Staff → one customer conversation at this table."""
    table_id = _valid_table(table_id)
    text = _message_text()
    key = str(_payload().get("conversation") or "")[:40]
    if not table_id:
        return jsonify({"error": "Số bàn không hợp lệ."}), 400
    if not text:
        return jsonify({"error": "Tin nhắn trống."}), 400
    flt = _conversation_filter(key) if key else None
    if flt is None or not ChatMessage.query.filter(flt, ChatMessage.table_id == table_id).first():
        return jsonify({"error": "Chưa có khách nào ở bàn này nhắn tin – chỉ trả lời được cuộc trò chuyện có sẵn."}), 400
    conversation = None if key.startswith("legacy-") else key
    return jsonify({"ok": True, "message": _save_and_push(table_id, conversation, text, staff_user=g.user)})


# --------------------------------------------------------------------------- socket events (push only)
def handle_connect(auth=None):
    wants_staff = isinstance(auth, dict) and auth.get("role") == "staff"
    user_id = session.get("user_id")
    if wants_staff and user_id:
        user = db.session.get(User, user_id)
        if user and user.is_active:
            join_room("staff")


def handle_join_conversation(data):
    """A customer subscribes to pushes for their conversation (the token itself is the credential)."""
    conv = str((data or {}).get("conversation", ""))[:40]
    if conv and not conv.startswith("legacy-") and ChatMessage.query.filter_by(conversation=conv).first():
        join_room(f"conv_{conv}")


def handle_join_order(data):
    code = str((data or {}).get("code", ""))[:32]
    if code and Order.query.filter_by(public_code=code).first():
        join_room(f"order_{code}")


def register_socket_events(sio):
    """Attach handlers to the Socket.IO server created by init_app()."""
    sio.on_event("connect", handle_connect)
    sio.on_event("join_conversation", handle_join_conversation)
    sio.on_event("join_order", handle_join_order)
