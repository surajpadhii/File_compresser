def extract_docx(file_path: str) -> str:
    """
    Extracts plain text from a DOCX file.
    """
    import docx
    doc = docx.Document(file_path)
    return "\n".join([p.text for p in doc.paragraphs])
