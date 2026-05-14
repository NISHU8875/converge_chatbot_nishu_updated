"""OpenAI text-embedding-3-small wrapper — drop-in replacement for sentence-transformers."""
from __future__ import annotations

import logging

from openai import OpenAI

from app.config import settings

logger = logging.getLogger(__name__)

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=settings.openai_api_key)
    return _client


def embed(texts: list[str]) -> list[list[float]]:
    """Embed a list of texts using OpenAI text-embedding-3-small (1536-dim)."""
    if not texts:
        return []
    client = _get_client()
    # OpenAI API accepts up to 2048 inputs per call; batch if needed
    all_embeddings: list[list[float]] = []
    batch_size = 100
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        resp = client.embeddings.create(
            model=settings.embedding_model,
            input=batch,
        )
        all_embeddings.extend([item.embedding for item in resp.data])
    return all_embeddings


def embed_one(text: str) -> list[float]:
    """Embed a single text string."""
    return embed([text])[0]
