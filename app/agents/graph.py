"""LangGraph graph definition for the census Q&A agent."""
from __future__ import annotations

from langchain_core.messages import BaseMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from app.agents.nodes.agent import TOOLS, agent_node
from app.agents.nodes.citation_builder import citation_builder_node
from app.agents.nodes.classify_query import classify_query_node
from app.agents.nodes.load_memory import load_memory_node
from app.agents.nodes.memory_updater import memory_updater_node
from app.agents.nodes.response_formatter import response_formatter_node
from app.agents.state import AgentState
from app.config import settings


def _should_continue(state: AgentState) -> str:
    """After agent node: continue to tools or proceed to citation/memory."""
    # Bail out if code execution has hit max retries
    if state.get("error_count", 0) >= settings.max_code_retries:
        return "citation_builder"

    last_message = state["messages"][-1]
    if getattr(last_message, "tool_calls", None):
        return "tools"
    return "citation_builder"


def _update_trace_with_outputs(state: AgentState) -> dict:
    """After ToolNode: patch tool_trace entries with actual tool outputs."""
    trace = list(state.get("tool_trace", []))
    tool_msgs = [m for m in state["messages"] if isinstance(m, ToolMessage)]

    pending = [i for i, t in enumerate(trace) if not t.get("output")]
    for msg, idx in zip(tool_msgs[-len(pending):], pending):
        trace[idx] = {**trace[idx], "output": str(msg.content)[:1000]}

    return {"tool_trace": trace}


def build_graph() -> StateGraph:
    graph = StateGraph(AgentState)

    graph.add_node("load_memory", load_memory_node)
    graph.add_node("classify_query", classify_query_node)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", ToolNode(TOOLS))
    graph.add_node("update_trace", _update_trace_with_outputs)
    graph.add_node("citation_builder", citation_builder_node)
    graph.add_node("memory_updater", memory_updater_node)
    graph.add_node("response_formatter", response_formatter_node)

    graph.add_edge(START, "load_memory")
    graph.add_edge("load_memory", "classify_query")
    graph.add_edge("classify_query", "agent")
    graph.add_conditional_edges(
        "agent", _should_continue,
        {"tools": "tools", "citation_builder": "citation_builder"}
    )
    graph.add_edge("tools", "update_trace")
    graph.add_edge("update_trace", "agent")
    graph.add_edge("citation_builder", "memory_updater")
    graph.add_edge("memory_updater", "response_formatter")
    graph.add_edge("response_formatter", END)

    return graph.compile()


# Module-level compiled graph (singleton)
census_agent = build_graph()


async def run_agent(
    session_id: str,
    user_id: str,
    messages: list[BaseMessage],
    long_term_context: str = "",
) -> AgentState:
    """Run one turn of the agent and return the final state."""
    initial_state: AgentState = {
        "session_id": session_id,
        "user_id": user_id,
        "messages": messages,
        "long_term_context": long_term_context,
        "citations": [],
        "artifact_files": [],
        "query_type": "lookup",
        "tool_trace": [],
        "error_count": 0,
    }
    result = await census_agent.ainvoke(
        initial_state,
        config={"recursion_limit": 50},
    )
    return result
