"""PDF generator that closely matches the Ansary Furniture tax invoice template."""
import requests
from io import BytesIO
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT

ORANGE = colors.HexColor("#F58220")
LIGHT_GRAY = colors.HexColor("#E5E5E5")
DARK = colors.HexColor("#1F2937")

ROOT_DIR = Path(__file__).parent
UPLOAD_DIR = ROOT_DIR / "uploads"


def _asset_path(url: str):
    """Return either a local file path or a BytesIO stream for Cloudinary URLs."""
    if not url:
        return None

    if url.startswith("http://") or url.startswith("https://"):
        try:
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            return BytesIO(r.content)
        except Exception:
            return None

    name = url.split("/uploads/")[-1] if "/uploads/" in url else url.lstrip("/")
    p = UPLOAD_DIR / name
    return str(p) if p.exists() else None


def _fmt(n: float) -> str:
    try:
        return f"{float(n):,.2f}"
    except Exception:
        return "0.00"


def _wrap_text(c, text: str, max_w: float, font: str = "Helvetica", size: int = 9):
    """Word-wrap text into a list of lines that each fit within max_w."""
    if not text:
        return [""]
    words = str(text).split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if c.stringWidth(trial, font, size) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
                cur = ""
            while c.stringWidth(w, font, size) > max_w and len(w) > 1:
                k = len(w)
                while k > 1 and c.stringWidth(w[:k], font, size) > max_w:
                    k -= 1
                lines.append(w[:k])
                w = w[k:]
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def _fit_text_layout(
    c,
    text: str,
    max_w: float,
    font: str = "Helvetica",
    max_size: float = 9,
    min_size: float = 7,
    preferred_lines: int = 1,
):
    text = str(text or "").strip()
    if not text:
        return {"font": font, "size": max_size, "lines": []}

    size = max_size
    while True:
        lines = _wrap_text(c, text, max_w, font, size)
        if len(lines) <= preferred_lines or size <= min_size:
            return {"font": font, "size": size, "lines": lines}
        size = max(min_size, size - 0.5)


def _text_line_step(layout: dict) -> float:
    return layout["size"] * 1.2


def _text_height(layout: dict, vertical_padding: float = 1 * mm) -> float:
    if not layout["lines"]:
        return 0
    return len(layout["lines"]) * _text_line_step(layout) + 2 * vertical_padding


def _text_content_height(layout: dict) -> float:
    if not layout["lines"]:
        return 0
    size = layout["size"]
    ascent = pdfmetrics.getAscent(layout["font"]) * size / 1000
    descent = pdfmetrics.getDescent(layout["font"]) * size / 1000
    return ascent - descent + (len(layout["lines"]) - 1) * _text_line_step(layout)


def _draw_text_layout(
    c,
    x: float,
    y: float,
    width: float,
    height: float,
    layout: dict,
    align: str = "left",
):
    lines = layout["lines"]
    if not lines:
        return

    font = layout["font"]
    size = layout["size"]
    ascent = pdfmetrics.getAscent(font) * size / 1000
    descent = pdfmetrics.getDescent(font) * size / 1000
    leading = _text_line_step(layout)
    block_height = ascent - descent + (len(lines) - 1) * leading
    baseline = y + (height + block_height) / 2 - ascent

    c.setFont(font, size)
    for index, line in enumerate(lines):
        line_width = c.stringWidth(line, font, size)
        if align == "center":
            line_x = x + (width - line_width) / 2
        elif align == "right":
            line_x = x + width - line_width
        else:
            line_x = x
        c.drawString(line_x, baseline - index * leading, line)


def _draw_text_block(c, x: float, first_baseline: float, width: float, layout: dict):
    if not layout["lines"]:
        return
    size = layout["size"]
    descent = pdfmetrics.getDescent(layout["font"]) * size / 1000
    box_bottom = (
        first_baseline
        + descent
        - (len(layout["lines"]) - 1) * _text_line_step(layout)
    )
    _draw_text_layout(
        c,
        x,
        box_bottom,
        width,
        _text_content_height(layout),
        layout,
    )


def _continuation_pages(notes_layout: dict, terms_layout: dict, page_height: float):
    """Lay out overflowing notes and terms on continuation pages."""
    left = 12 * mm
    top = page_height - 18 * mm
    bottom = 16 * mm
    sections = []
    if notes_layout["lines"]:
        sections.append(("Notes:", notes_layout, "Helvetica-Bold", 8.5))
    if terms_layout["lines"]:
        sections.append(("Terms & Conditions:", terms_layout, "Helvetica-Bold", 9))

    pages = [[]]
    y = top
    for label, layout, label_font, label_size in sections:
        label_leading = label_size * 1.2
        body_leading = _text_line_step(layout)
        if y - label_leading - 2 * mm - body_leading < bottom:
            pages.append([])
            y = top
        pages[-1].append((left, y, label, label_font, label_size))
        y -= label_leading + 2 * mm
        for line in layout["lines"]:
            if y < bottom:
                pages.append([])
                y = top
            pages[-1].append((left, y, line, layout["font"], layout["size"]))
            y -= body_leading
        y -= 4 * mm
    return pages


def _draw_logo(c: canvas.Canvas, x: float, y: float, w: float = 40 * mm) -> None:
    """Draw an SVG-like Ansary Furniture roof logo using primitives."""
    c.setFillColor(colors.black)
    c.setStrokeColor(colors.black)
    c.setLineWidth(2)
    p = c.beginPath()
    p.moveTo(x, y)
    p.lineTo(x + w / 2, y + w * 0.45)
    p.lineTo(x + w, y)
    p.lineTo(x + w * 0.92, y)
    p.lineTo(x + w / 2, y + w * 0.36)
    p.lineTo(x + w * 0.08, y)
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(ORANGE)
    bw = w * 0.30
    bx = x + (w - bw) / 2
    by = y - w * 0.05
    c.rect(bx, by, bw, w * 0.22, stroke=0, fill=1)
    c.setStrokeColor(colors.white)
    c.setLineWidth(2)
    c.line(bx + bw / 2, by, bx + bw / 2, by + w * 0.22)
    c.line(bx, by + w * 0.11, bx + bw, by + w * 0.11)
    c.setFillColor(ORANGE)
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(x + w / 2, y - w * 0.13, "ANSARY FURNITURE")
    c.setFillColor(colors.grey)
    c.setFont("Helvetica", 6)
    c.drawCentredString(x + w / 2, y - w * 0.20, "LET'S DECORATE YOUR HOME")


def build_invoice_pdf(invoice: dict, settings: dict) -> bytes:
    buf = BytesIO()
    width, height = A4
    c = canvas.Canvas(buf, pagesize=A4)

    L = 12 * mm
    R = width - 12 * mm
    top = height - 12 * mm

    # ---------- HEADER ----------
    logo_file = _asset_path(settings.get("logo_url", ""))
    if logo_file:
        try:
            img = ImageReader(logo_file)
            iw, ih = img.getSize()
            target_w = 40 * mm
            target_h = target_w * (ih / iw)
            if target_h > 26 * mm:
                target_h = 26 * mm
                target_w = target_h * (iw / ih)
            c.drawImage(img, L, top - target_h, width=target_w, height=target_h,
                        mask='auto', preserveAspectRatio=True)
        except Exception:
            _draw_logo(c, L, top - 12 * mm, w=40 * mm)
    else:
        _draw_logo(c, L, top - 12 * mm, w=40 * mm)

    # Center "TAX INVOICE" badge
    badge_w = 60 * mm
    badge_h = 11 * mm
    bx = (width - badge_w) / 2
    by = top - 12 * mm
    c.setFillColor(ORANGE)
    c.rect(bx, by, badge_w, badge_h, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 18)
    c.drawCentredString(bx + badge_w / 2, by + 3.5 * mm, "TAX INVOICE")

    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(bx + badge_w / 2, by - 5 * mm, f"TRN: {settings.get('trn','')}")
    c.setFont("Helvetica", 8.5)
    c.drawCentredString(width / 2, by - 10 * mm, f"Address: {settings.get('address','')}")
    c.drawCentredString(width / 2, by - 13.5 * mm, f"E-mail: {settings.get('email','')}")

    c.setFont("Helvetica", 8)
    c.setFillColor(colors.black)
    rx = R
    ry = top - 10 * mm
    contact_line = " - ".join(
        value for value in (
            str(settings.get("website") or "").strip(),
            str(settings.get("phone") or "").strip(),
        )
        if value
    )
    if contact_line:
        c.drawRightString(rx, ry, contact_line)
    for i, ws in enumerate(settings.get("extra_websites", [])):
        c.drawRightString(rx, ry - (i + 1) * 4.5 * mm, ws)

    # ---------- CUSTOMER + INVOICE DETAILS BLOCK ----------
    cust_y_top = by - 20 * mm
    header_h = 6 * mm
    cust = invoice.get("customer", {})
    full_address = cust.get("address", "")

    cust_rows = [
        ("Customer TRN:", cust.get("customer_trn", "")),
        ("To M/s:", cust.get("contact_person", "")),
        ("Company Name:", cust.get("company_name", "")),
        ("Address:", full_address),
        ("Ph. No.:", cust.get("phone", "")),
        ("E-mail:", cust.get("email", "")),
    ]
    meta_rows = [
        ("INVOICE NO.:", invoice.get("invoice_no", "")),
        ("DATE:", invoice.get("date", "")),
        ("D.O./NO.:", invoice.get("do_no", "")),
        ("L.P.O. NO.:", invoice.get("lpo_no", "")),
    ]

    cust_box_w = 110 * mm
    label_w = 32 * mm
    value_x = L + label_w + 2 * mm
    value_w = cust_box_w - label_w - 4 * mm

    cust_value_layouts = []
    cust_label_layouts = []
    cust_row_heights = []
    for i, (key, value) in enumerate(cust_rows):
        value_layout = _fit_text_layout(
            c,
            value,
            value_w,
            "Helvetica",
            max_size=8.5 if i == 3 else 9,
            min_size=8,
            preferred_lines=3,
        )
        label_layout = _fit_text_layout(
            c,
            key,
            label_w - 3 * mm,
            "Helvetica-Bold",
            max_size=9,
            min_size=8,
        )
        cust_value_layouts.append(value_layout)
        cust_label_layouts.append(label_layout)
        cust_row_heights.append(
            max(
                7 * mm,
                _text_height(value_layout),
                _text_height(label_layout),
            )
        )

    body_top = cust_y_top - header_h
    meta_x = L + 120 * mm
    meta_w = R - meta_x
    meta_key_w = meta_w * 0.5 - 4 * mm
    meta_value_x = meta_x + meta_w * 0.5 + 2 * mm
    meta_value_w = meta_w * 0.5 - 4 * mm
    meta_key_layouts = []
    meta_value_layouts = []
    meta_row_heights = []
    for key, value in meta_rows:
        key_layout = _fit_text_layout(
            c, key, meta_key_w, "Helvetica-Bold", max_size=9, min_size=8
        )
        value_layout = _fit_text_layout(
            c,
            value,
            meta_value_w,
            "Helvetica",
            max_size=9,
            min_size=8,
            preferred_lines=3,
        )
        meta_key_layouts.append(key_layout)
        meta_value_layouts.append(value_layout)
        meta_row_heights.append(
            max(7 * mm, _text_height(key_layout), _text_height(value_layout))
        )

    cust_body_h = max(sum(cust_row_heights), sum(meta_row_heights) - header_h)
    cust_extra_per_row = (cust_body_h - sum(cust_row_heights)) / len(cust_rows)
    cust_row_heights = [row_h + cust_extra_per_row for row_h in cust_row_heights]
    meta_total_h = header_h + cust_body_h
    meta_extra_per_row = (meta_total_h - sum(meta_row_heights)) / len(meta_rows)
    meta_row_heights = [row_h + meta_extra_per_row for row_h in meta_row_heights]
    body_bot = body_top - cust_body_h

    # --- Left: Customer Details ---
    c.setFillColor(ORANGE)
    c.rect(L, body_top, cust_box_w, header_h, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(
        L + cust_box_w / 2,
        body_top + 1.8 * mm,
        "Customer Details:"
    )

    c.setStrokeColor(colors.black)
    c.setLineWidth(0.7)
    c.rect(L, body_bot, cust_box_w, cust_body_h, stroke=1, fill=0)

    row_bottom = body_top
    for i, (k, v) in enumerate(cust_rows):
        row_h = cust_row_heights[i]
        row_bottom -= row_h
        y = row_bottom

        c.setFillColor(colors.HexColor("#F5F5F5"))
        c.rect(L, y, label_w, row_h, stroke=0, fill=1)

        c.setStrokeColor(colors.black)
        c.setLineWidth(0.4)
        c.line(L + label_w, y, L + label_w, y + row_h)

        if i < len(cust_rows) - 1:
            c.line(L, y, L + cust_box_w, y)

        c.setFillColor(colors.black)
        _draw_text_layout(
            c,
            L + 1.5 * mm,
            y,
            label_w - 3 * mm,
            row_h,
            cust_label_layouts[i],
        )
        _draw_text_layout(c, value_x, y, value_w, row_h, cust_value_layouts[i])

    # --- Right: Invoice meta ---
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.7)
    meta_bottom = cust_y_top - meta_total_h
    c.rect(meta_x, meta_bottom, meta_w, meta_total_h, stroke=1, fill=0)
    row_top = cust_y_top
    for i, (k, v) in enumerate(meta_rows):
        row_h = meta_row_heights[i]
        y = row_top - row_h
        c.setFillColor(ORANGE)
        c.rect(meta_x, y, meta_w * 0.5, row_h, stroke=0, fill=1)
        c.setFillColor(colors.white)
        _draw_text_layout(
            c,
            meta_x + 2 * mm,
            y,
            meta_key_w,
            row_h,
            meta_key_layouts[i],
        )
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.4)
        c.line(meta_x + meta_w * 0.5, y, meta_x + meta_w * 0.5, row_top)
        if i < len(meta_rows) - 1:
            c.line(meta_x, y, meta_x + meta_w, y)
        c.setFillColor(colors.black)
        _draw_text_layout(
            c,
            meta_value_x,
            y,
            meta_value_w,
            row_h,
            meta_value_layouts[i],
        )
        row_top = y

    # ---------- ITEMS TABLE ----------
    table_top = min(body_bot, meta_bottom) - 6 * mm
    headers = ["S.NO.", "DESCRIPTION", "QTY", "UNIT", "Unit Price", "Total Excl. VAT", "Unit VAT 5%", "Total Incl. VAT"]
    col_widths = [12 * mm, 56 * mm, 12 * mm, 14 * mm, 20 * mm, 26 * mm, 20 * mm, 26 * mm]
    table_width = sum(col_widths)
    header_layouts = [
        _fit_text_layout(c, title, col_widths[i] - 1 * mm, "Helvetica-Bold", 8.5, 7)
        for i, title in enumerate(headers)
    ]
    item_header_h = max(
        7 * mm,
        max(_text_height(layout) for layout in header_layouts),
    )

    c.setFillColor(ORANGE)
    c.rect(L, table_top - item_header_h, table_width, item_header_h, stroke=0, fill=1)
    c.setFillColor(colors.white)
    x = L
    for i, h in enumerate(headers):
        _draw_text_layout(
            c,
            x + 0.5 * mm,
            table_top - item_header_h,
            col_widths[i] - 1 * mm,
            item_header_h,
            header_layouts[i],
            align="center",
        )
        x += col_widths[i]

    items = invoice.get("items", [])
    min_rows = 12
    base_row_h = 6 * mm
    item_records = []
    for r, it in enumerate(items):
        qty = float(it.get("qty", 0) or 0)
        price = float(it.get("unit_price", 0) or 0)
        vat_pct = float(it.get("vat_percent", 5) or 0)
        vat_amt = qty * price * (vat_pct / 100)
        values = [
            str(r + 1),
            str(it.get("description", "") or ""),
            _fmt(qty) if qty else "",
            str(it.get("unit", "")),
            _fmt(price) if price else "",
            _fmt(it.get("total_excl", qty * price)),
            _fmt(vat_amt),
            _fmt(it.get("total_incl", qty * price + vat_amt)),
        ]
        layouts = []
        for i, value in enumerate(values):
            layouts.append(
                _fit_text_layout(
                    c,
                    value,
                    col_widths[i] - 3 * mm,
                    "Helvetica",
                    max_size=9,
                    min_size=7,
                    preferred_lines=2 if i == 1 else 1,
                )
            )
        row_h = max(
            base_row_h,
            max(_text_height(layout) for layout in layouts),
        )
        item_records.append((values, layouts, row_h))

    words_max_w = 95 * mm
    words_layout = _fit_text_layout(
        c,
        invoice.get("amount_words", "ZERO DIRHAMS ONLY"),
        words_max_w,
        "Helvetica-Bold",
        max_size=9.5,
        min_size=7,
        preferred_lines=2,
    )
    words_title_layout = _fit_text_layout(
        c, "Net Total in Words:", words_max_w, "Helvetica-Bold", 9.5, 7
    )
    words_title_baseline_offset = (
        pdfmetrics.getAscent(words_title_layout["font"])
        * words_title_layout["size"]
        / 1000
    )
    words_body_baseline_offset = words_title_baseline_offset + 4 * mm
    notes_layout = _fit_text_layout(
        c,
        invoice.get("notes", ""),
        words_max_w,
        "Helvetica",
        max_size=8.5,
        min_size=7,
        preferred_lines=2,
    )
    notes_title_layout = _fit_text_layout(
        c, "Notes:", words_max_w, "Helvetica-Bold", 8.5, 7
    )
    tx = L + 100 * mm
    tw = R - tx
    discount = float(invoice.get("discount", 0) or 0)
    total_amount = invoice.get("total")
    if total_amount is None:
        total_amount = invoice.get("gross_total", 0)
    gross_amount = max(float(total_amount or 0) - discount, 0)
    rows_t = [
        ("Total (AED)", _fmt(total_amount), False),
        ("Discount", _fmt(discount), False),
        ("Gross Total (AED)", _fmt(gross_amount), False),
        ("VAT 5% (AED)", _fmt(invoice.get("vat_total", 0)), False),
        ("NET TOTAL (AED)", _fmt(invoice.get("net_total", 0)), True),
    ]
    th = 6.5 * mm
    totals_layouts = []
    totals_row_heights = []
    for key, value, _ in rows_t:
        key_layout = _fit_text_layout(
            c, key, tw * 0.6 - 4 * mm, "Helvetica-Bold", 9, 7
        )
        value_layout = _fit_text_layout(
            c, value, tw * 0.4 - 4 * mm, "Helvetica-Bold", 9, 7
        )
        totals_layouts.append((key_layout, value_layout))
        totals_row_heights.append(
            max(th, _text_height(key_layout), _text_height(value_layout))
        )

    terms_x = L
    terms_w = words_max_w
    terms_layout = _fit_text_layout(
        c,
        invoice.get("terms", ""),
        terms_w,
        "Helvetica",
        max_size=8,
        min_size=7,
        preferred_lines=3,
    )
    terms_label_layout = _fit_text_layout(
        c, "Terms & Conditions:", words_max_w, "Helvetica-Bold", 9, 7
    )
    notes_title_baseline_offset = 9 * mm
    notes_body_baseline_offset = notes_title_baseline_offset + 4 * mm
    if notes_layout["lines"]:
        notes_bottom_after_sign_offset = (
            notes_body_baseline_offset
            + (len(notes_layout["lines"]) - 1) * _text_line_step(notes_layout)
            - pdfmetrics.getDescent(notes_layout["font"])
            * notes_layout["size"]
            / 1000
        )
    else:
        notes_bottom_after_sign_offset = notes_title_baseline_offset
    terms_label_baseline_after_sign_offset = (
        notes_bottom_after_sign_offset
        + 3 * mm
        + pdfmetrics.getAscent(terms_label_layout["font"])
        * terms_label_layout["size"]
        / 1000
    )
    terms_body_baseline_after_sign_offset = (
        terms_label_baseline_after_sign_offset + 4 * mm
    )
    terms_bottom_after_sign_offset = (
        terms_body_baseline_after_sign_offset
        + (len(terms_layout["lines"]) - 1) * _text_line_step(terms_layout)
        - pdfmetrics.getDescent(terms_layout["font"])
        * terms_layout["size"]
        / 1000
        if terms_layout["lines"]
        else terms_label_baseline_after_sign_offset
        - pdfmetrics.getDescent(terms_label_layout["font"])
        * terms_label_layout["size"]
        / 1000
    )
    bank_rows = [
        ("Bank Name:", settings.get("bank_name", "")),
        ("Account Title:", settings.get("account_title", "")),
        ("Account Number:", settings.get("account_number", "")),
        ("IBAN:", settings.get("iban", "")),
        ("Currency:", settings.get("currency", "AED")),
        ("Branch:", settings.get("branch", "")),
        ("Swift Code:", settings.get("swift_code", "")),
    ]
    bank_value_x = L + 30 * mm
    bank_value_w = tx - bank_value_x - 2 * mm
    bank_layouts = []
    bank_row_heights = []
    for key, value in bank_rows:
        key_layout = _fit_text_layout(
            c, key, 28 * mm, "Helvetica-Bold", 8.5, 7
        )
        value_layout = _fit_text_layout(
            c, value, bank_value_w, "Helvetica", 8.5, 7
        )
        bank_layouts.append((key_layout, value_layout))
        bank_row_heights.append(
            max(4.5 * mm, _text_height(key_layout, 0.25 * mm), _text_height(value_layout, 0.25 * mm))
        )

    words_bottom_offsets = []
    for layout, baseline_offset in (
        (words_title_layout, 0),
        (words_layout, words_body_baseline_offset),
    ):
        if layout["lines"]:
            words_bottom_offsets.append(
                baseline_offset
                + (len(layout["lines"]) - 1) * _text_line_step(layout)
                - pdfmetrics.getDescent(layout["font"]) * layout["size"] / 1000
            )
    words_bottom_offset = max(words_bottom_offsets)
    first_bank_text_height = max(
        _text_content_height(layout)
        for layout in bank_layouts[0]
        if layout["lines"]
    )
    first_bank_top_inset = (
        bank_row_heights[0] - first_bank_text_height
    ) / 2
    bank_offset = max(
        0,
        words_bottom_offset
        + max(0, 5.5 * mm - words_title_baseline_offset)
        - first_bank_top_inset,
    )
    bank_rows_h = sum(bank_row_heights)
    stamp_h = float(settings.get("stamp_height_mm", 22) or 22) * mm
    sign_offset = max(
        bank_offset + bank_rows_h + 3 * mm,
        sum(totals_row_heights) + stamp_h,
    )
    one_page_minimum_totals_top = (
        sign_offset + terms_bottom_after_sign_offset + 12 * mm
    )
    item_rows_h = sum(row_h for _, _, row_h in item_records)
    minimum_totals_top = one_page_minimum_totals_top
    available_pad_h = max(
        0,
        table_top - item_header_h - item_rows_h - 4 * mm - minimum_totals_top,
    )
    pad_rows = min(
        max(0, min_rows - len(item_records)),
        int(available_pad_h // base_row_h),
    )

    y = table_top - item_header_h
    for r, (values, layouts, row_h) in enumerate(item_records):
        y -= row_h
        if r % 2 == 0:
            c.setFillColor(colors.HexColor("#FAFAFA"))
            c.rect(L, y, table_width, row_h, stroke=0, fill=1)
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.4)
        c.rect(L, y, table_width, row_h, stroke=1, fill=0)
        cx_b = L
        for w in col_widths[:-1]:
            cx_b += w
            c.line(cx_b, y, cx_b, y + row_h)

        c.setFillColor(colors.black)
        cx = L
        for i, value in enumerate(values):
            align = "left" if i == 1 else ("center" if i in (0, 2, 3) else "right")
            pad = 1.5 * mm
            _draw_text_layout(
                c,
                cx + pad,
                y,
                col_widths[i] - 2 * pad,
                row_h,
                layouts[i],
                align=align,
            )
            cx += col_widths[i]

    for k in range(pad_rows):
        y -= base_row_h
        if (len(item_records) + k) % 2 == 0:
            c.setFillColor(colors.HexColor("#FAFAFA"))
            c.rect(L, y, table_width, base_row_h, stroke=0, fill=1)
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.4)
        c.rect(L, y, table_width, base_row_h, stroke=1, fill=0)
        cx_b = L
        for w in col_widths[:-1]:
            cx_b += w
            c.line(cx_b, y, cx_b, y + base_row_h)

    # ---------- TOTALS ----------
    totals_top = y - 4 * mm
    has_bottom_content = bool(notes_layout["lines"] or terms_layout["lines"])
    continue_bottom_sections = (
        has_bottom_content and totals_top < one_page_minimum_totals_top
    )
    if continue_bottom_sections:
        minimum_totals_top = sign_offset + 12 * mm
    if totals_top < minimum_totals_top:
        raise ValueError("Invoice details do not fit in the available page layout.")
    c.setFillColor(colors.black)
    _draw_text_block(
        c,
        L,
        totals_top - words_title_baseline_offset,
        95 * mm,
        words_title_layout,
    )
    _draw_text_block(
        c, L, totals_top - words_body_baseline_offset, 95 * mm, words_layout
    )

    totals_bottom = totals_top
    for i, (k, v, hl) in enumerate(rows_t):
        row_h = totals_row_heights[i]
        ty = totals_bottom
        if hl:
            c.setFillColor(ORANGE)
        else:
            c.setFillColor(colors.HexColor("#E5E7EB"))
        c.rect(tx, ty - row_h, tw * 0.6, row_h, stroke=1, fill=1)
        c.setFillColor(colors.white if hl else colors.black)
        _draw_text_layout(
            c,
            tx + 2 * mm,
            ty - row_h,
            tw * 0.6 - 4 * mm,
            row_h,
            totals_layouts[i][0],
        )
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.black)
        c.rect(tx + tw * 0.6, ty - row_h, tw * 0.4, row_h, stroke=1, fill=1)
        c.setFillColor(colors.black)
        _draw_text_layout(
            c,
            tx + tw * 0.6 + 2 * mm,
            ty - row_h,
            tw * 0.4 - 4 * mm,
            row_h,
            totals_layouts[i][1],
            align="right",
        )
        totals_bottom -= row_h

    # ---------- BANK DETAILS ----------
    bank_top = totals_top - bank_offset
    bank_row_top = bank_top
    c.setFillColor(colors.black)
    for i, (key_layout, value_layout) in enumerate(bank_layouts):
        row_h = bank_row_heights[i]
        row_y = bank_row_top - row_h
        _draw_text_layout(
            c, L, row_y, 28 * mm, row_h, key_layout
        )
        _draw_text_layout(
            c, bank_value_x, row_y, bank_value_w, row_h, value_layout
        )
        bank_row_top = row_y

    sign_y = totals_top - sign_offset
    c.setFont("Helvetica-Bold", 9)
    c.drawString(L, sign_y, "RECEIVER'S SIGN: ____________________________________")

    c.setFont("Helvetica-Oblique", 9)
    c.setFillColor(colors.grey)
    c.drawRightString(R, sign_y - 6 * mm, "Authorized Signature & Stamp")
    c.line(R - 60 * mm, sign_y - 2 * mm, R, sign_y - 2 * mm)

    sig_file = _asset_path(settings.get("signature_url", ""))
    stamp_file = _asset_path(settings.get("stamp_url", ""))
    try:
        if stamp_file:
            si = ImageReader(stamp_file)
            sw, sh = si.getSize()
            target_h = stamp_h
            target_w = target_h * (sw / sh)
            c.drawImage(si, R - 58 * mm, sign_y - 2 * mm, width=target_w, height=target_h,
                        mask='auto', preserveAspectRatio=True)
        if sig_file:
            sg = ImageReader(sig_file)
            gw, gh = sg.getSize()
            target_h = float(settings.get("signature_height_mm", 14) or 14) * mm
            target_w = target_h * (gw / gh)
            c.drawImage(sg, R - 30 * mm, sign_y - 1 * mm, width=target_w, height=target_h,
                        mask='auto', preserveAspectRatio=True)
    except Exception as e:
        print("PDF image error:", repr(e))
        pass

    c.setFillColor(colors.black)
    if notes_layout["lines"] and not continue_bottom_sections:
        _draw_text_block(
            c, L, sign_y - notes_title_baseline_offset, 95 * mm, notes_title_layout
        )
        _draw_text_block(
            c, L, sign_y - notes_body_baseline_offset, 95 * mm, notes_layout
        )
    if not continue_bottom_sections:
        terms_label_baseline = sign_y - terms_label_baseline_after_sign_offset
        _draw_text_block(c, L, terms_label_baseline, words_max_w, terms_label_layout)
        _draw_text_block(
            c,
            terms_x,
            sign_y - terms_body_baseline_after_sign_offset,
            terms_w,
            terms_layout,
        )
    continuation_pages = (
        _continuation_pages(notes_layout, terms_layout, height)
        if continue_bottom_sections
        else []
    )
    total_pages = 1 + len(continuation_pages)

    c.setFont("Helvetica", 7)
    c.setFillColor(colors.grey)
    c.drawRightString(R, 8 * mm, f"Page 1 of {total_pages}")
    c.showPage()

    for page_number, page_lines in enumerate(continuation_pages, start=2):
        c.setFillColor(colors.black)
        for x, line_y, text, font, size in page_lines:
            c.setFont(font, size)
            c.drawString(x, line_y, text)
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.grey)
        c.drawRightString(R, 8 * mm, f"Page {page_number} of {total_pages}")
        c.showPage()

    c.save()
    return buf.getvalue()
