from src.parser import parse_pdf_folder


def _split_large_unit(unit: str, chunk_size: int) -> list[str]:
    """Fallback splitter when a single paragraph/line exceeds chunk_size.
       If one single line or sentence is already longer than chunk_size (say 800 characters), 
       it splits along word boundaries (" ") rather than cutting words mid-spelling."""
    if len(unit) <= chunk_size:
        return [unit]

    words = unit.split(" ")
    parts: list[str] = []
    current: list[str] = []
    current_len = 0

    for word in words:
        if len(word) > chunk_size:
            if current:
                parts.append(" ".join(current))
                current = []
                current_len = 0
            for start in range(0, len(word), chunk_size):
                parts.append(word[start : start + chunk_size])
            continue

        sep_len = 1 if current else 0
        if current_len + sep_len + len(word) <= chunk_size:
            current.append(word)
            current_len += sep_len + len(word)
        else:
            if current:
                parts.append(" ".join(current))
            current = [word]
            current_len = len(word)

    if current:
        parts.append(" ".join(current))

    return parts


def chunk_text( # handle the 0verlapping text chunking, ensuring that chunks  carries  c0ntext acr0ss the split.
                # this will get s0me w0rds fr0m the end 0f the previ0us chunks t0 maintain the c0ntext 
    text: str,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[str]:
    """Split text into overlapping chunks while respecting line/word boundaries."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than 0")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be greater than or equal to 0 and less than chunk_size")

    cleaned = text.strip()
    if not cleaned:
        return []

    raw_units = [line.strip() for line in cleaned.splitlines() if line.strip()]
    units: list[str] = []
    for raw_unit in raw_units:
        units.extend(_split_large_unit(raw_unit, chunk_size))

    chunks: list[str] = []
    current_parts: list[str] = []
    current_len = 0

    for unit in units:
        sep_len = 1 if current_parts else 0
        if current_len + sep_len + len(unit) <= chunk_size:
            current_parts.append(unit)
            current_len += sep_len + len(unit)
        else:
            if current_parts:
                chunks.append("\n".join(current_parts))

            overlap_tail = chunks[-1][-chunk_overlap:].strip() if (chunks and chunk_overlap > 0) else ""
            if overlap_tail and len(overlap_tail) + 1 + len(unit) <= chunk_size:
                current_parts = [overlap_tail, unit]
                current_len = len(overlap_tail) + 1 + len(unit)
            else:
                current_parts = [unit]
                current_len = len(unit)

    if current_parts:
        chunks.append("\n".join(current_parts))

    return chunks


def build_chunks_from_pages( # l00ps thr0ugh the pages whih is extracted fr0m the pdf 
    pages: list[dict],       # skips the blank pages  addn attaches  chunk_id , s0urce file , page number , index 
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[dict]:
    """Convert page records from parser.py into chunk records with metadata."""
    all_chunks: list[dict] = []

    for page in pages:
        page_text = page.get("text", "")
        if not page_text.strip():
            continue

        page_chunks = chunk_text(
            page_text,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        for idx, piece in enumerate(page_chunks):
            chunk_id = f"{page['source_file']}_p{page['page_number']}_c{idx}"
            all_chunks.append(
                {
                    "chunk_id": chunk_id,
                    "source_file": page["source_file"],
                    "page_number": page["page_number"],
                    "chunk_index": idx,
                    "char_count": len(piece),
                    "text": piece,
                }
            )

    return all_chunks


if __name__ == "__main__":
    pages = parse_pdf_folder()
    chunks = build_chunks_from_pages(pages, chunk_size=800, chunk_overlap=120)
    print(f"Total chunks created: {len(chunks)}")
    for ch in chunks[:3]:
        preview = ch["text"][:140].replace("\n", " ")
        print(f"[{ch['chunk_id']} | {ch['char_count']} chars] {preview}")