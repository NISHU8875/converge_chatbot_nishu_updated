"""Tools: read/write long-term memory, working memory files, and notes."""
from __future__ import annotations

import logging
import uuid

import aiofiles
from langchain_core.tools import tool

from app.config import settings
from app.db.connection import AsyncSessionLocal
from app.db.repositories.memory_repo import recall_facts, save_long_term_fact
from app.retrieval.embedder import embed_one

logger = logging.getLogger(__name__)


@tool
async def recall_memory(query: str, user_id: str, top_k: int = 3) -> str:
    """Search long-term memory for facts relevant to the current query.
    Use this at the start of a turn to retrieve past context about this user.

    Args:
        query: What to search for in memory.
        user_id: The user's UUID string.
        top_k: Number of facts to return (default 3).
    """
    try:
        embedding = embed_one(query)
        uid = uuid.UUID(user_id)
        async with AsyncSessionLocal() as db:
            facts = await recall_facts(db, uid, embedding, top_k=top_k)

        if not facts:
            return "No relevant long-term memory found."

        lines = [
            f"[{f['fact_type']} | score={f['score']:.2f}] {f['fact_text']}"
            for f in facts
        ]
        return "Long-term memory:\n" + "\n".join(lines)

    except Exception as e:
        logger.error("recall_memory error: %s", e)
        return f"Memory recall error: {e}"


@tool
async def save_memory(fact_text: str, fact_type: str, user_id: str) -> str:
    """Save an important fact to long-term memory for this user.
    Use this to remember user preferences, key insights, or notable query patterns.

    fact_type options: personal_info, preference, insight, query_pattern, domain_fact

    Args:
        fact_text: The fact to remember.
        fact_type: Category of fact.
        user_id: The user's UUID string.
    """
    try:
        embedding = embed_one(fact_text)
        uid = uuid.UUID(user_id)
        async with AsyncSessionLocal() as db:
            await save_long_term_fact(db, uid, fact_text, fact_type, embedding)
        return f"Saved to memory: {fact_text}"
    except Exception as e:
        logger.error("save_memory error: %s", e)
        return f"Memory save error: {e}"


@tool
async def write_data_file(data: str, filename: str, session_id: str) -> str:
    """Write text data (CSV or JSON) to working_memory/{session_id}/{filename}.

    Returns the absolute file path. Call this BEFORE execute_python so that
    generated code can read the data with pd.read_csv() or json.load() instead
    of hard-coding numbers retrieved from census_search.

    Args:
        data: CSV or JSON string of census data to persist.
        filename: File name, e.g. 'population.csv' or 'literacy.json'.
        session_id: Current session ID (provided in the system prompt).
    """
    try:
        dir_path = settings.working_memory_dir / session_id
        dir_path.mkdir(parents=True, exist_ok=True)
        file_path = dir_path / filename
        async with aiofiles.open(file_path, "w", encoding="utf-8") as f:
            await f.write(data)
        logger.info("write_data_file: saved %s (%d bytes)", file_path, len(data))
        return str(file_path)
    except Exception as e:
        logger.error("write_data_file error: %s", e)
        return f"write_data_file error: {e}"


@tool
async def write_note(note: str, session_id: str) -> str:
    """Append a free-form reasoning note to working_memory/{session_id}/notes.md.

    Use this to record intermediate findings, your plan, or data observations
    before writing code. Keeps the agent's reasoning auditable on disk.

    Args:
        note: Free-form text to append to the notes file.
        session_id: Current session ID (provided in the system prompt).
    """
    try:
        notes_file = settings.working_memory_dir / session_id / "notes.md"
        notes_file.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(notes_file, "a", encoding="utf-8") as f:
            await f.write(f"\n---\n{note}\n")
        return str(notes_file)
    except Exception as e:
        logger.error("write_note error: %s", e)
        return f"write_note error: {e}"
