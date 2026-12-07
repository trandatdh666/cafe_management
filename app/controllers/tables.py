"""Printable QR codes: one per table, each opening the menu with the table number pre-filled."""
import io
import re
from urllib.parse import urlsplit

import qrcode
import qrcode.image.svg
from flask import Blueprint, Response, current_app, render_template, request
from markupsafe import Markup

from app.netutil import best_lan_ip
from app.security import login_required

tables_bp = Blueprint("tables", __name__)

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]", "0.0.0.0"}


def _clean_base(raw):
    raw = (raw or "").strip().rstrip("/")
    if not re.match(r"^https?://[^\s/]+(:\d+)?(/[^\s]*)?$", raw, re.IGNORECASE):
        return None
    return raw


def menu_base_url():
    """Address customers' phones should open. Returns (base_url, how_it_was_chosen)."""
    override = _clean_base(request.args.get("base"))
    if override:
        return override, "manual"

    configured = _clean_base(current_app.config.get("PUBLIC_BASE_URL"))
    if configured:
        return configured, "config"

    parts = urlsplit(request.host_url)
    host = parts.hostname or ""
    if host in LOCAL_HOSTS:
        # Opened on the server PC itself: phones can't use 127.0.0.1, so switch to the LAN address.
        ip = best_lan_ip()
        if ip:
            port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
            return f"{parts.scheme}://{ip}{port}", "lan"
        return request.host_url.rstrip("/"), "local-only"
    return request.host_url.rstrip("/"), "current"


def table_url(base, table_id):
    return f"{base}/menu?table={table_id}"


def qr_svg(data):
    """Inline SVG markup for a QR code (scales with CSS)."""
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, border=2,
                      error_correction=qrcode.constants.ERROR_CORRECT_M)
    buf = io.BytesIO()
    img.save(buf)
    svg = buf.getvalue().decode("utf-8")
    svg = re.sub(r"<\?xml[^>]*\?>\s*", "", svg)
    svg = re.sub(r'\s(width|height)="[^"]*"', "", svg, count=2)
    svg = svg.replace('id="qr-path"', "")
    return svg.replace("<svg ", '<svg class="qr-svg" role="img" ', 1)


@tables_bp.route("/tables/qr", methods=["GET"])
@login_required
def qr_sheet():
    base, source = menu_base_url()
    count = current_app.config["TABLE_COUNT"]
    only = request.args.get("table", type=int)
    numbers = [only] if only and 1 <= only <= count else list(range(1, count + 1))
    cards = [
        {"table": n, "url": table_url(base, n), "svg": Markup(qr_svg(table_url(base, n)))}
        for n in numbers
    ]
    return render_template(
        "staff/qr.html", cards=cards, base=base, source=source, only=only if len(numbers) == 1 else None
    )


@tables_bp.route("/tables/qr/<int:table_id>.svg", methods=["GET"])
@login_required
def qr_download(table_id):
    base, _ = menu_base_url()
    svg = qr_svg(table_url(base, table_id)).replace('class="qr-svg" role="img" ', 'width="400" height="400" ', 1)
    return Response(
        svg,
        mimetype="image/svg+xml",
        headers={"Content-Disposition": f'attachment; filename="qr-ban-{table_id}.svg"'},
    )
