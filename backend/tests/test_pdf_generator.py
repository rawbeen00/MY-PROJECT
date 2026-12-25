from io import BytesIO

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

import pdf_generator


REPORTLAB_CANVAS = canvas.Canvas
LEFT = 12 * mm
RIGHT = A4[0] - 12 * mm
DETAILS_META_X = LEFT + 120 * mm
DETAILS_META_W = RIGHT - DETAILS_META_X
ITEM_WIDTHS = [12, 56, 12, 14, 20, 26, 20, 26]
ITEM_TABLE_W = sum(ITEM_WIDTHS) * mm


class RecordingCanvas:
    def __init__(self, buffer, pagesize):
        self.inner = REPORTLAB_CANVAS(buffer, pagesize=pagesize)
        self.text_calls = []
        self.rect_calls = []
        self.font = ("Helvetica", 12)
        self.page_index = 1
        self.page_count = 0

    def setFont(self, name, size, *args, **kwargs):
        self.font = (name, size)
        return self.inner.setFont(name, size, *args, **kwargs)

    def drawString(self, x, y, text, *args, **kwargs):
        self.text_calls.append(
            {
                "x": x,
                "y": y,
                "text": str(text),
                "font": self.font[0],
                "size": self.font[1],
                "page": self.page_index,
            }
        )
        return self.inner.drawString(x, y, text, *args, **kwargs)

    def drawRightString(self, x, y, text, *args, **kwargs):
        self.text_calls.append(
            {
                "x": x,
                "y": y,
                "text": str(text),
                "font": self.font[0],
                "size": self.font[1],
                "page": self.page_index,
            }
        )
        return self.inner.drawRightString(x, y, text, *args, **kwargs)

    def showPage(self):
        self.page_count += 1
        self.page_index += 1
        return self.inner.showPage()

    def rect(self, x, y, width, height, *args, **kwargs):
        self.rect_calls.append((x, y, width, height))
        return self.inner.rect(x, y, width, height, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.inner, name)


def build_recorded_pdf(monkeypatch, invoice, settings=None):
    recorded = []

    def recording_canvas(buffer, pagesize):
        instance = RecordingCanvas(buffer, pagesize)
        recorded.append(instance)
        return instance

    monkeypatch.setattr(pdf_generator.canvas, "Canvas", recording_canvas)
    pdf = pdf_generator.build_invoice_pdf(invoice, settings or {})
    assert pdf.startswith(b"%PDF-")
    return pdf, recorded[0]


def layout_for(c, text, width, font="Helvetica", max_size=9, min_size=7, preferred_lines=1):
    return pdf_generator._fit_text_layout(
        c,
        text,
        width,
        font,
        max_size=max_size,
        min_size=min_size,
        preferred_lines=preferred_lines,
    )


def assert_layout_inside(recorder, layout, x, y, width, height):
    lines = layout["lines"]
    calls = [
        call
        for call in recorder.text_calls
        if call["text"] in lines
        and call["x"] >= x - 0.01
        and call["x"] + pdfmetrics.stringWidth(
            call["text"], call["font"], call["size"]
        ) <= x + width + 0.01
        and call["y"]
        + pdfmetrics.getDescent(call["font"]) * call["size"] / 1000
        >= y - 0.01
        and call["y"]
        + pdfmetrics.getAscent(call["font"]) * call["size"] / 1000
        <= y + height + 0.01
    ]
    assert [call["text"] for call in calls] == lines
    for call in calls:
        ascent = pdfmetrics.getAscent(call["font"]) * call["size"] / 1000
        descent = pdfmetrics.getDescent(call["font"]) * call["size"] / 1000
        assert call["y"] + descent >= y - 0.01
        assert call["y"] + ascent <= y + height + 0.01


def normalized(value):
    return "".join(str(value).split())


def details_rectangles(recorder):
    left_body = max(
        (
            rect
            for rect in recorder.rect_calls
            if rect[0] == pytest.approx(LEFT)
            and rect[2] == pytest.approx(110 * mm)
        ),
        key=lambda rect: rect[3],
    )
    right_outer = next(
        rect
        for rect in recorder.rect_calls
        if rect[0] == pytest.approx(DETAILS_META_X)
        and rect[2] == pytest.approx(DETAILS_META_W)
    )
    return left_body, right_outer


@pytest.mark.parametrize(
    "lpo_number",
    [
        "CK-LPO-98562-S-555",
        "CK-LPO-98562-S-555-EXTENDED-2026",
        "CK-12345",
    ],
)
def test_lpo_fits_and_customer_invoice_details_share_bounds(monkeypatch, lpo_number):
    invoice = {
        "invoice_no": "AF-000376",
        "date": "2026-12-25",
        "lpo_no": lpo_number,
        "customer": {"address": "Short address"},
        "items": [],
    }
    pdf, recorder = build_recorded_pdf(monkeypatch, invoice)
    assert len(pdf) > 500

    value_x = DETAILS_META_X + DETAILS_META_W * 0.5 + 2 * mm
    value_w = DETAILS_META_W * 0.5 - 4 * mm
    lpo_layout = layout_for(
        recorder,
        lpo_number,
        value_w,
        min_size=8,
        preferred_lines=3,
    )
    lpo_row = min(
        (
            rect
            for rect in recorder.rect_calls
            if rect[0] == pytest.approx(DETAILS_META_X)
            and rect[2] == pytest.approx(DETAILS_META_W * 0.5)
        ),
        key=lambda rect: rect[1],
    )
    assert normalized("".join(lpo_layout["lines"])) == normalized(lpo_number)
    assert lpo_layout["size"] >= 8
    if lpo_number == "CK-LPO-98562-S-555":
        assert lpo_layout["size"] == 9
        assert len(lpo_layout["lines"]) <= 2
    elif lpo_number == "CK-12345":
        assert lpo_layout["size"] == 9
    assert_layout_inside(
        recorder, lpo_layout, value_x, lpo_row[1], value_w, lpo_row[3]
    )

    left_body, right_outer = details_rectangles(recorder)
    left_bottom = left_body[1]
    left_top = left_body[1] + left_body[3] + 6 * mm
    right_bottom = right_outer[1]
    right_top = right_outer[1] + right_outer[3]
    assert left_top == pytest.approx(right_top)
    assert left_bottom == pytest.approx(right_bottom)

    table_header = max(
        (
            rect
            for rect in recorder.rect_calls
            if rect[0] == pytest.approx(LEFT)
            and rect[2] == pytest.approx(ITEM_TABLE_W)
        ),
        key=lambda rect: rect[1] + rect[3],
    )
    assert table_header[1] + table_header[3] <= left_bottom - 6 * mm + 0.01


def test_long_customer_fields_wrap_inside_equal_height_details(monkeypatch):
    customer = {
        "customer_trn": "TRN-123456789012345678901234567890",
        "contact_person": "A very long customer contact person name",
        "company_name": "A very long company name for the invoice customer LLC",
        "address": (
            "Warehouse 14, Industrial Area 2, Ajman, UAE, near the north entrance, "
            "behind the main loading yard, building B"
        ),
        "phone": "+971 50 123 4567",
        "email": "accounts.department.for.long.company.name@example.invalid",
    }
    _, recorder = build_recorded_pdf(
        monkeypatch,
        {"invoice_no": "AF-000376", "customer": customer, "items": []},
    )
    label_w = 32 * mm
    value_x = LEFT + label_w + 2 * mm
    value_w = 110 * mm - label_w - 4 * mm
    row_rects = [
        rect
        for rect in recorder.rect_calls
        if rect[0] == pytest.approx(LEFT)
        and rect[2] == pytest.approx(label_w)
    ]
    assert len(row_rects) == 6

    for index, key in enumerate(
        ("customer_trn", "contact_person", "company_name", "address", "phone", "email")
    ):
        layout = layout_for(
            recorder,
            customer[key],
            value_w,
            max_size=8.5 if index == 3 else 9,
            min_size=8,
            preferred_lines=3,
        )
        assert normalized("".join(layout["lines"])) == normalized(customer[key])
        assert layout["size"] >= 8
        if index in (1, 2, 5):
            assert layout["size"] >= 8.5
        assert_layout_inside(
            recorder,
            layout,
            value_x,
            row_rects[index][1],
            value_w,
            row_rects[index][3],
        )

    left_body, right_outer = details_rectangles(recorder)
    assert left_body[1] == pytest.approx(right_outer[1])
    assert left_body[1] + left_body[3] + 6 * mm == pytest.approx(
        right_outer[1] + right_outer[3]
    )


def test_long_item_description_notes_and_terms_are_not_truncated(monkeypatch):
    description = (
        "Custom made reception counter with integrated storage, concealed cable "
        "management, solid surface top, adjustable shelves, premium hinges, "
        "and installation at the customer's location"
    )
    notes = (
        "Delivery must be coordinated with the site manager. Confirm access, "
        "parking, elevator dimensions, loading bay availability, security "
        "clearance, installation timing, and the receiving contact before "
        "dispatch. Notify the customer if any part of the schedule changes."
    )
    terms = (
        "Goods remain the property of the supplier until payment is received in full. "
        "Report visible delivery damage within two working days. The customer is "
        "responsible for providing safe site access and confirming measurements "
        "before installation. Any changes to the agreed scope or delivery date "
        "must be approved in writing by both parties."
    )
    invoice = {
        "invoice_no": "AF-000376",
        "amount_words": "ONE THOUSAND TWO HUNDRED THIRTY FOUR DIRHAMS ONLY",
        "total": 1.2345678901234568e23,
        "gross_total": 1.2345678901234568e23,
        "vat_total": 6.172839450617284e21,
        "net_total": 1.2962962841896295e23,
        "notes": notes,
        "terms": terms,
        "items": [
            {
                "description": description,
                "qty": 1,
                "unit_price": 1234,
                "vat_percent": 5,
                "total_excl": 1234,
                "total_incl": 1295.7,
            }
        ],
    }
    pdf, recorder = build_recorded_pdf(
        monkeypatch,
        invoice,
        {
            "bank_name": "Local Test Bank",
            "account_title": "Ansary Furniture",
            "account_number": "0000000000",
            "currency": "AED",
        },
    )
    assert len(pdf) > 500

    description_layout = layout_for(
        recorder,
        description,
        (56 - 3) * mm,
        preferred_lines=2,
    )
    table_rows = [
        rect
        for rect in recorder.rect_calls
        if rect[0] == pytest.approx(LEFT)
        and rect[2] == pytest.approx(ITEM_TABLE_W)
    ]
    table_rows.sort(key=lambda rect: rect[1] + rect[3], reverse=True)
    item_row = table_rows[1]
    description_x = LEFT + 12 * mm + 1.5 * mm
    description_w = 56 * mm - 3 * mm
    assert_layout_inside(
        recorder,
        description_layout,
        description_x,
        item_row[1],
        description_w,
        item_row[3],
    )
    assert item_row[3] >= pdf_generator._text_height(description_layout)

    words_w = 95 * mm
    notes_layout = layout_for(
        recorder, notes, words_w, max_size=8.5, preferred_lines=2
    )
    terms_x = LEFT
    terms_w = words_w
    terms_layout = layout_for(
        recorder,
        terms,
        terms_w,
        max_size=8,
        min_size=7,
        preferred_lines=3,
    )
    note_calls = [
        call for call in recorder.text_calls if call["text"] in notes_layout["lines"]
    ]
    term_calls = [
        call for call in recorder.text_calls if call["text"] in terms_layout["lines"]
    ]
    assert normalized("".join(call["text"] for call in note_calls)) == normalized(notes)
    assert normalized("".join(call["text"] for call in term_calls)) == normalized(terms)
    assert len(notes_layout["lines"]) > 1
    assert len(terms_layout["lines"]) > 1
    note_last_line = min(note_calls, key=lambda call: call["y"])
    terms_label = next(
        call
        for call in recorder.text_calls
        if call["text"] == "Terms & Conditions:"
    )
    assert terms_label["size"] == 9
    assert not any(
        call["text"] == "T&C Applied:" for call in recorder.text_calls
    )
    note_bottom = note_last_line["y"] + pdfmetrics.getDescent(
        note_last_line["font"]
    ) * note_last_line["size"] / 1000
    terms_top = terms_label["y"] + pdfmetrics.getAscent(
        terms_label["font"]
    ) * terms_label["size"] / 1000
    assert note_bottom - terms_top == pytest.approx(3 * mm)
    terms_first_line = max(term_calls, key=lambda call: call["y"])
    notes_first_line = max(note_calls, key=lambda call: call["y"])
    assert terms_label["x"] == pytest.approx(LEFT)
    assert terms_first_line["x"] == pytest.approx(LEFT)
    assert terms_first_line["y"] == pytest.approx(terms_label["y"] - 4 * mm)
    assert notes_first_line["x"] == pytest.approx(LEFT)
    bank_name = next(
        call for call in recorder.text_calls if call["text"] == "Bank Name:"
    )
    bank_name_value = next(
        call for call in recorder.text_calls if call["text"] == "Local Test Bank"
    )
    words_layout = layout_for(
        recorder,
        invoice["amount_words"],
        words_w,
        font="Helvetica-Bold",
        max_size=9.5,
        min_size=7,
        preferred_lines=2,
    )
    words_calls = [
        call
        for call in recorder.text_calls
        if call["text"] in words_layout["lines"]
    ]
    words_last_line = min(words_calls, key=lambda call: call["y"])
    words_first_line = max(words_calls, key=lambda call: call["y"])
    words_title_call = next(
        call
        for call in recorder.text_calls
        if call["text"] == "Net Total in Words:"
    )
    assert words_first_line["y"] == pytest.approx(words_title_call["y"] - 4 * mm)
    words_bottom = words_last_line["y"] + pdfmetrics.getDescent(
        words_last_line["font"]
    ) * words_last_line["size"] / 1000
    bank_top = max(
        call["y"] + pdfmetrics.getAscent(call["font"]) * call["size"] / 1000
        for call in (bank_name, bank_name_value)
    )
    assert words_bottom - bank_top == pytest.approx(
        5.5 * mm
        - pdfmetrics.getAscent("Helvetica-Bold") * 9.5 / 1000
    )
    assert bank_name_value["x"] + pdfmetrics.stringWidth(
        bank_name_value["text"], bank_name_value["font"], bank_name_value["size"]
    ) <= LEFT + 100 * mm - 2 * mm
    sign_call = next(
        call
        for call in recorder.text_calls
        if call["text"].startswith("RECEIVER'S SIGN:")
    )
    notes_title = next(
        call for call in recorder.text_calls if call["text"] == "Notes:"
    )
    assert bank_name["y"] > sign_call["y"] > notes_title["y"]
    assert notes_title["y"] > max(call["y"] for call in note_calls)
    assert min(call["y"] for call in note_calls) > max(
        call["y"] for call in term_calls
    )
    for layout, calls, x, width in (
        (notes_layout, note_calls, LEFT, words_w),
        (terms_layout, term_calls, terms_x, terms_w),
    ):
        assert [call["text"] for call in calls] == layout["lines"]
        for call in calls:
            assert call["x"] >= x - 0.01
            assert call["x"] + pdfmetrics.stringWidth(
                call["text"], call["font"], call["size"]
            ) <= x + width + 0.01
            assert call["y"] + pdfmetrics.getDescent(
                call["font"]
            ) * call["size"] / 1000 >= 12 * mm

    total_cells = [
        rect
        for rect in recorder.rect_calls
        if rect[0] == pytest.approx(LEFT + 100 * mm)
        and rect[2] == pytest.approx((RIGHT - (LEFT + 100 * mm)) * 0.6)
    ]
    assert len(total_cells) == 5
    total_table_top = max(rect[1] + rect[3] for rect in total_cells)
    words_title_top = words_title_call["y"] + pdfmetrics.getAscent(
        words_title_call["font"]
    ) * words_title_call["size"] / 1000
    assert words_title_top == pytest.approx(total_table_top)
    sign_call = next(
        call
        for call in recorder.text_calls
        if call["text"].startswith("RECEIVER'S SIGN:")
    )
    assert sign_call["y"] - 2 * mm + 22 * mm <= min(
        rect[1] for rect in total_cells
    )
    totals_x = LEFT + 100 * mm
    totals_w = RIGHT - totals_x
    total_value_x = totals_x + totals_w * 0.6 + 2 * mm
    total_value_w = totals_w * 0.4 - 4 * mm
    large_total_layout = layout_for(
        recorder,
        pdf_generator._fmt(invoice["total"]),
        total_value_w,
        font="Helvetica-Bold",
    )
    assert len(large_total_layout["lines"]) > 1
    assert normalized("".join(large_total_layout["lines"])) == normalized(
        pdf_generator._fmt(invoice["total"])
    )
    first_total_value = max(
        (
            rect
            for rect in recorder.rect_calls
            if rect[0] == pytest.approx(totals_x + totals_w * 0.6)
            and rect[2] == pytest.approx(totals_w * 0.4)
        ),
        key=lambda rect: rect[1] + rect[3],
    )
    assert first_total_value[3] >= pdf_generator._text_height(large_total_layout)
    assert_layout_inside(
        recorder,
        large_total_layout,
        total_value_x,
        first_total_value[1],
        total_value_w,
        first_total_value[3],
    )
    lowest_item_bottom = min(rect[1] for rect in table_rows[1:])
    highest_totals_top = max(rect[1] + rect[3] for rect in total_cells)
    assert highest_totals_top < lowest_item_bottom


def test_short_notes_and_terms_follow_signature(monkeypatch):
    invoice = {
        "invoice_no": "AF-000376",
        "notes": "Short delivery note.",
        "terms": "Payment due on receipt.",
        "items": [],
    }
    pdf, recorder = build_recorded_pdf(
        monkeypatch, invoice, {"bank_name": "Local Test Bank"}
    )
    assert len(pdf) > 500
    assert recorder.page_count == 1

    bank_name = next(
        call for call in recorder.text_calls if call["text"] == "Bank Name:"
    )
    sign_call = next(
        call
        for call in recorder.text_calls
        if call["text"].startswith("RECEIVER'S SIGN:")
    )
    notes_title = next(
        call for call in recorder.text_calls if call["text"] == "Notes:"
    )
    terms_label = next(
        call
        for call in recorder.text_calls
        if call["text"] == "Terms & Conditions:"
    )
    terms_text = next(
        call for call in recorder.text_calls if call["text"] == "Payment due on receipt."
    )
    assert bank_name["y"] > sign_call["y"] > notes_title["y"] > terms_label["y"]
    assert terms_text["x"] == pytest.approx(LEFT)
    assert terms_text["y"] == pytest.approx(terms_label["y"] - 4 * mm)
    assert terms_label["y"] + pdfmetrics.getDescent(
        terms_label["font"]
    ) * terms_label["size"] / 1000 >= 8 * mm


def test_long_notes_and_terms_continue_across_pages_without_losing_text(monkeypatch):
    notes = "Long note content " * 2000
    terms = "Long terms content " * 2000
    invoice = {
        "notes": notes,
        "terms": terms,
        "items": [],
    }
    pdf, recorder = build_recorded_pdf(monkeypatch, invoice)

    assert len(pdf) > 500
    assert recorder.page_count > 1
    assert any(
        call["text"] == f"Page {recorder.page_count} of {recorder.page_count}"
        for call in recorder.text_calls
    )

    notes_layout = layout_for(
        recorder, notes, 95 * mm, max_size=8.5, preferred_lines=2
    )
    terms_layout = layout_for(
        recorder, terms, 95 * mm, max_size=8, min_size=7, preferred_lines=3
    )
    note_calls = [
        call for call in recorder.text_calls if call["text"] in notes_layout["lines"]
    ]
    terms_calls = [
        call for call in recorder.text_calls if call["text"] in terms_layout["lines"]
    ]
    assert normalized("".join(call["text"] for call in note_calls)) == normalized(notes)
    assert normalized("".join(call["text"] for call in terms_calls)) == normalized(terms)
    assert {call["page"] for call in note_calls + terms_calls} - {1}


@pytest.mark.parametrize("long_section", ["notes", "terms"])
def test_each_bottom_section_can_overflow_independently(monkeypatch, long_section):
    long_text = f"Long {long_section} content " * 1200
    invoice = {
        "notes": long_text if long_section == "notes" else "Short note.",
        "terms": long_text if long_section == "terms" else "Short terms.",
        "items": [],
    }
    pdf, recorder = build_recorded_pdf(monkeypatch, invoice)

    assert len(pdf) > 500
    assert recorder.page_count > 1
    long_layout = layout_for(
        recorder,
        long_text,
        95 * mm,
        max_size=8.5 if long_section == "notes" else 8,
        min_size=7,
        preferred_lines=2 if long_section == "notes" else 3,
    )
    rendered_lines = [
        call
        for call in recorder.text_calls
        if call["text"] in long_layout["lines"]
    ]
    assert normalized("".join(call["text"] for call in rendered_lines)) == normalized(
        long_text
    )
    assert any(call["page"] > 1 for call in rendered_lines)
