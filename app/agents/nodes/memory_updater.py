"""Node: extract saveable facts from every message in the turn and persist to long-term memory."""
from __future__ import annotations

import json
import uuid

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from app.agents.state import AgentState
from app.config import settings
from app.db.connection import AsyncSessionLocal
from app.db.repositories.memory_repo import fact_exists, save_long_term_fact
from app.retrieval.embedder import embed_one

_EXTRACT_PROMPT = """You are a memory manager for a personal AI assistant. \
Analyze ALL messages in this conversation and extract facts worth remembering long-term about the user.

Extract ALL of the following if present:
- Personal info (HIGHEST PRIORITY): name, age, location, occupation, role
  Example: "User's name is Goutham", "User is a data analyst"
- Preferences: "User prefers bar charts over tables"
- Interests: "User is focused on Madhya Pradesh tribal demographics"
- Patterns: "User often asks comparative questions across states"
- Domain facts: specific topics the user is actively researching

RULES:
- If the user mentions their name ANYWHERE you MUST extract it as personal_info.
- Extract up to 5 facts. Skip obvious or trivial statements.
- Write each fact as a self-contained sentence starting with "User".

Reply ONLY as a JSON array with no markdown:
[{{"fact": "...", "type": "personal_info|preference|insight|query_pattern|domain_fact"}}]
Reply with [] if nothing is worth saving.

Conversation:
{conversation}"""


async def memory_updater_node(state: AgentState) -> dict:
    """Scan ALL messages in the turn and persist extractable long-term facts per user."""
    user_id = state.get("user_id")
    if not user_id:
        return {}

    lines: list[str] = []
    for msg in state["messages"]:
        if isinstance(msg, HumanMessage):
            lines.append(f"User: {msg.content}")
        elif isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None):
            lines.append(f"Assistant: {msg.content}")

    conversation = "\n".join(lines).strip()
    if not conversation:
        return {}

    try:
        llm = ChatOpenAI(
            model="gpt-4o-mini",
            temperature=0,
            api_key=settings.openai_api_key,
        )
        result = await llm.ainvoke(
            [
                SystemMessage(
                    content="Extract memorable facts. Reply ONLY with valid JSON — no markdown, no explanation."
                ),
                HumanMessage(
                    content=_EXTRACT_PROMPT.format(conversation=conversation[:3000])
                ),
            ]
        )

        content = result.content.strip()
        # Strip markdown code fences if the model wraps the JSON
        if content.startswith("```"):
            parts = content.split("```")
            content = parts[1].lstrip("json").strip() if len(parts) > 1 else content

        facts = json.loads(content)
        if not isinstance(facts, list):
            return {}

        uid = uuid.UUID(user_id)
        async with AsyncSessionLocal() as db:
            for item in facts[:5]:
                fact_text = item.get("fact", "").strip()
                fact_type = item.get("type", "insight")
                if not fact_text:
                    continue
                emb = embed_one(fact_text)
                # Skip near-duplicates already stored for this user
                if not await fact_exists(db, uid, emb, threshold=0.92):
                    await save_long_term_fact(db, uid, fact_text, fact_type, emb)

    except Exception:
        pass  # Non-critical — never block the main response

    return {}
