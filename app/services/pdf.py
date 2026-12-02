from __future__ import annotations

import io
import os
from typing import Iterable

TITLE = "质量月报 / Quality Monthly Report"


def _metric_lines(report) -> list[str]:
    lines = [f"指标 / Metrics (data revision {report.metrics.get('data_revision', 1)})"]
    for row in report.metrics.get("rows", []):
        unit = row.get("unit") or ""
        lines.append(f"  {row.get('label', row.get('key'))}: {row.get('value')} {unit}".rstrip())
    return lines


def _failure_lines(report) -> list[str]:
    lines = ["失败模式 / Failure modes"]
    for mode in report.failure_modes:
        lines.append(
            f"  {mode['code']} {mode['name']}: {mode['occurrences']} cases "
            f"({mode['share_pct']}%)"
        )
    return lines


def report_lines(report) -> list[str]:
    local_end = report.period_end
    lines = [
        TITLE,
        f"报告编号 / Report id: {report.id}",
        f"期间 / Period: {report.period_year}-{report.period_month:02d}",
        f"版本 / Version: v{report.version}    状态 / Status: {report.status}",
        f"数据截至 / Data cut-off (UTC): {local_end.isoformat()}",
        "",
        *_metric_lines(report),
        "",
        *_failure_lines(report),
        "",
        "本月结论 / Conclusion",
        report.conclusion or "（未填写）",
        "",
        "下月改进事项 / Next month improvements",
        report.next_month_improvements or "（未填写）",
        "",
        "本文件由系统生成并归档，不通过邮件或消息自动对外发送。",
    ]
    return lines


def _wrap(text: str, width: int) -> Iterable[str]:
    if not text:
        yield ""
        return
    current = ""
    for char in text:
        current += char
        if len(current) >= width:
            yield current
            current = ""
    if current:
        yield current


def _reportlab_pdf(lines: list[str]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    font_name = "STSong-Light"
    pdfmetrics.registerFont(UnicodeCIDFont(font_name))
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    left, top = 56, height - 64
    body_size, line_height = 11, 16
    y = top
    pdf.setTitle(TITLE)
    pdf.setAuthor("Quality evaluation service")
    pdf.setFont(font_name, body_size)
    usable = width - 2 * left
    for line in lines:
        for chunk in _wrap(line, 52):
            if y < 64:
                pdf.showPage()
                pdf.setFont(font_name, body_size)
                y = top
            pdf.drawString(left, y, chunk)
            y -= line_height
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _escape_pdf_text(text: str) -> str:
    ascii_text = text.encode("ascii", "replace").decode("ascii")
    return ascii_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _minimal_pdf(lines: list[str]) -> bytes:
    """Dependency free PDF 1.4 writer used when the render library is absent."""
    page_height = 842
    leading = 14
    per_page = 48
    pages = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] or [[""]]
    objects: list[bytes] = []

    def add(body: str) -> int:
        objects.append(body.encode("latin-1", "replace"))
        return len(objects)

    pages_id = add("<< /Type /Pages /Kids [] /Count 0 >>")
    font_id = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    page_ids: list[int] = []
    for page in pages:
        content_parts = ["BT", "/F1 11 Tf", f"56 {page_height - 64} Td", "14 TL"]
        for index, line in enumerate(page):
            if index:
                content_parts.append("T*")
            content_parts.append(f"({_escape_pdf_text(line)}) Tj")
        content_parts.append("ET")
        stream = "\n".join(content_parts)
        content_id = add(
            f"<< /Length {len(stream.encode('latin-1', 'replace'))} >>\nstream\n{stream}\nendstream"
        )
        page_id = add(
            "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 595 %d] "
            "/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>"
            % (pages_id, page_height, font_id, content_id)
        )
        page_ids.append(page_id)
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id - 1] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1")
    )
    catalog_id = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")
    catalog_ref = catalog_id
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = [0] * (len(objects) + 1)
    for index, body in enumerate(objects, start=1):
        offsets[index] = out.tell()
        out.write(f"{index} 0 obj\n".encode("latin-1"))
        out.write(body)
        out.write(b"\nendobj\n")
    xref_offset = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    out.write(b"0000000000 65535 f \n")
    for index in range(1, len(objects) + 1):
        out.write(f"{offsets[index]:010d} 00000 n \n".encode("latin-1"))
    out.write(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_ref} 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("latin-1")
    )
    return out.getvalue()


def build_report_pdf(report, force_minimal: bool | None = None) -> bytes:
    lines = report_lines(report)
    if force_minimal is None:
        force_minimal = os.environ.get("PDF_BACKEND", "").lower() == "minimal"
    if force_minimal:
        return _minimal_pdf(lines)
    try:
        return _reportlab_pdf(lines)
    except Exception:
        return _minimal_pdf(lines)
