def to_markdown(text: str):
    """
    Formats raw text into Markdown based on line uppercase state, length, and trailing colons.
    """
    lines = text.split("\n")
    md = []

    for line in lines:
        line = line.strip()

        if not line:
            continue

        # Simple formatting heuristics
        if len(line) < 60 and line.isupper():
            md.append(f"# {line}")
        elif line.endswith(":"):
            md.append(f"## {line}")
        else:
            md.append(f"- {line}")

    return "\n".join(md)
