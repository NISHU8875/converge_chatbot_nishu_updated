"""Node: assemble final structured response."""
from __future__ import annotations

import re

from langchain_core.messages import AIMessage

from app.agents.state import AgentState

_QUERY_TYPE_HINTS = {
    "artifact": ["chart", "graph", "table", "plot", "visuali", "compare", "show me"],
    "summary": ["summarize", "summary", "overview", "key findings", "highlights"],
    "lookup": ["what", "which", "how many", "literacy", "population", "ratio", "rate"],
}


def _infer_query_type(text: str) -> str:
    lower = text.lower()
    for qtype, hints in _QUERY_TYPE_HINTS.items():
        if any(h in lower for h in hints):
            return qtype
    return "lookup"


def response_formatter_node(state: AgentState) -> dict:
    """Extract the final AI message and annotate artifacts."""
    final_response = ""
    for msg in reversed(state["messages"]):
        if isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None):
            final_response = msg.content
            break

    # Infer query type from first human message
    query_type = state.get("query_type", "lookup")
    if query_type == "lookup":
        for msg in state["messages"]:
            if hasattr(msg, "type") and msg.type == "human":
                query_type = _infer_query_type(msg.content)
                break

    # Collect artifact files from tool outputs
    artifact_files = state.get("artifact_files", [])
    for msg in state["messages"]:
        if hasattr(msg, "content") and isinstance(msg.content, str):
            for match in re.finditer(r"ARTIFACTS_SAVED:\s*(.+)", msg.content):
                names = [n.strip() for n in match.group(1).split(",")]
                artifact_files.extend(names)

    artifact_files = list(dict.fromkeys(artifact_files))  # deduplicate preserving order

    return {
        "query_type": query_type,
        "artifact_files": artifact_files,
    }
