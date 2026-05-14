"""Node: extract citations from tool messages."""
from __future__ import annotations

import re

from langchain_core.messages import ToolMessage

from app.agents.state import AgentState

# Matches the marker injected by census_search
_SOURCE_RE = re.compile(
    r"\[SOURCE:\s*(?P<source>[^\|]+)\s*\|\s*SECTION:\s*(?P<section>[^\|]+)\s*\|\s*"
    r"CHUNK_ID:\s*(?P<chunk_id>[^\|]+)\s*\|\s*SCORE:\s*(?P<score>[\d.]+)\]"
)


def _extract_citations(text: str) -> list[dict]:
    citations = []
    for m in _SOURCE_RE.finditer(text):
        # Grab snippet: text between this match and the next "---" or end
        snippet_start = m.end()
        snippet_end = text.find("---", snippet_start)
        snippet = text[snippet_start:snippet_end].strip() if snippet_end != -1 else text[snippet_start:].strip()
        citations.append(
            {
                "chunk_id": m.group("chunk_id").strip(),
                "source_file": m.group("source").strip(),
                "section": m.group("section").strip(),
                "snippet": snippet[:300],
                "relevance_score": float(m.group("score")),
            }
        )
    return citations


def citation_builder_node(state: AgentState) -> dict:
    """Scan tool messages for [SOURCE:...] markers and accumulate citations."""
    existing = {c["chunk_id"]: c for c in state.get("citations", [])}

    for msg in state["messages"]:
        if isinstance(msg, ToolMessage) and msg.content:
            for cit in _extract_citations(msg.content):
                existing[cit["chunk_id"]] = cit

    return {"citations": list(existing.values())}
