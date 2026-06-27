import os
from .pdf import extract_pdf
from .docx import extract_docx
from .image import extract_image

def route_file(file_path: str) -> str:
    """
    Routes file paths to the appropriate extraction engine.
    """
    _, ext = os.path.splitext(file_path.lower())
    if ext == ".pdf":
        return extract_pdf(file_path)
    elif ext == ".docx":
        return extract_docx(file_path)
    elif ext in [".png", ".jpg", ".jpeg"]:
        return extract_image(file_path)
    else:
        raise ValueError(f"Unsupported extension: {ext}")
