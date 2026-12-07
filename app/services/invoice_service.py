"""PDF invoice with Vietnamese text support."""
import os
import unicodedata
from io import BytesIO

from reportlab.lib.pagesizes import A5
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

# Fonts with full Vietnamese glyph coverage, tried in order.
FONT_CANDIDATES = [
    (os.getenv("INVOICE_FONT"), os.getenv("INVOICE_FONT_BOLD")),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
    ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
]

_fonts = None


def _load_fonts():
    """Return (regular, bold, unicode_ok)."""
    global _fonts
    if _fonts is not None:
        return _fonts
    for regular, bold in FONT_CANDIDATES:
        if not regular or not os.path.exists(regular):
            continue
        try:
            pdfmetrics.registerFont(TTFont("InvoiceFont", regular))
            bold_path = bold if bold and os.path.exists(bold) else regular
            pdfmetrics.registerFont(TTFont("InvoiceFont-Bold", bold_path))
            _fonts = ("InvoiceFont", "InvoiceFont-Bold", True)
            return _fonts
        except Exception:  # noqa: BLE001 - broken font file, try the next one
            continue
    _fonts = ("Helvetica", "Helvetica-Bold", False)
    return _fonts


def _strip_accents(text):
    text = str(text).replace("đ", "d").replace("Đ", "D").replace("₫", "VND")
    text = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _money(value):
    return f"{round(float(value or 0)):,.0f}".replace(",", ".") + " ₫"


def export(order, cafe_name="Cafe Manager", cafe_address="", cafe_phone=""):
    regular, bold, unicode_ok = _load_fonts()
    txt = (lambda s: str(s)) if unicode_ok else _strip_accents

    buffer = BytesIO()
    width, height = A5
    pdf = canvas.Canvas(buffer, pagesize=A5)
    pdf.setTitle(f"Hoa don #{order.id}")
    left, right = 12 * mm, width - 12 * mm
    y = height - 16 * mm

    pdf.setFont(bold, 15)
    pdf.drawCentredString(width / 2, y, txt(cafe_name))
    pdf.setFont(regular, 9)
    for line in (cafe_address, f"ĐT: {cafe_phone}" if cafe_phone else ""):
        if line:
            y -= 12
            pdf.drawCentredString(width / 2, y, txt(line))

    y -= 22
    pdf.setFont(bold, 12)
    pdf.drawCentredString(width / 2, y, txt("HOÁ ĐƠN THANH TOÁN"))

    y -= 20
    pdf.setFont(regular, 9.5)
    created = order.created_at.strftime("%H:%M %d/%m/%Y") if order.created_at else ""
    pdf.drawString(left, y, txt(f"Số HĐ: #{order.id}"))
    pdf.drawRightString(right, y, txt(f"Bàn: {order.table_id}"))
    y -= 13
    pdf.drawString(left, y, txt(f"Ngày: {created}"))
    pdf.drawRightString(right, y, txt(f"Trạng thái: {order.status_label}"))

    col_qty, col_price = right - 52 * mm, right - 24 * mm
    y -= 14
    pdf.line(left, y, right, y)
    y -= 13
    pdf.setFont(bold, 9.5)
    pdf.drawString(left, y, txt("Món"))
    pdf.drawRightString(col_qty, y, txt("SL"))
    pdf.drawRightString(col_price, y, txt("Đơn giá"))
    pdf.drawRightString(right, y, txt("T.Tiền"))
    y -= 6
    pdf.line(left, y, right, y)

    pdf.setFont(regular, 9.5)
    for detail in order.details:
        y -= 14
        if y < 30 * mm:
            pdf.showPage()
            pdf.setFont(regular, 9.5)
            y = height - 16 * mm
        name = detail.product_name
        if len(name) > 28:
            name = name[:27] + "…"
        pdf.drawString(left, y, txt(name))
        pdf.drawRightString(col_qty, y, str(detail.quantity))
        pdf.drawRightString(col_price, y, txt(_money(detail.unit_price)))
        pdf.drawRightString(right, y, txt(_money(detail.line_total)))
        if detail.note:
            # Per-item note on its own small line under the item.
            y -= 11
            pdf.setFont(regular, 8)
            note = detail.note if len(detail.note) <= 60 else detail.note[:59] + "…"
            pdf.drawString(left + 8, y, txt(f"– {note}"))
            pdf.setFont(regular, 9.5)

    y -= 10
    pdf.line(left, y, right, y)
    y -= 18
    pdf.setFont(bold, 12)
    pdf.drawString(left, y, txt("TỔNG CỘNG"))
    pdf.drawRightString(right, y, txt(_money(order.total_price)))

    if order.note:
        y -= 18
        pdf.setFont(regular, 9)
        pdf.drawString(left, y, txt(f"Ghi chú: {order.note[:80]}"))

    y -= 28
    pdf.setFont(regular, 9.5)
    pdf.drawCentredString(width / 2, y, txt("Cảm ơn quý khách và hẹn gặp lại!"))

    pdf.showPage()
    pdf.save()
    buffer.seek(0)
    return buffer
