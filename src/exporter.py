from __future__ import annotations

import io
import json
import re
from datetime import datetime
from typing import Any

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from fpdf import FPDF


def _clean_markdown(text: str) -> str:
    """Convert raw markdown/latex markers into clean readable plain text."""
    if not text:
        return ""
    cleaned = text.replace("\\[", "").replace("\\]", "")
    cleaned = re.sub(r"\\text\{([^}]*)\}", r"\1", cleaned)
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]*)`", r"\1", cleaned)
    return cleaned.strip()


def _extract_topic_title(messages: list[dict[str, Any]]) -> str:
    """Derive a clean conversation topic from the first user prompt."""
    for msg in messages:
        if msg.get("role") == "user" and msg.get("content"):
            first_line = msg["content"].strip().splitlines()[0]
            title = first_line[:68].rstrip("?.! ")
            return title[0].upper() + title[1:] if title else "Document Conversation"
    return "Document Conversation"


def _extract_sources(messages: list[dict[str, Any]]) -> list[str]:
    """Extract clean document names and page numbers without technical IDs."""
    seen: list[str] = []
    for msg in messages:
        if msg.get("role") != "tool" or not msg.get("content"):
            continue
        try:
            payload = json.loads(msg["content"])
            for item in payload.get("results", []):
                src = str(item.get("source_file", "")).replace("_", " ").strip()
                page = item.get("page_number")
                label = f"{src} (Page {page})" if page is not None else src
                if label and label not in seen:
                    seen.append(label)
        except Exception:
            continue
    return seen


def _build_qa_pairs(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Pair user questions with final assistant answers."""
    pairs: list[dict[str, str]] = []
    current_q = ""
    for msg in messages:
        role = msg.get("role")
        content = (msg.get("content") or "").strip()
        if role == "user" and content:
            current_q = content
        elif role == "assistant" and content:
            pairs.append({
                "question": current_q,
                "answer": _clean_markdown(content),
            })
            current_q = ""
    return pairs


def generate_docx_bytes(messages: list[dict[str, Any]], topic_override: str | None = None) -> bytes:
    """Create a clean, non-technical RaisingSky Tech DOCX report."""
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(0.8)
        section.left_margin = Inches(0.85)
        section.right_margin = Inches(0.85)

    now_str = datetime.now().strftime("%d %b %Y, %I:%M %p")
    topic = topic_override.strip() if topic_override else _extract_topic_title(messages)
    pairs = _build_qa_pairs(messages)
    sources = _extract_sources(messages)

    # Top Header Table (Brand Left, Date/Time Right)
    table = doc.add_table(rows=1, cols=2)
    table.autofit = True
    left_cell, right_cell = table.rows[0].cells
    p_left = left_cell.paragraphs[0]
    run_brand = p_left.add_run("RaisingSky Tech")
    run_brand.bold = True
    run_brand.font.size = Pt(16)
    run_brand.font.color.rgb = RGBColor(15, 76, 66)

    p_right = right_cell.paragraphs[0]
    p_right.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run_date = p_right.add_run(now_str)
    run_date.font.size = Pt(10)
    run_date.font.color.rgb = RGBColor(100, 116, 112)

    doc.add_paragraph("")

    # Topic Title below header
    p_topic = doc.add_paragraph()
    run_topic = p_topic.add_run(topic)
    run_topic.bold = True
    run_topic.font.size = Pt(20)
    run_topic.font.color.rgb = RGBColor(17, 42, 38)

    p_sub = doc.add_paragraph()
    run_sub = p_sub.add_run("Conversation Record")
    run_sub.italic = True
    run_sub.font.size = Pt(10.5)
    run_sub.font.color.rgb = RGBColor(95, 110, 106)

    doc.add_paragraph("_" * 72)

    for idx, item in enumerate(pairs, start=1):
        if item["question"]:
            pq = doc.add_paragraph()
            rq_lbl = pq.add_run(f"Question {idx}: ")
            rq_lbl.bold = True
            rq_lbl.font.size = Pt(11)
            rq_lbl.font.color.rgb = RGBColor(15, 76, 66)

            rq_txt = pq.add_run(item["question"])
            rq_txt.bold = True
            rq_txt.font.size = Pt(11)
            rq_txt.font.color.rgb = RGBColor(25, 35, 33)

        pa = doc.add_paragraph()
        ra_lbl = pa.add_run("Answer:\n")
        ra_lbl.bold = True
        ra_lbl.font.size = Pt(10.5)
        ra_lbl.font.color.rgb = RGBColor(15, 76, 66)

        ra_txt = pa.add_run(item["answer"])
        ra_txt.font.size = Pt(10.5)
        ra_txt.font.color.rgb = RGBColor(35, 42, 40)
        doc.add_paragraph("")

    if sources:
        ps = doc.add_paragraph()
        rs = ps.add_run("Referenced Documents: " + ", ".join(sources))
        rs.italic = True
        rs.font.size = Pt(9.5)
        rs.font.color.rgb = RGBColor(100, 115, 110)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def generate_pdf_bytes(messages: list[dict[str, Any]], topic_override: str | None = None) -> bytes:
    """Create a clean, non-technical RaisingSky Tech PDF report."""
    now_str = datetime.now().strftime("%d %b %Y, %I:%M %p")
    topic = topic_override.strip() if topic_override else _extract_topic_title(messages)
    pairs = _build_qa_pairs(messages)
    sources = _extract_sources(messages)

    def _latin_safe(val: str) -> str:
        return val.encode("latin-1", "replace").decode("latin-1")

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    # Header: Brand Name & Date/Time
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(15, 76, 66)
    pdf.cell(100, 9, _latin_safe("RaisingSky Tech"), ln=0)

    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(100, 116, 112)
    pdf.cell(0, 9, _latin_safe(now_str), ln=1, align="R")

    pdf.set_draw_color(210, 222, 218)
    pdf.line(10, pdf.get_y() + 2, 200, pdf.get_y() + 2)
    pdf.ln(7)

    # Topic Title below header
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(17, 42, 38)
    pdf.multi_cell(0, 9, _latin_safe(topic))

    pdf.set_font("Helvetica", "I", 10)
    pdf.set_text_color(95, 110, 106)
    pdf.cell(0, 6, _latin_safe("Conversation Summary"), ln=1)
    pdf.ln(5)

    for idx, item in enumerate(pairs, start=1):
        if item["question"]:
            pdf.set_fill_color(234, 243, 240)
            pdf.set_font("Helvetica", "B", 11)
            pdf.set_text_color(15, 76, 66)
            pdf.multi_cell(0, 7, _latin_safe(f"Q{idx}. {item['question']}"), fill=True)
            pdf.ln(3)

        pdf.set_font("Helvetica", "", 10.5)
        pdf.set_text_color(32, 39, 37)
        pdf.multi_cell(0, 6, _latin_safe(item["answer"]))
        pdf.ln(6)

    if sources:
        pdf.set_font("Helvetica", "I", 9.5)
        pdf.set_text_color(100, 115, 110)
        pdf.multi_cell(0, 5.5, _latin_safe("Sources: " + ", ".join(sources)))

    raw_out = pdf.output()
    return bytes(raw_out) if isinstance(raw_out, (bytes, bytearray)) else raw_out.encode("latin-1")