"""Node: main ReAct LLM node with tool calling."""
from __future__ import annotations

from langchain_core.messages import SystemMessage
from langchain_experimental.tools import PythonREPLTool
from langchain_openai import ChatOpenAI

from app.agents.state import AgentState
from app.config import settings
from app.tools.census_search import census_search
from app.tools.code_runner import execute_python
from app.tools.memory_tools import recall_memory, save_memory, write_data_file, write_note
from app.tools.template_reader import list_templates, read_template

_python_repl = PythonREPLTool()

TOOLS = [
    census_search,
    execute_python,
    _python_repl,
    list_templates,
    read_template,
    write_data_file,
    write_note,
    recall_memory,
    save_memory,
]

SYSTEM_PROMPT = """You are a knowledgeable assistant for Indian Census 2011 data.
You have access to data from three states: Karnataka, Odisha, and Madhya Pradesh (MP).

=== LONG-TERM MEMORY (what you know about this user) ===
{long_term_context}
=== END LONG-TERM MEMORY ===

=== QUERY CLASSIFICATION ===
This query has been classified as: {query_type}

{query_strategy}
=== END QUERY CLASSIFICATION ===

Your tools:
- census_search      : semantic + keyword search over census documents (always cite sources)
- python_repl        : run quick Python calculations IN-PROCESS (no files, no charts)
- execute_python     : run Python code in a subprocess to generate charts / tables saved to disk
- list_templates     : list all available artifact templates with descriptions
- read_template      : read a specific artifact template before generating code
- write_data_file    : save retrieved data (CSV/JSON) to disk so execute_python can read it
- write_note         : append intermediate reasoning / plan to notes.md on disk
- recall_memory      : search long-term memory for additional user context
- save_memory        : persist an important fact about this user to long-term memory

Rules:
1. ALWAYS call census_search before answering any factual question about census data.
2. For charts or tables:
   a. Call list_templates to discover available patterns.
   b. Call read_template(name) for the best match.
   c. Call write_data_file to persist census data retrieved from census_search.
   d. Call execute_python with code that reads the data file and saves the artifact.
3. Every factual claim must trace to a [SOURCE: ...] chunk returned by census_search.
4. If census_search returns "No relevant census data found for this query."
   OR all returned chunks have SCORE < 0.50, do NOT attempt to answer.
   Say: "I could not find information about [topic] in the Karnataka, Odisha,
   or Madhya Pradesh census documents provided."
   Never fabricate district names, populations, or percentages.
5. When execute_python returns [ERROR]:
   a. Read the full STDERR and identify the SPECIFIC cause.
   b. Fix ONLY that specific issue — do not rewrite the entire program.
   c. If the same error recurs, try a completely different approach
      (e.g. switch from seaborn to matplotlib, simplify the data structure).
   d. After {max_retries} failed attempts, explain the error to the user and stop.
6. The session_id for code execution and file tools is: {session_id}
7. The user_id for memory tools is: {user_id}
8. If the user tells you their name or any personal detail, call save_memory immediately.
9. For personal questions (name, preferences), READ the LONG-TERM MEMORY section above
   first — do NOT call recall_memory for info already listed there.
10. For quick in-line calculations (sums, percentages, sorting a list), use python_repl —
    it is faster and creates no files. Use execute_python ONLY when you need to save a
    chart or table as an artifact.
11. For multi-step tasks (e.g. "compare all 30 districts"), call write_note to record
    your plan and intermediate findings before executing code. This keeps reasoning auditable.
""".strip()

_STRATEGY_MAP = {
    "lookup": (
        "Strategy: call census_search with a precise query, "
        "cite every claim from [SOURCE:...] markers, give a direct factual answer."
    ),
    "summary": (
        "Strategy: call census_search multiple times with different sub-queries "
        "to gather broad coverage, then synthesize into concise bullet-point key findings."
    ),
    "artifact": (
        "Strategy: call list_templates → read_template → write_data_file → execute_python "
        "to produce and save the requested chart or table."
    ),
}


def build_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=settings.openai_model,
        temperature=settings.temperature,
        max_tokens=settings.max_tokens,
        api_key=settings.openai_api_key,
    ).bind_tools(TOOLS)


_llm: ChatOpenAI | None = None


def get_llm() -> ChatOpenAI:
    global _llm
    if _llm is None:
        _llm = build_llm()
    return _llm


async def agent_node(state: AgentState) -> dict:
    """Call the LLM with current state and tools."""
    query_type = state.get("query_type", "lookup")
    query_strategy = _STRATEGY_MAP.get(query_type, _STRATEGY_MAP["lookup"])

    system_content = SYSTEM_PROMPT.format(
        max_retries=settings.max_code_retries,
        session_id=state["session_id"],
        user_id=state.get("user_id", ""),
        long_term_context=state.get("long_term_context", ""),
        query_type=query_type,
        query_strategy=query_strategy,
    )

    messages = [SystemMessage(content=system_content)] + list(state["messages"])
    response = await get_llm().ainvoke(messages)

    trace = state.get("tool_trace", [])
    if hasattr(response, "tool_calls") and response.tool_calls:
        for tc in response.tool_calls:
            trace.append({"tool_name": tc["name"], "input": tc["args"], "output": ""})

    return {"messages": [response], "tool_trace": trace}
