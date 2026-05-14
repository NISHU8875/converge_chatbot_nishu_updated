"""Node: load relevant long-term memory and inject into agent context."""
from __future__ import annotations

import logging
import uuid

from app.agents.state import AgentState
from app.config import settings
from app.db.connection import AsyncSessionLocal
from app.db.repositories.memory_repo import get_personal_facts, recall_facts
from app.retrieval.embedder import embed_one

logger = logging.getLogger(__name__)


async def load_memory_node(state: AgentState) -> dict:
    """Load long-term memory for this user:
    - Always fetch personal_info facts (name, role, etc.) — these are user-level, not query-dependent.
    - Semantically search for other relevant facts based on the current message.
    """
    if not state.get("user_id"):
        return {"long_term_context": "", "tool_trace": state.get("tool_trace", [])}

    uid = uuid.UUID(state["user_id"])

    try:
        async with AsyncSessionLocal() as db:
            # 1. Always load personal facts regardless of query topic
            personal_facts = await get_personal_facts(db, uid)
            logger.info("load_memory: %d personal facts for user %s", len(personal_facts), uid)

            # 2. Semantic search for preferences/interests/patterns based on current message
            user_message = ""
            for msg in reversed(state["messages"]):
                if hasattr(msg, "type") and msg.type == "human":
                    user_message = msg.content
                    break

            semantic_facts: list[dict] = []
            if user_message:
                embedding = embed_one(user_message)
                semantic_facts = await recall_facts(
                    db, uid, embedding, top_k=settings.long_term_top_k
                )
            logger.info("load_memory: %d semantic facts retrieved", len(semantic_facts))
    except Exception as exc:
        logger.error("load_memory: error fetching facts: %s", exc, exc_info=True)
        personal_facts = []
        semantic_facts = []

    # Merge: personal facts first, deduplicate by fact_text
    seen: set[str] = set()
    all_facts: list[dict] = []
    for f in personal_facts + semantic_facts:
        if f["fact_text"] not in seen:
            seen.add(f["fact_text"])
            all_facts.append(f)

    if not all_facts:
        return {"long_term_context": "", "tool_trace": state.get("tool_trace", [])}

    context_lines = [f"- [{f['fact_type']}] {f['fact_text']}" for f in all_facts]
    context = "Relevant context from past conversations:\n" + "\n".join(context_lines)
    return {"long_term_context": context, "tool_trace": state.get("tool_trace", [])}
