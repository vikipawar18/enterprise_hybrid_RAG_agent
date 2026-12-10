from typing import Any
from pydantic import BaseModel, Field

from src.retriever import hybrid_search


class SearchDocumentsInput(BaseModel):
    """Validated input schema for searching the indexed PDF document corpus."""

    query: str = Field(
        ...,
        min_length=2,
        max_length=400,
        description="Focused search query for concepts, facts, definitions, or topics in the indexed PDFs.",
    )
    top_k: int = Field(
        default=4,
        ge=1,
        le=8,
        description="Number of top hybrid-ranked chunks to return (1 to 8).",
    )


def search_documents(query: str, top_k: int = 4) -> dict[str, Any]:
    """Search indexed documents using hybrid semantic + BM25 + RRF retrieval."""
    validated = SearchDocumentsInput(query=query, top_k=top_k)
    hits = hybrid_search(query=validated.query, top_k=validated.top_k)

    formatted_hits: list[dict[str, Any]] = []
    for rank, hit in enumerate(hits, start=1):
        formatted_hits.append(
            {
                "rank": rank,
                "source_file": hit["source_file"],
                "page_number": hit["page_number"],
                "chunk_id": hit["chunk_id"],
                "rrf_score": round(float(hit["rrf_score"]), 4),
                "text": hit["text"].strip(),
            }
        )

    return {
        "query": validated.query,
        "result_count": len(formatted_hits),
        "results": formatted_hits,
    }


TOOLS_REGISTRY: dict[str, Any] = {
    "search_documents": search_documents,
}

OLLAMA_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": (
                "Search the indexed PDF documents using hybrid vector + BM25 + RRF "
                "retrieval. Call this whenever you need factual passages or page citations "
                "from the local document store."
            ),
            "parameters": SearchDocumentsInput.model_json_schema(),
        },
    }
]


if __name__ == "__main__":
    sample = search_documents("Arabian Sea monsoon branch Western Ghats", top_k=3)
    print(f"Query: {sample['query']} | Results: {sample['result_count']}")
    for r in sample["results"]:
        preview = r["text"][:140].replace("\n", " ")
        print(
            f"  #{r['rank']} [rrf={r['rrf_score']} | p.{r['page_number']} | {r['chunk_id']}] {preview}"
        )