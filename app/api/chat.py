import json
import logging
import re
import time
import uuid as _uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.graph import census_agent, run_agent
from app.config import settings
from app.db.connection import get_db
from app.db.repositories.artifact_repo import save_artifact
from app.db.repositories.message_repo import get_session_messages, save_message
from app.db.repositories.session_repo import (
    create_session,
    get_session,
    set_session_title,
    touch_session,
)
from app.schemas.artifact import Artifact
from app.schemas.chat import ChatRequest, ChatResponse, ToolTraceEntry
from app.schemas.citation import Citation

router = APIRouter(prefix="/chat", tags=["chat"])
logger = logging.getLogger(__name__)

# Map file extensions to MIME types
_CONTENT_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "md": "text/markdown; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
}


def _get_content_type(filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return _CONTENT_TYPES.get(ext, "application/octet-stream")


def _infer_artifact_type(filename: str) -> str:
    if filename.endswith((".png", ".jpg", ".jpeg", ".gif")):
        return "chart"
    if filename.endswith((".md", ".csv")):
        return "table"
    return "summary"


async def _persist_artifacts_to_db(
    db: AsyncSession,
    sid: _uuid.UUID,
    artifact_files: list[str],
) -> None:
    """Read each generated artifact file from disk and save it to the DB."""
    for filename in artifact_files:
        file_path = settings.artifacts_dir / str(sid) / filename
        if not file_path.exists():
            logger.warning("Artifact file not found on disk, skipping DB save: %s", file_path)
            continue
        try:
            data = file_path.read_bytes()
            content_type = _get_content_type(filename)
            await save_artifact(db, sid, filename, data, content_type)
            logger.info("Saved artifact to DB: %s (%d bytes)", filename, len(data))
        except Exception as exc:
            logger.error("Failed to save artifact %s to DB: %s", filename, exc)


# ── Shared helpers ─────────────────────────────────────────────────────────────

async def _prepare_session(body: ChatRequest, db: AsyncSession):
    """Validate / create session and return (session, sid)."""
    try:
        user_uid = _uuid.UUID(body.user_uuid)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user_uuid")

    if body.session_id:
        try:
            sid = _uuid.UUID(body.session_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid session_id")
        session = await get_session(db, sid)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
    else:
        session = await create_session(db, user_uid)
        sid = session.id

    return session, sid


async def _build_lc_messages(sid: _uuid.UUID, body: ChatRequest, db: AsyncSession):
    history = await get_session_messages(db, sid, limit=settings.short_term_window)
    lc_messages = []
    for m in history:
        if m.role == "user":
            lc_messages.append(HumanMessage(content=m.content))
        elif m.role == "assistant":
            lc_messages.append(AIMessage(content=m.content))
    lc_messages.append(HumanMessage(content=body.message))
    return lc_messages


async def _persist_turn(
    db: AsyncSession,
    sid: _uuid.UUID,
    session,
    user_message: str,
    final_response: str,
    citations: list,
    artifact_files: list,
    tool_trace: list,
) -> None:
    await save_message(db, sid, "user", user_message)
    await save_message(
        db, sid, "assistant", final_response,
        citations=[c if isinstance(c, dict) else c.model_dump() for c in citations],
        artifact_paths=artifact_files,
        tool_calls=tool_trace,
    )
    if not session.title:
        await set_session_title(db, sid, user_message)
    await touch_session(db, sid)


# ── Blocking endpoint ──────────────────────────────────────────────────────────

@router.post("", response_model=ChatResponse)
async def chat(body: ChatRequest, db: AsyncSession = Depends(get_db)):
    session, sid = await _prepare_session(body, db)
    lc_messages = await _build_lc_messages(sid, body, db)

    result_state = await run_agent(
        session_id=str(sid),
        user_id=body.user_uuid,
        messages=lc_messages,
    )

    final_response = ""
    for msg in reversed(result_state["messages"]):
        if isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None):
            final_response = msg.content
            break

    citations = result_state.get("citations", [])
    artifact_files = result_state.get("artifact_files", [])
    query_type = result_state.get("query_type", "lookup")
    tool_trace = result_state.get("tool_trace", [])

    # Persist generated artifacts to DB so they survive container restarts
    await _persist_artifacts_to_db(db, sid, artifact_files)

    artifacts = [
        Artifact(artifact_type=_infer_artifact_type(f), filename=f,
                 description=f"Generated artifact: {f}", session_id=str(sid))
        for f in artifact_files
    ]

    await _persist_turn(db, sid, session, body.message, final_response,
                        citations, artifact_files, tool_trace)

    return ChatResponse(
        session_id=str(sid),
        response=final_response,
        citations=[Citation(**c) if isinstance(c, dict) else c for c in citations],
        artifacts=artifacts,
        query_type=query_type,
        tool_trace=[
            ToolTraceEntry(
                tool_name=t.get("tool_name", ""),
                input=t.get("input", {}),
                output=t.get("output", ""),
            )
            for t in tool_trace
        ],
    )


# ── Streaming endpoint (SSE) ───────────────────────────────────────────────────

@router.post("/stream")
async def chat_stream(body: ChatRequest, db: AsyncSession = Depends(get_db)):
    """Server-Sent Events endpoint. Yields JSON events as the agent runs:

    {"type": "tool_start", "tool": "...", "input": {...}}
    {"type": "tool_end",   "tool": "...", "output": "..."}
    {"type": "token",      "content": "..."}
    {"type": "done",       "session_id": "...", "citations": [...], "artifacts": [...],
                           "query_type": "...", "tool_trace": [...]}
    {"type": "error",      "message": "..."}
    """
    session, sid = await _prepare_session(body, db)
    lc_messages = await _build_lc_messages(sid, body, db)

    initial_state = {
        "session_id": str(sid),
        "user_id": body.user_uuid,
        "messages": lc_messages,
        "long_term_context": "",
        "citations": [],
        "artifact_files": [],
        "query_type": "lookup",
        "tool_trace": [],
        "error_count": 0,
    }

    async def event_generator():
        full_response = ""
        tool_trace: list[dict] = []
        final_state: dict = {}
        # Collect artifact filenames eagerly from tool outputs — do not rely
        # solely on final_state which may be empty if the graph is interrupted.
        streamed_artifact_files: list[str] = []

        def _sse(data: dict) -> str:
            return f"data: {json.dumps(data)}\n\n"

        try:
            async for event in census_agent.astream_events(
                initial_state,
                version="v2",
                config={"recursion_limit": 50},
            ):
                kind = event["event"]
                name = event.get("name", "")

                if kind == "on_tool_start":
                    inp = event["data"].get("input", {})
                    tool_trace.append({"tool_name": name, "input": inp, "output": ""})
                    yield _sse({"type": "tool_start", "tool": name, "input": inp})

                elif kind == "on_tool_end":
                    out = str(event["data"].get("output", ""))
                    # Collect artifact filenames from execute_python output and
                    # immediately save the files to DB so they survive restarts.
                    for m in re.finditer(r"ARTIFACTS_SAVED:\s*(.+)", out):
                        for fname in m.group(1).split(","):
                            fname = fname.strip()
                            if fname and fname not in streamed_artifact_files:
                                streamed_artifact_files.append(fname)
                                file_path = settings.artifacts_dir / str(sid) / fname
                                if file_path.exists():
                                    try:
                                        data_bytes = file_path.read_bytes()
                                        await save_artifact(
                                            db, sid, fname, data_bytes,
                                            _get_content_type(fname),
                                        )
                                        logger.info(
                                            "Saved artifact to DB: %s (%d bytes)",
                                            fname, len(data_bytes),
                                        )
                                    except Exception as exc:
                                        logger.error(
                                            "Failed to save artifact %s to DB: %s", fname, exc
                                        )
                    out_short = out[:500]
                    # Patch last matching trace entry
                    for entry in reversed(tool_trace):
                        if entry["tool_name"] == name and not entry["output"]:
                            entry["output"] = out_short
                            break
                    yield _sse({"type": "tool_end", "tool": name, "output": out_short})

                elif kind == "on_chat_model_stream":
                    # Only stream tokens from the main ReAct agent node —
                    # memory_updater and classify_query also call LLMs and
                    # their tokens must not leak into the user-facing response.
                    node = event.get("metadata", {}).get("langgraph_node", "")
                    if node == "agent":
                        chunk = event["data"].get("chunk")
                        if chunk and chunk.content:
                            full_response += chunk.content
                            yield _sse({"type": "token", "content": chunk.content})

                elif kind == "on_chain_end" and name == "LangGraph":
                    # Final state is available when the whole graph finishes
                    final_state = event["data"].get("output", {})
                    # Use the authoritative final response from state messages
                    for msg in reversed(final_state.get("messages", [])):
                        if isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None):
                            full_response = msg.content
                            break

        except Exception as exc:
            yield _sse({"type": "error", "message": str(exc)})
            return

        # Merge artifact files: prefer final_state, fall back to streamed collection
        citations_raw = final_state.get("citations", [])
        artifact_files = final_state.get("artifact_files", []) or streamed_artifact_files
        query_type = final_state.get("query_type", "lookup")

        # Save any artifact files not yet persisted (from the blocking final_state path)
        already_saved = set(streamed_artifact_files)
        for fname in artifact_files:
            if fname not in already_saved:
                file_path = settings.artifacts_dir / str(sid) / fname
                if file_path.exists():
                    try:
                        data_bytes = file_path.read_bytes()
                        await save_artifact(db, sid, fname, data_bytes, _get_content_type(fname))
                    except Exception as exc:
                        logger.error("Failed to save artifact %s to DB: %s", fname, exc)

        artifacts = [
            {"filename": f, "artifact_type": _infer_artifact_type(f),
             "session_id": str(sid),
             "url": f"/artifacts/{sid}/{f}"}
            for f in artifact_files
        ]

        # Persist to DB
        try:
            await _persist_turn(db, sid, session, body.message, full_response,
                                citations_raw, artifact_files, tool_trace)
        except Exception as exc:
            yield _sse({"type": "error", "message": f"DB persist error: {exc}"})
            return

        yield _sse({
            "type": "done",
            "session_id": str(sid),
            "response": full_response,
            "citations": [c if isinstance(c, dict) else c.model_dump() for c in citations_raw],
            "artifacts": artifacts,
            "query_type": query_type,
            "tool_trace": tool_trace,
        })

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
