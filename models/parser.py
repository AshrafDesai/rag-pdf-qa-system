"""
Document parsing: PDF and Excel files.
"""
import os
import fitz  # PyMuPDF
import openpyxl
import xlrd
from PIL import Image
import pytesseract
import io


def parse_pdf(filepath):
    """
    Extract text from PDF pages. Falls back to OCR if a page has no selectable text.
    Returns: list of dicts {page_num, text}
    """
    pages = []
    doc = fitz.open(filepath)

    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text("text").strip()

        if not text:
            # OCR fallback
            pix = page.get_pixmap(dpi=200)
            img_data = pix.tobytes("png")
            img = Image.open(io.BytesIO(img_data))
            try:
                text = pytesseract.image_to_string(img).strip()
            except Exception:
                text = ""

        pages.append({
            "page_num": page_num + 1,
            "text": text
        })

    doc.close()
    return pages


def parse_excel_for_questions(filepath):
    """
    Extract questions from Excel. Looks for a column named 'question' (case-insensitive).
    Returns: list of question strings
    """
    ext = os.path.splitext(filepath)[1].lower()
    questions = []

    if ext == '.xlsx':
        wb = openpyxl.load_workbook(filepath)
        ws = wb.active
        headers = [str(cell.value).strip().lower() if cell.value else '' for cell in ws[1]]

        q_col = None
        for i, h in enumerate(headers):
            if 'question' in h:
                q_col = i
                break

        if q_col is None:
            # No header found — treat first column as questions
            q_col = 0

        for row in ws.iter_rows(min_row=2, values_only=True):
            if row[q_col]:
                questions.append(str(row[q_col]).strip())

    elif ext in ['.xls']:
        wb = xlrd.open_workbook(filepath)
        ws = wb.sheet_by_index(0)
        headers = [str(ws.cell_value(0, c)).strip().lower() for c in range(ws.ncols)]

        q_col = 0
        for i, h in enumerate(headers):
            if 'question' in h:
                q_col = i
                break

        for row_idx in range(1, ws.nrows):
            val = ws.cell_value(row_idx, q_col)
            if val:
                questions.append(str(val).strip())

    return questions


def chunk_text(pages, chunk_size=500, overlap=50):
    """
    Split page texts into overlapping chunks for embedding.
    Returns: list of dicts {chunk_id, text, page_num}
    """
    chunks = []
    chunk_id = 0

    for page in pages:
        text = page["text"]
        page_num = page["page_num"]
        words = text.split()

        start = 0
        while start < len(words):
            end = start + chunk_size
            chunk_words = words[start:end]
            chunk_text = " ".join(chunk_words).strip()
            if chunk_text:
                chunks.append({
                    "chunk_id": chunk_id,
                    "text": chunk_text,
                    "page_num": page_num
                })
                chunk_id += 1
            start += chunk_size - overlap

    return chunks
