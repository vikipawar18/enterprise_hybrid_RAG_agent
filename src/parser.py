from pathlib import Path
import re
import pymupdf


BOILERPLATE_LINE_RE = re.compile(
    r"^\s*telegram\s*:.*website\s*:.*contact\s*:.*$",
    re.IGNORECASE,
)


def strip_boilerplate_lines(text: str) -> str:
    """Remove known repeated header/footer contact lines while keeping body text."""
    cleaned_lines: list[str] = []
    for line in text.splitlines():
        normalized = " ".join(line.split())
        if not normalized:
            continue
        if BOILERPLATE_LINE_RE.match(normalized):
            continue
        cleaned_lines.append(line.strip())
    return "\n".join(cleaned_lines)


def parse_pdf_folder(pdf_dir: str = "data/pdfs") -> list[dict]:
    """Extract page-level text and metadata from all PDFs in pdf_dir."""
    folder = Path(pdf_dir)
    if not folder.exists():
        raise FileNotFoundError(f"PDF directory not found: {folder.resolve()}")

    pdf_files = sorted(folder.glob("*.pdf"))
    if not pdf_files:
        raise FileNotFoundError(f"No .pdf files found in: {folder.resolve()}")

    pages: list[dict] = []
    for pdf_path in pdf_files:
        doc = pymupdf.open(pdf_path)
        try:
            for page_idx, page in enumerate(doc):
                raw_text = page.get_text("text")
                stripped_text = strip_boilerplate_lines(raw_text)
                clean_text = "\n".join(
                    line.strip() for line in stripped_text.splitlines() if line.strip()
                )
                pages.append(
                    {
                        "source_file": pdf_path.name,
                        "page_number": page_idx + 1,
                        "text": clean_text,
                        "char_count": len(clean_text),
                    }
                )
        finally:
            doc.close()

    return pages


if __name__ == "__main__":
    extracted = parse_pdf_folder()
    print(f"Total pages extracted: {len(extracted)}")
    for item in extracted[:3]:
        preview = item["text"][:160].replace("\n", " ")
        print(
            f"[{item['source_file']} | p.{item['page_number']} | {item['char_count']} chars] "
            f"{preview}"
        )