"""Start Cafe Manager.

    python app/run.py          # chạy thật: ổn định, máy khác trong mạng (điện thoại khách) truy cập được
    python app/run.py --dev    # phát triển: tự tải lại khi sửa code, chỉ truy cập từ máy này
"""
import importlib.util
import os
import sys

DEV = "--dev" in sys.argv[1:]

# gevent must patch the standard library before anything else is imported.
# It is only used together with gevent-websocket: gevent alone breaks WebSocket connections.
USE_GEVENT = False
if (
    not DEV
    and os.getenv("USE_GEVENT", "1") == "1"
    and importlib.util.find_spec("gevent")
    and importlib.util.find_spec("geventwebsocket")
):
    from gevent import monkey

    monkey.patch_all()
    USE_GEVENT = True

# Tell create_app() which Socket.IO server mode to use (must match the monkey patching above).
os.environ["SOCKETIO_ASYNC_MODE"] = "gevent" if USE_GEVENT else "threading"

import socket  # noqa: E402

# Windows consoles / redirected output may not be UTF-8; never crash on Vietnamese text.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app import create_app, socketio  # noqa: E402
from app.netutil import lan_addresses  # noqa: E402

app = create_app()


def _port_in_use(port):
    """True if something already accepts connections on this port (e.g. another server window)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _port_busy_exit(port):
    print(
        f"\n  [LỖI] Cổng {port} đang được một chương trình khác sử dụng"
        " (thường là Cafe Manager đã được mở ở một cửa sổ khác).\n"
        "  Cách xử lý:\n"
        "    - Đóng cửa sổ server đang chạy (bấm Ctrl + C trong cửa sổ đó), rồi chạy lại; hoặc\n"
        f"    - Chạy ở cổng khác:  set PORT=5001  rồi chạy lại.\n",
        flush=True,
    )
    sys.exit(1)


def main():
    port = int(os.getenv("PORT", "5000"))
    # Werkzeug's reloader re-runs this file in a child process; only check in the first one.
    if not os.environ.get("WERKZEUG_RUN_MAIN") and _port_in_use(port):
        _port_busy_exit(port)

    if DEV:
        host = os.getenv("HOST", "127.0.0.1")
        print(f"\n  Chế độ PHÁT TRIỂN (tự tải lại khi sửa code): http://127.0.0.1:{port}\n", flush=True)
        socketio.run(app, host=host, port=port, debug=True, allow_unsafe_werkzeug=True)
        return

    host = os.getenv("HOST", "0.0.0.0")
    server = "gevent" if socketio.async_mode == "gevent" else "werkzeug (threading)"
    print("\n  ☕ Cafe Manager đang chạy  [server: %s]" % server, flush=True)
    print(f"     Trên máy này : http://127.0.0.1:{port}", flush=True)
    if host == "0.0.0.0":
        for i, ip in enumerate(lan_addresses()):
            hint = "   ← điện thoại khách dùng địa chỉ này" if i == 0 else ""
            print(f"     Trong mạng LAN: http://{ip}:{port}{hint}", flush=True)
        print("     Mã QR gọi món : đăng nhập → menu 'Mã QR bàn' để in", flush=True)
    print("     Dừng server  : Ctrl + C\n", flush=True)
    try:
        if socketio.async_mode == "gevent":
            _serve_gevent(host, port)
        else:
            socketio.run(
                app,
                host=host,
                port=port,
                debug=False,
                use_reloader=False,
                log_output=os.getenv("ACCESS_LOG", "0") == "1",
                allow_unsafe_werkzeug=True,
            )
    except OSError as exc:
        if getattr(exc, "winerror", None) in (10048, 10013) or exc.errno in (48, 98, 13):
            _port_busy_exit(port)
        raise
    except KeyboardInterrupt:
        pass
    print("  Đã dừng server.", flush=True)


def _serve_gevent(host, port):
    """Run the gevent WSGI server and shut it down cleanly on Ctrl+C.

    By default Ctrl+C raises KeyboardInterrupt inside gevent's event loop, which prints a
    traceback, and on Windows it is only noticed when the next request arrives. Here the
    signal just sets an event; the main greenlet then stops the server normally.
    """
    import signal

    import gevent
    from gevent import pywsgi
    from gevent.event import Event

    stop = Event()

    def request_stop(*_args):
        stop.set()

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):  # SIGBREAK = Ctrl+Break / closing console on Windows
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), request_stop)

    def wake_loop():
        # Python only runs signal handlers when the event loop executes Python code;
        # waking it a few times per second makes Ctrl+C take effect immediately.
        while not stop.is_set():
            gevent.sleep(0.25)

    # gevent-websocket's handler is required: with the plain pywsgi handler, frames after the
    # WebSocket handshake are parsed as HTTP ("Invalid HTTP method") and the connection drops.
    from geventwebsocket.handler import WebSocketHandler

    log = "default" if os.getenv("ACCESS_LOG", "0") == "1" else None
    server = pywsgi.WSGIServer((host, port), app, log=log, handler_class=WebSocketHandler)
    server.start()  # raises OSError if the port is taken
    gevent.spawn(wake_loop)
    stop.wait()
    print("\n  Đang dừng server…", flush=True)
    server.stop(timeout=2)


if __name__ == "__main__":
    main()
