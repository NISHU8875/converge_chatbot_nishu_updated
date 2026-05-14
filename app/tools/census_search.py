"""Tool: hybrid semantic + BM25 search over indexed census documents."""
from __future__ import annotations

import logging

from langchain_core.tools import tool

from app.db.connection import AsyncSessionLocal
from app.db.repositories.memory_repo import hybrid_search_chunks
from app.retrieval.embedder import embed_one
from app.schemas.tool_results import ChunkResult

logger = logging.getLogger(__name__)


@tool
async def census_search(query: str, top_k: int = 10) -> str:
    """Search the census documents for information relevant to the query.

    Uses hybrid retrieval: semantic (pgvector cosine) + keyword (BM25 full-text),
    fused via Reciprocal Rank Fusion. This catches both semantic matches and exact
    proper-noun / district-name lookups.

    Returns relevant text passages with source, section, and relevance score.
    Use this for ANY factual question about census data.

    Args:
        query: Natural language question or search phrase.
        top_k: Number of results to return (default 10).
    """
    try:
        embedding = embed_one(query)
        async with AsyncSessionLocal() as db:
            rows = await hybrid_search_chunks(db, embedding, query, top_k=top_k)

        if not rows:
            return "No relevant census data found for this query."

        results = []
        for r in rows:
            chunk = ChunkResult(
                chunk_id=r["id"],
                source_file=r["source_file"],
                section=r["section"],
                chunk_text=r["chunk_text"],
                score=r["score"],
            )
            results.append(
                f"[SOURCE: {chunk.source_file} | SECTION: {chunk.section} | "
                f"CHUNK_ID: {chunk.chunk_id} | SCORE: {chunk.score:.4f}]\n"
                f"{chunk.chunk_text}\n"
            )

        return "\n---\n".join(results)

    except Exception as e:
        logger.error("census_search error: %s", e)
        return f"Search error: {e}"
