"""FastAPI application entry point with lifespan (DB init + indexing)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sqlalchemy import text

from app.api import artifacts, chat, health, sessions, users
from app.config import settings
from app.db.connection import AsyncSessionLocal, Base, engine
from app.retrieval.indexer import ensure_indexed

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(name)s  %(message)s")
logger = logging.getLogger(__name__)


async def _init_db() -> None:
    """Create pgvector extension and all tables. Auto-migrate if embedding dims changed."""
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(text('CREATE EXTENSION IF NOT EXISTS "pgcrypto"'))
        await conn.run_sync(Base.metadata.create_all)

        # Check if document_chunks embedding dimension matches current config (1536).
        # pgvector stores dims in pg_attribute.atttypmod; value = dims + 4.
        # Force re-index if explicitly requested (e.g. after chunker changes)
        if settings.force_reindex:
            logger.warning("FORCE_REINDEX=true — truncating document_chunks for full re-index.")
            await conn.execute(text("TRUNCATE TABLE document_chunks"))
        else:
            # Auto-migrate if embedding dimensions changed
            result = await conn.execute(text(
                """
                SELECT a.atttypmod
                FROM pg_attribute a
                JOIN pg_class c ON c.oid = a.attrelid
                WHERE c.relname = 'document_chunks'
                  AND a.attname = 'embedding'
                  AND a.atttypmod > 0
                """
            ))
            row = result.fetchone()
            stored_dims = (row[0] - 4) if row else None
            if stored_dims is not None and stored_dims != settings.embedding_dims:
                logger.warning(
                    "Embedding dimension mismatch (stored=%d, config=%d). "
                    "Truncating document_chunks for re-index.",
                    stored_dims, settings.embedding_dims,
                )
                await conn.execute(text("TRUNCATE TABLE document_chunks"))

    logger.info("Database schema initialised (embedding_dims=%d).", settings.embedding_dims)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    logger.info("Starting Census Q&A API …")

    await _init_db()

    # Build vector index from census documents (skipped if already populated)
    async with AsyncSessionLocal() as db:
        await ensure_indexed(db)

    logger.info("Ready.")
    yield
    await engine.dispose()


app = FastAPI(title="Census Q&A API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(users.router)
app.include_router(chat.router)
app.include_router(sessions.router)
# Artifacts are served from the DB — no StaticFiles mount needed
app.include_router(artifacts.router)
