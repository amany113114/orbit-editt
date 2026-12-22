import os
import uuid
import logging
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

from app.core_utils import TEMP_DIR, escape_pdf_text, make_download_response, sanitize_filename

logger = logging.getLogger("orbit.cv_maker")
router = APIRouter(prefix="/api/generate-cv", tags=["CV Maker"])

os.makedirs(TEMP_DIR, exist_ok=True)


class CVExperienceItem(BaseModel):
    title: str = "Senior Fullstack Engineer"
    company: str = "TechCorp Solutions"
    dates: str = "2023 - Present"
    location: str = "Gurugram, India"
    description: str = "Led architecture and development of high-throughput web applications."


class CVEducationItem(BaseModel):
    degree: str = "B.Tech in Computer Science"
    school: str = "Indian Institute of Technology (IIT)"
    dates: str = "2019 - 2023"
    location: str = "New Delhi, India"


class CVRequest(BaseModel):
    full_name: str = "Aman Sharma"
    job_title: str = "Senior Software & AI Engineer"
    email: str = "aman.sharma@example.com"
    phone: str = "+91 98765 43210"
    location: str = "New Delhi, India"
    website: Optional[str] = ""
    summary: str = ""
    skills: List[str] = []
    template: str = "modern"  # modern, executive, minimal
    experience: List[CVExperienceItem] = []
    education: List[CVEducationItem] = []


def _build_cv_pdf_sync(req: CVRequest) -> tuple[str, str]:
    file_id = uuid.uuid4().hex[:8]
    clean_name = sanitize_filename(req.full_name, default="Candidate", max_len=40)
    output_filepath = os.path.join(TEMP_DIR, f"orbit_cv_{clean_name}_{file_id}.pdf")

    doc = SimpleDocTemplate(
        output_filepath, pagesize=letter, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36
    )
    story = []
    styles = getSampleStyleSheet()

    tpl = (req.template or "modern").lower().strip()
    if tpl == "executive":
        primary_color = colors.HexColor("#1A365D")
        accent_color = colors.HexColor("#2B6CB0")
        rule_color = colors.HexColor("#CBD5E1")
    elif tpl == "minimal":
        primary_color = colors.HexColor("#111827")
        accent_color = colors.HexColor("#4B5563")
        rule_color = colors.HexColor("#E5E7EB")
    else:  # modern
        primary_color = colors.HexColor("#0F172A")
        accent_color = colors.HexColor("#0284C7")
        rule_color = colors.HexColor("#94A3B8")

    title_style = ParagraphStyle(
        "CVTitle", parent=styles["Heading1"], fontSize=24, fontName="Helvetica-Bold", textColor=primary_color, spaceAfter=2
    )
    subtitle_style = ParagraphStyle(
        "CVSubtitle", parent=styles["Heading2"], fontSize=12, fontName="Helvetica-Bold", textColor=accent_color, spaceAfter=8
    )
    contact_style = ParagraphStyle(
        "CVContact", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#475569"), leading=13
    )
    section_heading = ParagraphStyle(
        "CVSection",
        parent=styles["Heading2"],
        fontSize=11,
        fontName="Helvetica-Bold",
        textColor=primary_color,
        spaceBefore=10,
        spaceAfter=4,
    )
    body_bold = ParagraphStyle(
        "CVBodyBold", parent=styles["Normal"], fontSize=10, fontName="Helvetica-Bold", textColor=colors.HexColor("#1E293B")
    )
    body_style = ParagraphStyle(
        "CVBody", parent=styles["Normal"], fontSize=9.5, textColor=colors.HexColor("#334155"), leading=13.5
    )

    # Header
    story.append(Paragraph(escape_pdf_text(req.full_name), title_style))
    story.append(Paragraph(escape_pdf_text(req.job_title), subtitle_style))

    contact_parts = [p for p in [req.email, req.phone, req.location, req.website or ""] if p and p.strip()]
    story.append(Paragraph(escape_pdf_text("  |  ".join(contact_parts)), contact_style))
    story.append(Spacer(1, 8))
    story.append(HRFlowable(width="100%", thickness=2.0, color=accent_color, spaceAfter=12))

    # Summary
    if (req.summary or "").strip():
        story.append(Paragraph("PROFESSIONAL SUMMARY", section_heading))
        story.append(Paragraph(escape_pdf_text(req.summary), body_style))
        story.append(Spacer(1, 10))

    # Experience
    if req.experience:
        story.append(Paragraph("WORK EXPERIENCE", section_heading))
        story.append(HRFlowable(width="100%", thickness=0.75, color=rule_color, spaceAfter=8))
        for exp in req.experience:
            header_table = Table(
                [[
                    Paragraph(f"<b>{escape_pdf_text(exp.title)}</b> — {escape_pdf_text(exp.company)}", body_bold),
                    Paragraph(
                        f"<i>{escape_pdf_text(exp.dates)} | {escape_pdf_text(exp.location)}</i>",
                        ParagraphStyle("RightExp", parent=contact_style, alignment=2),
                    ),
                ]],
                colWidths=[355, 185],
            )
            header_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story.append(header_table)
            if (exp.description or "").strip():
                story.append(Paragraph(escape_pdf_text(exp.description), body_style))
            story.append(Spacer(1, 8))

    # Education
    if req.education:
        story.append(Paragraph("EDUCATION", section_heading))
        story.append(HRFlowable(width="100%", thickness=0.75, color=rule_color, spaceAfter=8))
        for edu in req.education:
            edu_table = Table(
                [[
                    Paragraph(f"<b>{escape_pdf_text(edu.degree)}</b> — {escape_pdf_text(edu.school)}", body_bold),
                    Paragraph(
                        f"<i>{escape_pdf_text(edu.dates)} | {escape_pdf_text(edu.location)}</i>",
                        ParagraphStyle("RightEdu", parent=contact_style, alignment=2),
                    ),
                ]],
                colWidths=[355, 185],
            )
            edu_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story.append(edu_table)
            story.append(Spacer(1, 6))

    # Skills
    clean_skills = [s.strip() for s in (req.skills or []) if s and s.strip()]
    if clean_skills:
        story.append(Paragraph("SKILLS & TECHNOLOGIES", section_heading))
        story.append(HRFlowable(width="100%", thickness=0.75, color=rule_color, spaceAfter=8))
        story.append(Paragraph(escape_pdf_text(", ".join(clean_skills)), body_style))

    doc.build(story)
    return output_filepath, f"CV_{clean_name}.pdf"


@router.post("")
async def generate_cv_pdf(req: CVRequest):
    if not (req.full_name or "").strip():
        raise HTTPException(status_code=400, detail="Full name is required.")
    output_filepath, dl_name = await run_in_threadpool(_build_cv_pdf_sync, req)
    return make_download_response(output_filepath, dl_name, "application/pdf")
