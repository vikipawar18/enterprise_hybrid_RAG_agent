import json
from pathlib import Path
import re
import numpy as np
import ollama
from rank_bm25 import BM25Okapi

from src.chunker import build_chunks_from_pages
from src.parser import parse_pdf_folder

EMBED_MODEL = "nomic-embed-text"
INDEX_DIR = Path("data/index")
EMBEDDINGS_FILE = INDEX_DIR / "chunk_embeddings.npz"
CHUNKS_FILE = INDEX_DIR / "chunks.json"
TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    """Lowercase text and extract alphanumeric tokens for BM25."""
    return TOKEN_RE.findall(text.lower())


def _embed_texts(texts: list[str], batch_size: int = 32) -> np.ndarray:
    """Embed texts via Ollama and L2-normalize rows for cosine similarity."""
    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        response = ollama.embed(model=EMBED_MODEL, input=batch)
        vectors.extend(response["embeddings"])

    matrix = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.maximum(norms, 1e-12)


def build_index(pdf_dir: str = "data/pdfs", batch_size: int = 32) -> tuple[np.ndarray, list[dict]]:
    """Parse PDFs, build chunks, compute embeddings, and save index to disk."""
    pages = parse_pdf_folder(pdf_dir=pdf_dir)
    chunks = build_chunks_from_pages(pages)
    if not chunks:
        raise ValueError("No chunks generated from parsed PDFs.")

    doc_inputs = [f"search_document: {chunk['text']}" for chunk in chunks]
    print(f"Building index for {len(chunks)} chunks using {EMBED_MODEL}...")
    embeddings = _embed_texts(doc_inputs, batch_size=batch_size)

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(EMBEDDINGS_FILE, embeddings=embeddings)
    CHUNKS_FILE.write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")

    return embeddings, chunks


def load_index() -> tuple[np.ndarray, list[dict]]:
    """Load cached embeddings and chunk metadata from disk."""
    if not EMBEDDINGS_FILE.exists() or not CHUNKS_FILE.exists():
        raise FileNotFoundError(
            f"Index files not found in '{INDEX_DIR}'. Run build_index() first."
        )

    data = np.load(EMBEDDINGS_FILE)
    embeddings = data["embeddings"].astype(np.float32)
    chunks = json.loads(CHUNKS_FILE.read_text(encoding="utf-8"))
    return embeddings, chunks


def semantic_search(
    query: str,
    top_k: int = 5,
    auto_build: bool = True,
) -> list[dict]:
    """Search chunks by semantic cosine similarity."""
    try:
        embeddings, chunks = load_index()
    except FileNotFoundError:
        if not auto_build:
            raise
        embeddings, chunks = build_index()

    query_vec = _embed_texts([f"search_query: {query}"])[0]
    scores = embeddings @ query_vec
    top_indices = np.argsort(scores)[::-1][:top_k]

    results: list[dict] = []
    for idx in top_indices:
        item = dict(chunks[int(idx)])
        item["score"] = float(scores[int(idx)])
        results.append(item)
    return results


def bm25_search(
    query: str,
    top_k: int = 5,
    auto_build: bool = True,
) -> list[dict]:
    """Search chunks by exact/lexical keyword matching using BM25Okapi."""
    try:
        _, chunks = load_index()
    except FileNotFoundError:
        if not auto_build:
            raise
        _, chunks = build_index()

    tokenized_corpus = [_tokenize(chunk["text"]) for chunk in chunks]
    bm25 = BM25Okapi(tokenized_corpus)
    scores = bm25.get_scores(_tokenize(query))
    top_indices = np.argsort(scores)[::-1][:top_k]

    results: list[dict] = []
    for idx in top_indices:
        item = dict(chunks[int(idx)])
        item["bm25_score"] = float(scores[int(idx)])
        results.append(item)
    return results


def reciprocal_rank_fusion(
    ranked_lists: list[list[dict]],
    k: int = 60,
    top_k: int = 5,
) -> list[dict]:
    """Merge multiple ranked chunk lists using Reciprocal Rank Fusion."""
    fused_scores: dict[str, float] = {}
    chunk_map: dict[str, dict] = {}

    for ranked_list in ranked_lists:
        for rank_idx, chunk in enumerate(ranked_list, start=1):
            chunk_id = chunk["chunk_id"]
            if chunk_id not in chunk_map:
                chunk_map[chunk_id] = {
                    key: val
                    for key, val in chunk.items()
                    if key not in {"score", "bm25_score", "rrf_score"}
                }
            fused_scores[chunk_id] = fused_scores.get(chunk_id, 0.0) + (1.0 / (k + rank_idx))

    sorted_ids = sorted(fused_scores.keys(), key=lambda cid: fused_scores[cid], reverse=True)[:top_k]

    fused_results: list[dict] = []
    for cid in sorted_ids:
        entry = dict(chunk_map[cid])
        entry["rrf_score"] = float(fused_scores[cid])
        fused_results.append(entry)
    return fused_results


def hybrid_search(
    query: str,
    top_k: int = 5,
    candidate_k: int = 20,
    rrf_k: int = 60,
    auto_build: bool = True,
) -> list[dict]:
    """Combine semantic vector search and BM25 keyword search via RRF."""
    semantic_hits = semantic_search(query=query, top_k=candidate_k, auto_build=auto_build)
    lexical_hits = bm25_search(query=query, top_k=candidate_k, auto_build=auto_build)
    return reciprocal_rank_fusion(
        ranked_lists=[semantic_hits, lexical_hits],
        k=rrf_k,
        top_k=top_k,
    )


if __name__ == "__main__":
    sample_query = "Indian monsoon winds and physiography"
    print(f"\nTop hybrid matches for: '{sample_query}'")
    hits = hybrid_search(sample_query, top_k=3)
    for rank, hit in enumerate(hits, start=1):
        snippet = hit["text"][:150].replace("\n", " ")
        print(
            f"{rank}. [rrf={hit['rrf_score']:.4f} | {hit['source_file']} "
            f"p.{hit['page_number']} | {hit['chunk_id']}] {snippet}"
        )