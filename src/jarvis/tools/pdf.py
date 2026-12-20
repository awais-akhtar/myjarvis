"""Local PDF composition and page editing with exclusive output creation."""
from io import BytesIO
from xml.sax.saxutils import escape

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

from .reading_files import MAX_FILE_BYTES


def load_pdf(path):
    if path.suffix.lower() != ".pdf" or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Use a PDF no larger than 25 MB")
    try:
        document = PdfReader(path)
        if document.is_encrypted or not 1 <= len(document.pages) <= 500:
            raise ValueError("Use an unencrypted PDF with 1 to 500 pages")
        return document
    except (PdfReadError, OSError, IndexError, KeyError) as exc:
        raise ValueError("Unable to read this PDF") from exc


def _save(buffer, target, expected=None):
    buffer.seek(0)
    count = len(PdfReader(buffer).pages)
    if not count or (expected is not None and count != expected):
        raise ValueError("The PDF page count could not be verified")
    with target.open("xb") as output:
        output.write(buffer.getbuffer())
    return {"saved": target.name, "pages": count, "verified": True, "say": f"Created {target.name}."}


def compose(text, target):
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()
    story = []
    for line in text.splitlines():
        if not line.strip():
            story.append(Spacer(1, 8))
            continue
        prefix = next((p for p in ("## ", "# ") if line.startswith(p)), "")
        style = {"## ": "Heading2", "# ": "Heading1", "": "BodyText"}[prefix]
        story.append(Paragraph(escape(line[len(prefix):]), styles[style]))
    buffer = BytesIO()
    SimpleDocTemplate(buffer, title=target.stem).build(story)
    return _save(buffer, target)


def edit(files, source, path, action, first=1, last=0, other="", text=""):
    target = files.resolve(path)
    if target.suffix.lower() != ".pdf" or target.exists():
        raise ValueError("Choose a new PDF file name in the workspace")
    reader = load_pdf(files.resolve(source))
    count = len(reader.pages)
    last = last or first
    if not 1 <= first <= last <= count or action not in {"merge", "extract", "rotate", "remove", "stamp"}:
        raise ValueError("Choose a valid PDF operation and page range")
    writer = PdfWriter()
    for index, page in enumerate(reader.pages, 1):
        selected = first <= index <= last
        if (action == "extract" and not selected) or (action == "remove" and selected):
            continue
        page = writer.add_page(page)
        if selected and action == "rotate":
            page.rotate(90)
        if selected and action == "stamp":
            from reportlab.pdfgen.canvas import Canvas
            if not text.strip() or len(text) > 80:
                raise ValueError("Provide a footer of up to 80 characters")
            page.transfer_rotation_to_content()
            box = page.mediabox
            overlay = BytesIO()
            canvas = Canvas(overlay, pagesize=(float(box.width), float(box.height)))
            canvas.setFont("Helvetica", 10)
            canvas.drawCentredString(float(box.width) / 2, 20, text)
            canvas.save()
            overlay.seek(0)
            page.merge_page(PdfReader(overlay).pages[0])
    if action == "merge":
        second = load_pdf(files.resolve(other))
        for page in second.pages:
            writer.add_page(page)
        count += len(second.pages)
    if action == "extract":
        count = last - first + 1
    if action == "remove":
        count -= last - first + 1
    if not 1 <= count <= 500:
        raise ValueError("The resulting PDF must have 1 to 500 pages")
    buffer = BytesIO()
    writer.write(buffer)
    return _save(buffer, target, count)
