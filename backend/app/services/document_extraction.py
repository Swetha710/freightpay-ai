import base64
import pymupdf as fitz
from ..config import settings


def inspect_pdf(content: bytes):
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise ValueError(f"PDF exceeds {settings.max_upload_mb} MB limit")
    if not content.startswith(b"%PDF-"):
        raise ValueError("The uploaded file is not a PDF")
    try:
        with fitz.open(stream=content, filetype="pdf") as doc:
            if doc.is_encrypted:
                raise ValueError("Password-protected PDFs are unsupported")
            if not 1 <= len(doc) <= settings.max_pages:
                raise ValueError(f"PDF must contain 1 to {settings.max_pages} pages")
            return len(doc)
    except (fitz.FileDataError, RuntimeError) as error:
        raise ValueError("The PDF could not be opened") from error


def read_document(path):
    pages, images, methods = [], [], []
    with fitz.open(path) as doc:
        for index, page in enumerate(doc):
            text = page.get_text().strip()
            # Image-bearing pages also go through vision to avoid ignoring embedded totals.
            vision = len("".join(c for c in text if c.isalnum())) < 60 or bool(
                page.get_images()
            )
            pages.append(f"PAGE {index + 1}:\n{text}")
            methods.append("vision" if vision else "text")
            if vision:
                scale = min(1.5, 1800 / max(page.rect.width, page.rect.height))
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale))
                images.append(
                    (index + 1, base64.b64encode(pix.tobytes("png")).decode())
                )
    return "\n\n".join(pages), images, "mixed" if len(set(methods)) > 1 else methods[0]
