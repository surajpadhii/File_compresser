import fitz  # PyMuPDF

def extract_pdf(file_path):
    """
    Extracts text from a PDF file page-by-page using PyMuPDF (fitz).
    """
    doc = fitz.open(file_path)
    text = ""

    for page in doc:
        text += page.get_text("text") + "\n"

    return text
