import os
import uuid
import logging
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

from app.core_utils import TEMP_DIR, escape_pdf_text, make_download_response, sanitize_filename

logger = logging.getLogger("orbit.invoice")
router = APIRouter(prefix="/api/generate-invoice", tags=["Indian GST Invoice Generator"])

os.makedirs(TEMP_DIR, exist_ok=True)


class GSTInvoiceItem(BaseModel):
    description: str = "Web Application Development Service"
    hsn_sac: str = "998314"
    quantity: float = 1.0
    unit: str = "NOS"
    unit_price: float = 50000.0


class GSTInvoiceRequest(BaseModel):
    invoice_number: str = "GST/2026-27/089"
    invoice_date: str = ""
    due_date: str = ""

    supplier_name: str = "ORBIT Digital Technologies Pvt. Ltd."
    supplier_address: str = "Plot 42, Cyber City, Sector 24, Gurugram, Haryana - 122002"
    supplier_gstin: str = "06AAAAA0000A1Z5"
    supplier_pan: str = "AAAAA0000A"
    supplier_state: str = "Haryana"
    supplier_state_code: str = "06"

    recipient_name: str = "Apex Tech Enterprises India Pvt. Ltd."
    recipient_address: str = "BKC Complex, Bandra East, Mumbai, Maharashtra - 400051"
    recipient_gstin: str = "27BBBBB1111B1Z2"
    recipient_state: str = "Maharashtra"
    recipient_state_code: str = "27"

    gst_rate: float = 18.0
    is_interstate: bool = True
    place_of_supply: str = "27 - Maharashtra"
    notes: Optional[str] = "Bank Account: HDFC Bank | Account No: 50200012345678 | IFSC: HDFC0000123"

    items: List[GSTInvoiceItem]


def number_to_words_indian(num: float) -> str:
    """Convert numeric amount to Indian Rupee words (Lakhs & Crores)."""
    units = [
        "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
        "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen",
    ]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def convert_below_thousand(n: int) -> str:
        res = ""
        if n >= 100:
            res += units[n // 100] + " Hundred "
            n %= 100
        if n >= 20:
            res += tens[n // 10] + " "
            n %= 10
        if n > 0:
            res += units[n] + " "
        return res

    num = max(0.0, float(num))
    rupees = int(num)
    paise = int(round((num - rupees) * 100))
    if paise >= 100:
        rupees += 1
        paise = 0

    if rupees == 0:
        words = "Zero Rupees"
    else:
        crores = rupees // 10000000
        rupees %= 10000000
        lakhs = rupees // 100000
        rupees %= 100000
        thousands = rupees // 1000
        rupees %= 1000
        parts = []
        if crores > 0:
            parts.append(convert_below_thousand(crores).strip() + " Crore")
        if lakhs > 0:
            parts.append(convert_below_thousand(lakhs).strip() + " Lakh")
        if thousands > 0:
            parts.append(convert_below_thousand(thousands).strip() + " Thousand")
        if rupees > 0:
            parts.append(convert_below_thousand(rupees).strip())
        words = "Rupees " + " ".join(parts).strip()

    if paise > 0:
        words += f" and {convert_below_thousand(paise).strip()} Paise"
    return words + " Only"


def _build_invoice_pdf_sync(req: GSTInvoiceRequest) -> tuple[str, str]:
    file_id = uuid.uuid4().hex[:8]
    clean_num = sanitize_filename(req.invoice_number, default="INV", max_len=40)
    output_filepath = os.path.join(TEMP_DIR, f"orbit_gst_invoice_{clean_num}_{file_id}.pdf")

    inv_date = req.invoice_date.strip() or date.today().isoformat()
    due_date = req.due_date.strip() or "On Receipt / Net 30"
    gst_rate = max(0.0, min(50.0, float(req.gst_rate)))

    doc = SimpleDocTemplate(
        output_filepath, pagesize=letter, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30
    )
    story = []
    styles = getSampleStyleSheet()

    header_style = ParagraphStyle(
        "HeaderStyle", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#111827"), leading=13
    )
    bold_style = ParagraphStyle("BoldStyle", parent=header_style, fontName="Helvetica-Bold")
    hdr_white = ParagraphStyle("HdrWhite", parent=bold_style, textColor=colors.white)
    title_style = ParagraphStyle(
        "TitleStyle",
        parent=styles["Heading1"],
        fontSize=19,
        textColor=colors.HexColor("#0F172A"),
        alignment=1,
        spaceAfter=10,
    )

    story.append(Paragraph("<b>TAX INVOICE</b>", title_style))
    story.append(Spacer(1, 8))

    supplier_info = (
        f"<b>{escape_pdf_text(req.supplier_name)}</b><br/>"
        f"{escape_pdf_text(req.supplier_address)}<br/>"
        f"<b>GSTIN:</b> {escape_pdf_text(req.supplier_gstin)} | <b>PAN:</b> {escape_pdf_text(req.supplier_pan)}<br/>"
        f"<b>State:</b> {escape_pdf_text(req.supplier_state)} (Code: {escape_pdf_text(req.supplier_state_code)})"
    )
    invoice_meta = (
        f"<b>Invoice No:</b> {escape_pdf_text(req.invoice_number)}<br/>"
        f"<b>Invoice Date:</b> {escape_pdf_text(inv_date)}<br/>"
        f"<b>Due Date:</b> {escape_pdf_text(due_date)}<br/>"
        f"<b>Place of Supply:</b> {escape_pdf_text(req.place_of_supply)}"
    )

    meta_table = Table([[Paragraph(supplier_info, header_style), Paragraph(invoice_meta, header_style)]], colWidths=[315, 235])
    meta_table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#0F172A")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
        ("PADDING", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 10))

    recipient_info = (
        f"<b>Details of Receiver / Billed To:</b><br/>"
        f"<b>{escape_pdf_text(req.recipient_name)}</b><br/>"
        f"{escape_pdf_text(req.recipient_address)}<br/>"
        f"<b>GSTIN:</b> {escape_pdf_text(req.recipient_gstin)}<br/>"
        f"<b>State:</b> {escape_pdf_text(req.recipient_state)} (Code: {escape_pdf_text(req.recipient_state_code)})"
    )
    rec_table = Table([[Paragraph(recipient_info, header_style)]], colWidths=[550])
    rec_table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#CBD5E1")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("PADDING", (0, 0), (-1, -1), 9),
    ]))
    story.append(rec_table)
    story.append(Spacer(1, 14))

    # Use "Rs." because ReportLab built-in Helvetica lacks the Unicode ₹ glyph
    headers = ["Item Description", "HSN/SAC", "Qty", "Unit", "Rate (Rs.)", "Amount (Rs.)"]
    table_data = [[Paragraph(f"<b>{h}</b>", hdr_white) for h in headers]]

    taxable_subtotal = 0.0
    for item in req.items:
        qty = max(0.0, float(item.quantity))
        price = max(0.0, float(item.unit_price))
        row_total = qty * price
        taxable_subtotal += row_total
        table_data.append([
            Paragraph(escape_pdf_text(item.description), header_style),
            Paragraph(escape_pdf_text(item.hsn_sac), header_style),
            Paragraph(f"{qty:g}", header_style),
            Paragraph(escape_pdf_text(item.unit), header_style),
            Paragraph(f"Rs. {price:,.2f}", header_style),
            Paragraph(f"Rs. {row_total:,.2f}", header_style),
        ])

    if req.is_interstate:
        igst_amt = (taxable_subtotal * gst_rate) / 100.0
        cgst_amt = sgst_amt = 0.0
        total_tax = igst_amt
    else:
        half = gst_rate / 2.0
        cgst_amt = (taxable_subtotal * half) / 100.0
        sgst_amt = (taxable_subtotal * half) / 100.0
        igst_amt = 0.0
        total_tax = cgst_amt + sgst_amt

    grand_total = taxable_subtotal + total_tax

    table_data.append(["", "", "", "", Paragraph("<b>Taxable Value:</b>", header_style), Paragraph(f"Rs. {taxable_subtotal:,.2f}", header_style)])
    if req.is_interstate:
        table_data.append(["", "", "", "", Paragraph(f"<b>IGST ({gst_rate:g}%):</b>", header_style), Paragraph(f"Rs. {igst_amt:,.2f}", header_style)])
    else:
        table_data.append(["", "", "", "", Paragraph(f"<b>CGST ({gst_rate/2:g}%):</b>", header_style), Paragraph(f"Rs. {cgst_amt:,.2f}", header_style)])
        table_data.append(["", "", "", "", Paragraph(f"<b>SGST ({gst_rate/2:g}%):</b>", header_style), Paragraph(f"Rs. {sgst_amt:,.2f}", header_style)])
    table_data.append(["", "", "", "", Paragraph("<b>Grand Total:</b>", bold_style), Paragraph(f"<b>Rs. {grand_total:,.2f}</b>", bold_style)])

    items_table = Table(table_data, colWidths=[195, 65, 45, 45, 100, 100])
    items_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, len(req.items)), 0.5, colors.HexColor("#CBD5E1")),
        ("LINEBELOW", (4, -1), (5, -1), 1.5, colors.HexColor("#0284C7")),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(items_table)
    story.append(Spacer(1, 14))

    words_box = Table([[Paragraph(f"<b>Amount in Words:</b> {escape_pdf_text(number_to_words_indian(grand_total))}", header_style)]], colWidths=[550])
    words_box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#CBD5E1")),
        ("PADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(words_box)
    story.append(Spacer(1, 16))

    notes_p = Paragraph(f"<b>Notes & Terms:</b><br/>{escape_pdf_text(req.notes or 'Payment due within 30 days.')}", header_style)
    sign_p = Paragraph(
        f"<b>For {escape_pdf_text(req.supplier_name)}</b><br/><br/><br/><b>Authorised Signatory</b>",
        ParagraphStyle("Sign", parent=header_style, alignment=2),
    )
    footer_table = Table([[notes_p, sign_p]], colWidths=[350, 200])
    footer_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(footer_table)

    doc.build(story)
    return output_filepath, f"GST_Invoice_{clean_num}.pdf"


@router.post("")
async def generate_gst_invoice_pdf(req: GSTInvoiceRequest):
    if not req.items:
        raise HTTPException(status_code=400, detail="Invoice must contain at least one item.")
    output_filepath, dl_name = await run_in_threadpool(_build_invoice_pdf_sync, req)
    return make_download_response(output_filepath, dl_name, "application/pdf")
