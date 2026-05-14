"""Build / refresh the pgvector index from census markdown files."""
from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import DocumentChunk
from app.retrieval.chunker import chunk_markdown
from app.retrieval.embedder import embed

logger = logging.getLogger(__name__)

BATCH_SIZE = 64


async def index_needs_rebuild(db: AsyncSession) -> bool:
    result = await db.execute(select(func.count()).select_from(DocumentChunk))
    count = result.scalar_one()
    return count == 0


async def build_index(db: AsyncSession) -> int:
    """Index all census markdown files. Returns total chunks inserted."""
    data_dir = settings.census_data_dir
    total = 0

    for md_file in sorted(data_dir.glob("*.md")):
        source_name = md_file.stem
        logger.info("Indexing %s …", source_name)
        content = md_file.read_text(encoding="utf-8")
        chunks = chunk_markdown(source_name, content)

        # Batch embed
        for i in range(0, len(chunks), BATCH_SIZE):
            batch = chunks[i : i + BATCH_SIZE]
            texts = [c.chunk_text for c in batch]
            embeddings = embed(texts)

            for chunk, emb in zip(batch, embeddings):
                db.add(
                    DocumentChunk(
                        source_file=chunk.source_file,
                        section=chunk.section,
                        chunk_text=chunk.chunk_text,
                        chunk_index=chunk.chunk_index,
                        embedding=emb,
                        metadata_=chunk.metadata,
                    )
                )

            await db.commit()
            total += len(batch)
            logger.debug("  %d / %d chunks committed", total, len(chunks))

        logger.info("  Indexed %d chunks from %s", len(chunks), source_name)

    return total


async def ensure_indexed(db: AsyncSession) -> None:
    """Index on first run; skip if already populated."""
    if await index_needs_rebuild(db):
        logger.info("Building vector index from census documents …")
        n = await build_index(db)
        logger.info("Index built: %d total chunks", n)
    else:
        logger.info("Vector index already populated, skipping rebuild.")
