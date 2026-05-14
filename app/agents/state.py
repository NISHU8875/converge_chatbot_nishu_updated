"""LangGraph state schema for the census Q&A agent."""
from __future__ import annotations

from typing import Annotated

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


class AgentState(TypedDict):
    session_id: str
    user_id: str
    messages: Annotated[list[BaseMessage], add_messages]
    long_term_context: str          # injected from semantic memory recall
    citations: list[dict]           # accumulated Citation dicts
    artifact_files: list[str]       # artifact filenames produced this turn
    query_type: str                 # lookup | summary | artifact | unknown
    tool_trace: list[dict]          # tool call log for this turn
    error_count: int                # code execution retry counter
