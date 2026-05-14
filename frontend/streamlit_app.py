"""Streamlit frontend for the Census Q&A Chatbot — with live streaming."""
from __future__ import annotations

import json
import os

import requests
import streamlit as st

# On Streamlit Cloud, secrets are set in the app's Secrets settings
# (Advanced → Secrets) and are accessible via st.secrets.  os.getenv works too
# since Streamlit Cloud injects secrets as env vars, but the explicit st.secrets
# lookup is the canonical way to read them.
def _get_backend_url() -> str:
    try:
        return st.secrets["BACKEND_URL"]
    except (KeyError, AttributeError, FileNotFoundError):
        pass
    return os.getenv("BACKEND_URL", "http://localhost:8000")


BACKEND_URL = _get_backend_url()

st.set_page_config(
    page_title="Census Q&A Chatbot",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def api_post(path: str, body: dict) -> dict | None:
    try:
        r = requests.post(f"{BACKEND_URL}{path}", json=body, timeout=120)
        r.raise_for_status()
        return r.json()
    except requests.RequestException as e:
        st.error(f"API error: {e}")
        return None


def api_get(path: str) -> dict | list | None:
    try:
        r = requests.get(f"{BACKEND_URL}{path}", timeout=30)
        r.raise_for_status()
        return r.json()
    except requests.RequestException as e:
        st.error(f"API error: {e}")
        return None


def load_session_history(session_id: str) -> list[dict]:
    data = api_get(f"/sessions/{session_id}/history")
    return data or []


def fetch_user_sessions(user_uuid: str) -> list[dict]:
    data = api_get(f"/users/{user_uuid}/sessions")
    return data or []


# ── Login Screen ──────────────────────────────────────────────────────────────

def login_screen() -> None:
    st.title("📊 Census Q&A Chatbot")
    st.markdown(
        "Ask questions about Indian Census 2011 data for Karnataka, Odisha & Madhya Pradesh."
    )
    st.divider()

    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.subheader("Enter your User ID to continue")
        display_id = st.text_input(
            "User ID",
            placeholder="e.g. alice or john_doe",
            label_visibility="collapsed",
            key="login_user_id",
        )
        if st.button("Continue →", type="primary", use_container_width=True):
            if not display_id.strip():
                st.warning("Please enter a User ID.")
                return

            data = api_post("/users/login", {"display_id": display_id.strip()})
            if data:
                st.session_state.user_uuid = data["user_uuid"]
                st.session_state.display_id = data["display_id"]
                st.session_state.is_new_user = data["is_new"]
                st.session_state.current_session_id = None
                st.session_state.chat_messages = []
                st.rerun()


# ── Sidebar ───────────────────────────────────────────────────────────────────

def render_sidebar() -> None:
    with st.sidebar:
        st.markdown(f"### 👤 {st.session_state.display_id}")

        if st.button("Logout", use_container_width=True):
            for key in ["user_uuid", "display_id", "current_session_id", "chat_messages"]:
                st.session_state.pop(key, None)
            st.rerun()

        st.divider()

        if st.button("➕ New Chat", use_container_width=True, type="primary"):
            st.session_state.current_session_id = None
            st.session_state.chat_messages = []
            st.rerun()

        st.markdown("#### Past Sessions")
        sessions = fetch_user_sessions(st.session_state.user_uuid)
        for s in sessions:
            title = s.get("title") or "Untitled"
            title_short = title[:40] + "…" if len(title) > 40 else title
            if st.button(title_short, key=s["session_id"], use_container_width=True):
                st.session_state.current_session_id = s["session_id"]
                st.session_state.chat_messages = _load_chat_messages(s["session_id"])
                st.rerun()


def _load_chat_messages(session_id: str) -> list[dict]:
    history = load_session_history(session_id)
    return [
        {
            "role": m["role"],
            "content": m["content"],
            "citations": m.get("citations", []),
            "artifact_paths": m.get("artifact_paths", []),
        }
        for m in history
    ]


# ── Artifact rendering ────────────────────────────────────────────────────────

def _render_artifact(filename: str, session_id: str) -> None:
    artifact_url = f"{BACKEND_URL}/artifacts/{session_id}/{filename}"
    if filename.endswith((".png", ".jpg")):
        try:
            resp = requests.get(artifact_url, timeout=10)
            if resp.status_code == 200:
                st.image(resp.content, caption=filename)
        except Exception:
            st.caption(f"[Chart: {filename}]")
    elif filename.endswith(".md"):
        try:
            resp = requests.get(artifact_url, timeout=10)
            if resp.status_code == 200:
                st.markdown(resp.text)
        except Exception:
            st.caption(f"[Table: {filename}]")
    else:
        st.caption(f"[Artifact: {filename}]")


# ── Tool trace panel ──────────────────────────────────────────────────────────

def _render_tool_trace(tool_trace: list[dict]) -> None:
    if not tool_trace:
        return
    with st.expander(f"🔧 Tool Trace ({len(tool_trace)} call(s))", expanded=False):
        for entry in tool_trace:
            tool_name = entry.get("tool_name", "?")
            st.markdown(f"**`{tool_name}`**")
            inp = entry.get("input", {})
            if inp:
                st.json(inp)
            out = entry.get("output", "")
            if out:
                st.code(str(out)[:600], language="text")
            st.divider()


# ── Chat screen ───────────────────────────────────────────────────────────────

def render_chat() -> None:
    st.title("📊 Census Q&A Chatbot")

    if st.session_state.get("is_new_user"):
        st.success(
            f"Welcome! Your User ID is: **{st.session_state.display_id}**. "
            "Remember it to continue your sessions later."
        )
        st.session_state.is_new_user = False
    else:
        st.info(f"Welcome back, **{st.session_state.display_id}**!")

    chat_container = st.container()
    with chat_container:
        for msg in st.session_state.get("chat_messages", []):
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

                if msg.get("citations"):
                    with st.expander(f"📎 {len(msg['citations'])} citation(s)"):
                        for c in msg["citations"]:
                            score = c.get("relevance_score") or c.get("score", 0)
                            confidence = (
                                "🟢 high" if score >= 0.75
                                else "🟡 medium" if score >= 0.50
                                else "🔴 low"
                            )
                            st.markdown(
                                f"**{c.get('source_file', '')}** › {c.get('section', '')} "
                                f"— {confidence} ({score:.3f})"
                            )
                            st.caption(c.get("snippet", ""))
                            st.divider()

                for path in msg.get("artifact_paths", []):
                    _render_artifact(path, msg.get("session_id",
                                                    st.session_state.get("current_session_id", "")))

                if msg.get("tool_trace"):
                    _render_tool_trace(msg["tool_trace"])

    user_input = st.chat_input("Ask about census data…")
    if user_input:
        _send_message_streaming(user_input)


# ── Streaming message send ────────────────────────────────────────────────────

def _send_message_streaming(user_input: str) -> None:
    session_id = st.session_state.get("current_session_id")

    # Optimistically display user message
    st.session_state.chat_messages.append(
        {"role": "user", "content": user_input, "citations": [], "artifact_paths": []}
    )

    payload: dict = {
        "user_uuid": st.session_state.user_uuid,
        "message": user_input,
    }
    if session_id:
        payload["session_id"] = session_id

    # Live streaming placeholders
    with st.chat_message("assistant"):
        status_box = st.empty()
        response_box = st.empty()

    tool_trace: list[dict] = []
    full_response = ""
    done_data: dict = {}
    streaming_ok = False

    try:
        with requests.post(
            f"{BACKEND_URL}/chat/stream",
            json=payload,
            stream=True,
            timeout=180,
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                if isinstance(line, bytes):
                    line = line.decode("utf-8")
                if not line.startswith("data: "):
                    continue

                try:
                    event = json.loads(line[6:])
                except json.JSONDecodeError:
                    continue

                etype = event.get("type")

                if etype == "tool_start":
                    tool_name = event.get("tool", "?")
                    status_box.info(f"🔧 Calling **{tool_name}**…")
                    tool_trace.append({
                        "tool_name": tool_name,
                        "input": event.get("input", {}),
                        "output": "",
                    })

                elif etype == "tool_end":
                    tool_name = event.get("tool", "?")
                    out = event.get("output", "")
                    for entry in reversed(tool_trace):
                        if entry["tool_name"] == tool_name and not entry["output"]:
                            entry["output"] = out
                            break
                    status_box.empty()

                elif etype == "token":
                    full_response += event.get("content", "")
                    response_box.markdown(full_response + "▌")

                elif etype == "done":
                    done_data = event
                    status_box.empty()
                    response_box.markdown(full_response)
                    streaming_ok = True

                elif etype == "error":
                    err_msg = event.get("message", "unknown error")
                    status_box.empty()
                    # Keep user message; append an error response instead of removing
                    st.session_state.chat_messages.append({
                        "role": "assistant",
                        "content": f"⚠️ Sorry, an error occurred: {err_msg}",
                        "citations": [],
                        "artifact_paths": [],
                    })
                    st.rerun()
                    return

    except requests.RequestException as e:
        status_box.empty()
        st.session_state.chat_messages.append({
            "role": "assistant",
            "content": f"⚠️ Connection error: {e}",
            "citations": [],
            "artifact_paths": [],
        })
        st.rerun()
        return

    if not streaming_ok:
        # Fallback: show whatever was streamed
        response_box.markdown(full_response or "*(no response)*")

    sid = done_data.get("session_id") or session_id or ""
    citations = done_data.get("citations", [])
    artifacts = done_data.get("artifacts", [])
    artifact_filenames = [a["filename"] for a in artifacts]
    query_type = done_data.get("query_type", "lookup")

    st.session_state.current_session_id = sid

    # Render citations and artifacts inline (they appeared after streaming finished)
    if citations:
        with st.expander(f"📎 {len(citations)} citation(s)"):
            for c in citations:
                score = c.get("relevance_score") or c.get("score", 0)
                confidence = (
                    "🟢 high" if score >= 0.75
                    else "🟡 medium" if score >= 0.50
                    else "🔴 low"
                )
                st.markdown(
                    f"**{c.get('source_file', '')}** › {c.get('section', '')} "
                    f"— {confidence} ({score:.3f})"
                )
                st.caption(c.get("snippet", ""))
                st.divider()

    for a in artifacts:
        _render_artifact(a["filename"], sid)

    if tool_trace:
        _render_tool_trace(tool_trace)

    # Save to session state for history rendering on rerun
    st.session_state.chat_messages.append({
        "role": "assistant",
        "content": full_response,
        "citations": citations,
        "artifact_paths": artifact_filenames,
        "session_id": sid,
        "tool_trace": tool_trace,
        "query_type": query_type,
    })

    st.rerun()


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    if "user_uuid" not in st.session_state:
        login_screen()
    else:
        render_sidebar()
        render_chat()


main()
