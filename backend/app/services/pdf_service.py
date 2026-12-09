import pymupdf


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract and validate text from a text-based PDF using PyMuPDF."""
    if not pdf_bytes:
        raise ValueError("Uploaded PDF file is empty.")

    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"Unable to open PDF file: {exc}") from exc

    try:
        if doc.page_count == 0:
            raise ValueError("PDF file contains no pages.")

        pages_text: list[str] = []
        for page in doc:
            page_text = page.get_text("text").strip()
            if page_text:
                pages_text.append(page_text)

        full_text = "\n\n".join(pages_text).strip()
        if not full_text:
            raise ValueError(
                "No extractable text found in PDF. Scanned image PDFs are not supported."
            )

        return full_text
    finally:
        doc.close()
