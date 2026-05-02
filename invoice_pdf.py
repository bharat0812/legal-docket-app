"""PDF invoice renderer for the Legal Time Docket app.

Generates a two-section PDF that mirrors the Ahmad Adam Law sample:
  Page 1: firm header, INVOICE block, BILL TO, Re:, line-item table,
          summary totals (fees, disbursements, subtotal, HST, retainer, total due)
  Page 2 (if needed): overflow line items + DISBURSEMENTS + PAYMENT INSTRUCTIONS

Usage:
    pdf_bytes = render_invoice_pdf(invoice, matter, entries, settings)
    Path("data/invoices/INV-0001.pdf").write_bytes(pdf_bytes)
"""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path
from typing import Sequence

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    HRFlowable,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from db import Invoice, Matter, Settings, TimeEntry

# ---------------------------------------------------------------------------
# Colour palette  (matches the black/grey/white aesthetic of the sample)
# ---------------------------------------------------------------------------
_BLACK = colors.HexColor("#000000")
_DARK = colors.HexColor("#222222")
_MID = colors.HexColor("#555555")
_LIGHT = colors.HexColor("#dddddd")
_WHITE = colors.white

PAGE_W, PAGE_H = LETTER
L_MARGIN = R_MARGIN = 0.75 * inch
T_MARGIN = B_MARGIN = 0.75 * inch

# ---------------------------------------------------------------------------
# Paragraph styles
# ---------------------------------------------------------------------------
_base = getSampleStyleSheet()


def _style(
    name: str,
    font: str = "Helvetica",
    size: float = 9,
    leading: float = 12,
    align=TA_LEFT,
    color=_DARK,
    space_after: float = 0,
    space_before: float = 0,
) -> ParagraphStyle:
    return ParagraphStyle(
        name,
        fontName=font,
        fontSize=size,
        leading=leading,
        alignment=align,
        textColor=color,
        spaceAfter=space_after,
        spaceBefore=space_before,
    )


_FIRM_NAME = _style("FirmName", "Helvetica-Bold", 16, 20, TA_LEFT)
_FIRM_TAG = _style("FirmTag", "Helvetica", 8, 10, TA_LEFT, _MID)
_FIRM_CONTACT = _style("FirmContact", "Helvetica", 8, 11, TA_LEFT, _MID)
_SECTION_HEAD = _style("SectionHead", "Helvetica-Bold", 9, 12, TA_LEFT)
_BODY = _style("Body", "Helvetica", 9, 12, TA_LEFT)
_BODY_R = _style("BodyR", "Helvetica", 9, 12, TA_RIGHT)
_BODY_SMALL = _style("BodySmall", "Helvetica", 8, 10, TA_LEFT, _MID)
_INVOICE_TITLE = _style("InvoiceTitle", "Helvetica-Bold", 18, 22, TA_RIGHT)
_TOTAL_LABEL = _style("TotalLabel", "Helvetica-Bold", 10, 13, TA_RIGHT)
_TOTAL_VALUE = _style("TotalValue", "Helvetica-Bold", 10, 13, TA_RIGHT)


# ---------------------------------------------------------------------------
# Helper – money formatting
# ---------------------------------------------------------------------------

def _money(val: float) -> str:
    return f"${val:,.2f}"


def _fmt_date(d: date) -> str:
    return d.strftime("%B %d, %Y")


# ---------------------------------------------------------------------------
# Main renderer
# ---------------------------------------------------------------------------

def render_invoice_pdf(
    invoice: Invoice,
    matter: Matter,
    entries: Sequence[TimeEntry],
    settings: Settings,
) -> bytes:
    """Return the raw PDF bytes for the given invoice."""

    buf = io.BytesIO()
    usable_w = PAGE_W - L_MARGIN - R_MARGIN

    doc = BaseDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=L_MARGIN,
        rightMargin=R_MARGIN,
        topMargin=T_MARGIN,
        bottomMargin=B_MARGIN,
        title=invoice.invoice_no,
    )

    frame = Frame(L_MARGIN, B_MARGIN, usable_w, PAGE_H - T_MARGIN - B_MARGIN, id="main")
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame])])

    story: list = []

    # -----------------------------------------------------------------------
    # Firm header
    # -----------------------------------------------------------------------
    firm = settings.firm_name or settings.lawyer_name or "Law Firm"
    story.append(Paragraph(firm.upper(), _FIRM_NAME))
    story.append(Paragraph("P R O F E S S I O N A L  C O R P O R A T I O N", _FIRM_TAG))
    story.append(Spacer(1, 4))

    contact_parts = []
    if settings.firm_address:
        contact_parts.append(settings.firm_address)
    if settings.firm_phone:
        contact_parts.append(f"T: {settings.firm_phone}")
    if settings.firm_email:
        contact_parts.append(f"E: {settings.firm_email}")
    if contact_parts:
        story.append(Paragraph(" | ".join(contact_parts), _FIRM_CONTACT))

    story.append(Spacer(1, 0.15 * inch))
    story.append(HRFlowable(width="100%", thickness=1.5, color=_BLACK))
    story.append(Spacer(1, 0.12 * inch))

    # -----------------------------------------------------------------------
    # INVOICE title + meta block (two-column: left = meta, right = "INVOICE")
    # -----------------------------------------------------------------------
    meta_lines = [
        ["Invoice No.:", invoice.invoice_no],
        ["Date:", _fmt_date(invoice.issue_date)],
        ["Matter No.:", matter.matter_number or "—"],
        ["Payment Due:", settings.payment_terms or "Net 30 Days"],
    ]
    meta_table_data = [
        [Paragraph(lbl, _SECTION_HEAD), Paragraph(val, _BODY)]
        for lbl, val in meta_lines
    ]
    meta_table = Table(meta_table_data, colWidths=[1.2 * inch, 2.0 * inch])
    meta_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))

    invoice_title = Paragraph("INVOICE", _INVOICE_TITLE)
    header_table = Table(
        [[meta_table, invoice_title]],
        colWidths=[3.5 * inch, usable_w - 3.5 * inch],
    )
    header_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 0.18 * inch))

    # -----------------------------------------------------------------------
    # BILL TO block
    # -----------------------------------------------------------------------
    story.append(Paragraph("BILL TO", _SECTION_HEAD))
    story.append(Spacer(1, 3))
    if matter.billing_contact_name:
        story.append(Paragraph(matter.billing_contact_name, _BODY))
    if matter.billing_address_line1:
        story.append(Paragraph(matter.billing_address_line1, _BODY))
    if matter.billing_address_line2:
        story.append(Paragraph(matter.billing_address_line2, _BODY))
    city_line = ", ".join(filter(None, [matter.city, matter.province, matter.postal_code]))
    if city_line:
        story.append(Paragraph(city_line, _BODY))
    if matter.matter_reference:
        story.append(Spacer(1, 4))
        story.append(Paragraph(f"Re: {matter.matter_reference}", _BODY))

    story.append(Spacer(1, 0.15 * inch))

    # -----------------------------------------------------------------------
    # Line-item table: Date | Description | Hours | Rate | Amount
    # -----------------------------------------------------------------------
    col_w = [1.0 * inch, usable_w - 4.0 * inch, 0.65 * inch, 0.7 * inch, 0.85 * inch]

    header_row = [
        Paragraph("Date", _SECTION_HEAD),
        Paragraph("Description", _SECTION_HEAD),
        Paragraph("Hours", _SECTION_HEAD),
        Paragraph("Rate", _SECTION_HEAD),
        Paragraph("Amount", _SECTION_HEAD),
    ]
    rows = [header_row]

    rate = matter.default_rate
    for e in entries:
        amt = round(e.duration_hours * rate, 2)
        narrative = e.final_text or e.polished_draft or e.raw_notes
        rows.append([
            Paragraph(_fmt_date(e.entry_date), _BODY),
            Paragraph(narrative, _BODY),
            Paragraph(f"{e.duration_hours:.2f}", _BODY_R),
            Paragraph(_money(rate), _BODY_R),
            Paragraph(_money(amt), _BODY_R),
        ])

    line_table = Table(rows, colWidths=col_w, repeatRows=1)
    line_table.setStyle(TableStyle([
        # header row
        ("BACKGROUND", (0, 0), (-1, 0), _DARK),
        ("TEXTCOLOR", (0, 0), (-1, 0), _WHITE),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("TOPPADDING", (0, 0), (-1, 0), 5),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
        # data rows
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 1), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 4),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [_WHITE, colors.HexColor("#f7f7f7")]),
        # right-align numeric columns
        ("ALIGN", (2, 0), (4, -1), "RIGHT"),
        # outer border
        ("BOX", (0, 0), (-1, -1), 0.5, _LIGHT),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, _LIGHT),
    ]))
    story.append(line_table)
    story.append(Spacer(1, 0.18 * inch))

    # -----------------------------------------------------------------------
    # Totals block (right-aligned two-column table)
    # -----------------------------------------------------------------------
    totals_data = [
        ["Fees:", _money(invoice.fees_subtotal)],
        ["Disbursements:", _money(invoice.disbursements)],
        ["Subtotal:", _money(invoice.fees_subtotal + invoice.disbursements)],
        [f"HST ({matter.hst_percent:.0f}%):", _money(invoice.hst_amount)],
    ]
    if invoice.retainer_applied > 0:
        totals_data.append(["Retainer Applied:", f"({_money(invoice.retainer_applied)})"])
    totals_data.append(["TOTAL DUE:", _money(invoice.total_due)])

    totals_rows = []
    for i, (lbl, val) in enumerate(totals_data):
        is_total = lbl == "TOTAL DUE:"
        lbl_style = _TOTAL_LABEL if is_total else _BODY_R
        val_style = _TOTAL_VALUE if is_total else _BODY_R
        totals_rows.append([Paragraph(lbl, lbl_style), Paragraph(val, val_style)])

    totals_table = Table(totals_rows, colWidths=[1.4 * inch, 1.2 * inch])
    ts = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
    ]
    total_row_idx = len(totals_rows) - 1
    ts += [
        ("LINEABOVE", (0, total_row_idx), (-1, total_row_idx), 1.5, _BLACK),
        ("TOPPADDING", (0, total_row_idx), (-1, total_row_idx), 5),
    ]
    totals_table.setStyle(TableStyle(ts))

    # float totals to the right
    totals_wrapper = Table(
        [[Spacer(1, 1), totals_table]],
        colWidths=[usable_w - 2.6 * inch, 2.6 * inch],
    )
    totals_wrapper.setStyle(TableStyle([("ALIGN", (1, 0), (1, 0), "RIGHT")]))
    story.append(totals_wrapper)
    story.append(Spacer(1, 0.2 * inch))
    story.append(HRFlowable(width="100%", thickness=0.5, color=_LIGHT))
    story.append(Spacer(1, 0.15 * inch))

    # -----------------------------------------------------------------------
    # DISBURSEMENTS section
    # -----------------------------------------------------------------------
    story.append(Paragraph("DISBURSEMENTS", _SECTION_HEAD))
    story.append(Spacer(1, 3))
    story.append(Paragraph("None." if invoice.disbursements == 0 else _money(invoice.disbursements), _BODY))
    story.append(Spacer(1, 0.15 * inch))
    story.append(HRFlowable(width="100%", thickness=0.5, color=_LIGHT))
    story.append(Spacer(1, 0.15 * inch))

    # -----------------------------------------------------------------------
    # PAYMENT INSTRUCTIONS
    # -----------------------------------------------------------------------
    story.append(Paragraph("PAYMENT INSTRUCTIONS", _SECTION_HEAD))
    story.append(Spacer(1, 4))

    payment_text = (
        f"Payment is due within 30 days of the date of this invoice. "
        f"Please make cheques payable to {firm}, "
        f"or remit by electronic transfer to:"
    )
    story.append(Paragraph(payment_text, _BODY))
    story.append(Spacer(1, 6))

    bank_lines = []
    if settings.bank_name:
        bank_lines.append(["Bank:", settings.bank_name])
    if settings.bank_address:
        bank_lines.append(["Address:", settings.bank_address])
    if settings.bank_transit:
        bank_lines.append(["Transit No.:", settings.bank_transit])
    if settings.bank_institution:
        bank_lines.append(["Institution No.:", settings.bank_institution])
    if settings.bank_account:
        bank_lines.append(["Account No.:", settings.bank_account])

    if bank_lines:
        bank_table = Table(
            [[Paragraph(lbl, _SECTION_HEAD), Paragraph(val, _BODY)] for lbl, val in bank_lines],
            colWidths=[1.2 * inch, 3.0 * inch],
        )
        bank_table.setStyle(TableStyle([
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(bank_table)
        story.append(Spacer(1, 8))

    if settings.interest_clause:
        story.append(Paragraph(settings.interest_clause, _BODY_SMALL))
        story.append(Spacer(1, 6))

    if settings.hst_registration_no:
        story.append(Paragraph(
            f"HST Registration No.: {settings.hst_registration_no}", _BODY_SMALL
        ))

    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Save helper
# ---------------------------------------------------------------------------

def save_invoice_pdf(
    invoice: Invoice,
    matter: Matter,
    entries: Sequence[TimeEntry],
    settings: Settings,
) -> Path:
    """Render and save to data/invoices/<invoice_no>.pdf; return the Path."""
    out_dir = Path(invoice.pdf_path).parent if invoice.pdf_path else Path("./data/invoices")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{invoice.invoice_no}.pdf"
    out_path.write_bytes(render_invoice_pdf(invoice, matter, entries, settings))
    return out_path
