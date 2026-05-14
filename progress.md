# Project Progress

## All Changes Made

---

### 1. Broken venv (resolved)
- **Error**: `Fatal error in launcher: Unable to create process using '...converge-census-chatbot\venv\Scripts\python.exe'`
- **Cause**: The `venv/` folder was copied/moved from a different path; venvs embed absolute paths and are not portable.
- **Fix**: Delete and recreate the venv in the current directory, then reinstall from `requirements.txt`.
  ```powershell
  Remove-Item -Recurse -Force venv
  python -m venv venv
  .\venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  ```

---

### 2. Wrong PostgreSQL driver in `.env` (resolved)
- **Error**: `sqlalchemy.exc.InvalidRequestError: The asyncio extension requires an async driver. The loaded 'psycopg2' is not async.`
- **Cause**: `.env` had `DATABASE_URL=postgresql://...` which resolves to the sync `psycopg2` driver. SQLAlchemy's async engine requires `asyncpg`.
- **Fix**: Changed to `postgresql+asyncpg://...?ssl=require`.
- **File**: [.env](.env)

---

### 3. Duplicate Streamlit widget key (resolved)
- **Error**: `streamlit.errors.StreamlitDuplicateElementKey` on `text_input` in `login_screen()`
- **Cause**: `main()` was called twice at module level — once inside `if __name__ == "__main__"` (Streamlit sets `__name__ = "__main__"`) and once as a bare `main()` on the next line. Every rerun rendered `login_screen()` twice, colliding on the same widget.
- **Fix**: Removed the redundant `if __name__ == "__main__": main()` block; kept only the single `main()` call.
- **File**: [frontend/streamlit_app.py](frontend/streamlit_app.py)

---

### 4. Long-term memory — data never saved (resolved)
- **Symptom**: User said "my name is Goutham" in session 1; session 2 bot replied "I don't have your name stored."
- **Root cause 1** (`memory_updater.py`): Only scanned the last human/AI message pair — earlier messages in the turn where personal info appeared were ignored.
- **Root cause 2** (`memory_updater.py`): Extraction prompt listed only `preference|insight|query_pattern|domain_fact` as valid types — no `personal_info`. GPT-4o-mini returned `[]` for a user's name, so nothing was ever written to the DB.
- **Root cause 3** (`memory_updater.py`): No deduplication — the same fact would accumulate across turns.
- **Root cause 4** (`agent.py`): `{{session_id}}` / `{{user_id}}` used double-braces in the template. Python `.format()` converts `{{x}}` → literal `{x}` text, so the real UUID never reached the prompt and `save_memory` / `recall_memory` tool calls were unreliable.

**Fixes:**
- `memory_updater.py`: Rewritten — scans ALL `HumanMessage` + `AIMessage` objects in the turn; adds `personal_info` as a mandatory extraction type with explicit "MUST extract names" instruction; strips markdown code fences from LLM response before JSON parsing; skips near-duplicates (`cosine ≥ 0.92`) via `fact_exists()`.
- `memory_repo.py`: Added `fact_exists(db, uid, embedding, threshold)` for deduplication before every write; added `get_personal_facts(db, uid)` to fetch all `personal_info` rows by direct filter (no embedding needed).
- `load_memory.py`: Rewritten — always loads `personal_info` facts first (user-level, always relevant regardless of query topic), then adds top-K semantic search results for other fact types; merges and deduplicates before building context.
- `agent.py`: Fixed double-brace bug; added rules 8 & 9 for explicit memory tool use.
- `memory_tools.py`: Added `personal_info` to documented `fact_type` options.

---

### 5. Long-term memory — data saved but agent ignores it (resolved)
- **Symptom**: `long_term_memory` table had "User's name is Goutham." stored, but bot still replied "I don't have your name."
- **Root cause 1** (`memory_repo.py`): `recall_facts()` had `AND fact_type != 'personal_info'` — added for dedup purposes in `load_memory_node` but also excluded personal_info from the `recall_memory` tool's search. Tool returned empty results.
- **Root cause 2** (`agent.py`): Rule 9 told the agent to call `recall_memory` for personal questions. The tool returned nothing (see above), so the agent denied knowing the name — even though the context was already in the system prompt.
- **Root cause 3** (`agent.py`): `{long_term_context}` was placed at the bottom of the system prompt after all rules. The model followed rules first, called `recall_memory`, got nothing, and never reached the context at the bottom.

**Fixes:**
- `memory_repo.py`: Removed `AND fact_type != 'personal_info'` exclusion from `recall_facts`. Deduplication in `load_memory_node` already handles duplicates via the `seen` set.
- `agent.py`: Moved `{long_term_context}` to the **top** of the system prompt inside a clearly labelled `=== LONG-TERM MEMORY ===` block so it is the first thing the model reads.
- `agent.py`: Rewrote Rule 9 — "read the LONG-TERM MEMORY section above first; do NOT call `recall_memory` for info already listed there."
- `load_memory.py`: Added structured logging (`INFO load_memory: N personal facts for user <uuid>`) so memory loads are visible in the FastAPI console.

---

## Files Changed

| File | Changes |
|---|---|
| [.env](.env) | `DATABASE_URL` driver changed to `asyncpg` |
| [frontend/streamlit_app.py](frontend/streamlit_app.py) | Removed duplicate `main()` call |
| [app/agents/nodes/memory_updater.py](app/agents/nodes/memory_updater.py) | Full rewrite: all-message scan, `personal_info` type, deduplication, JSON fence stripping |
| [app/agents/nodes/load_memory.py](app/agents/nodes/load_memory.py) | Full rewrite: always-load personal facts + semantic search + dedup merge + logging |
| [app/agents/nodes/agent.py](app/agents/nodes/agent.py) | Fixed double-brace bug; moved `long_term_context` to top; rewrote rules 8 & 9 |
| [app/db/repositories/memory_repo.py](app/db/repositories/memory_repo.py) | Added `fact_exists()`, `get_personal_facts()`; removed `personal_info` exclusion from `recall_facts` |
| [app/tools/memory_tools.py](app/tools/memory_tools.py) | Added `personal_info` to `fact_type` options in docstring |

---

---

### 6. Deployment setup — GitHub + Render (FastAPI) + Streamlit Cloud (frontend)

**Architecture:**
- FastAPI backend → **Render Web Service** (Docker-based, same account as Render PostgreSQL DB)
- Streamlit frontend → **Streamlit Cloud** (connects directly to GitHub repo)
- Database → **Render PostgreSQL** (already running, unchanged)

**Files created / modified:**

| File | What it does |
|---|---|
| [`Dockerfile`](Dockerfile) | Added missing `CMD` — container had no entrypoint and would crash on Render. Uses `${PORT:-8000}` so Render's injected `$PORT` is respected; falls back to 8000 for local `docker run`. |
| [`render.yaml`](render.yaml) | New — tells Render to build from Dockerfile and sets all env vars. `OPENAI_API_KEY` and `DATABASE_URL` are marked `sync: false` (must be set manually in Render dashboard, never committed). |
| [`frontend/requirements.txt`](frontend/requirements.txt) | New — Streamlit Cloud looks for `requirements.txt` in the same folder as the app file. Contains only `streamlit` + `requests` (≈2 MB). The root `requirements.txt` has `torch` (700 MB+) which would time out on Streamlit Cloud. |
| [`.gitignore`](.gitignore) | Added `.streamlit/secrets.toml` — Streamlit secrets file must never be committed. |
| [`.env.example`](.env.example) | Added `BACKEND_URL` and corrected `DATABASE_URL` format note. |

**Step-by-step deployment:**

#### Step 1 — Push to GitHub
```powershell
git init
git add .
git commit -m "Initial commit: Census Q&A Chatbot"
# Create a new repo on github.com, then:
git remote add origin https://github.com/<your-username>/<repo-name>.git
git branch -M main
git push -u origin main
```

#### Step 2 — Deploy FastAPI on Render
1. Go to [render.com](https://render.com) → **New → Web Service**
2. Connect your GitHub repo
3. Render detects `render.yaml` automatically — select **census-chatbot-api**
4. In the service settings → **Environment** → add:
   - `OPENAI_API_KEY` = your real key
   - `DATABASE_URL` = `postgresql+asyncpg://...?ssl=require` (your Render DB URL)
5. Deploy — Render builds the Docker image (includes sentence-transformer model baked in)
6. Copy the service URL: `https://census-chatbot-api.onrender.com`

#### Step 3 — Deploy Streamlit on Streamlit Cloud
1. Go to [share.streamlit.io](https://share.streamlit.io) → **New app**
2. Connect GitHub repo
3. Set **Main file path**: `frontend/streamlit_app.py`
4. Streamlit Cloud auto-detects `frontend/requirements.txt` (only 2 packages — fast build)
5. Go to **Advanced settings → Secrets** and add:
   ```toml
   BACKEND_URL = "https://census-chatbot-api.onrender.com"
   ```
6. Deploy

---

## Current Status

| Component | Status |
|---|---|
| FastAPI backend — local | Running |
| Streamlit frontend — local | Running |
| Database (Render PostgreSQL + asyncpg) | Connected |
| Long-term memory — write (extraction + dedup) | Fixed |
| Long-term memory — read (always-load personal + semantic) | Fixed |
| Long-term memory — agent prompt injection | Fixed |
| Dockerfile | Fixed (CMD added) |
| Render deployment config | Ready (`render.yaml`) |
| Streamlit Cloud deployment config | Ready (`frontend/requirements.txt`) |

---

## Phase 2 — Quality Improvements & Spec Compliance

### Issue 7: Tables split mid-row (resolved)

- **Symptom**: "Which district has the lowest sex ratio?" returned wrong answers.
- **Root cause**: `_TABLE_ROW_RE` was defined in `chunker.py` but never used. Tables were treated as plain text and split at 2000-char boundaries mid-row, destroying table structure.
- **Fix**: `chunk_markdown()` now collects contiguous `|`-prefixed lines as table blocks, kept intact up to `MAX_TABLE_CHARS = 6000`. Only oversized tables are split at row boundaries (every 40 rows). The `document_chunks` table is automatically truncated and rebuilt when embedding dims change.

### Issue 8: Poor embedding quality (resolved)

- **Root cause**: `all-MiniLM-L6-v2` (384-dim, general English) gave poor representation for Indian census vocabulary (district names, sex ratio, scheduled caste).
- **Fix**: Switched to OpenAI `text-embedding-3-small` (1536-dim). Startup migration truncates `document_chunks` if stored dims mismatch config dims, triggering automatic re-index.
- **Files changed**: `embedder.py`, `models.py` (Vector 384→1536), `config.py`, `main.py`, `Dockerfile`, `requirements.txt`

### Issue 9: Proper-noun retrieval failures (resolved)

- **Root cause**: Pure vector search missed specific district names (e.g., "Yadgir", "Vizianagaram") that were poorly embedded.
- **Fix**: Added hybrid search in `memory_repo.py` — PostgreSQL `ts_vector` BM25 + pgvector cosine, fused via Reciprocal Rank Fusion (RRF = `1/(60+rank_v) + 1/(60+rank_b)`). `census_search.py` now calls `hybrid_search_chunks()`.

### Issue 10: No data bridge between retrieval and code execution (resolved)

- **Root cause**: Python subprocess couldn't access numbers the LLM retrieved from `census_search`.
- **Fix**: Added `write_data_file` tool in `memory_tools.py`. Agent writes census data to `working_memory/{session_id}/data.csv` before calling `execute_python`, which reads it via `pd.read_csv()`.

### Issue 11: Weak graceful refusal for unanswerable questions (resolved)

- **Fix**: Rule 4 in `agent.py` SYSTEM_PROMPT now includes explicit score threshold: if all SCORE < 0.50, agent must refuse with a specific message rather than hallucinating.

### Issue 12: No streaming — spinner UX (resolved)

- **Fix**: Added `POST /chat/stream` SSE endpoint in `chat.py` using `census_agent.astream_events(version="v2")`. Streamlit replaced blocking `api_post` with `requests.post(..., stream=True)`. Tool calls appear as "🔧 Calling census_search…" live; response tokens stream character-by-character.

### Issue 13: No upfront query routing (resolved)

- **Root cause**: `response_formatter.py` used keyword heuristics to label query type AFTER the agent finished — not routing, just labelling.
- **Fix**: Added `classify_query_node` (GPT-4o-mini) between `load_memory` and `agent` in the graph. Classifies `lookup | summary | artifact` before the ReAct loop. Agent system prompt now includes `{query_type}` and a strategy hint.

### Issue 14: Agent had no template discovery mechanism (resolved)

- **Fix**: Added `list_templates` tool that reads `artifact_templates/` directory and returns all template names + one-line descriptions. Agent Rule 2 now says to call `list_templates` first before `read_template`.

### Issue 15: No intermediate reasoning notes on disk (resolved)

- **Fix**: Added `write_note` tool that appends free-form text to `working_memory/{session_id}/notes.md`. Rule 11 instructs agent to call it for multi-step tasks.

### Issue 16: LangChain pre-built tool not used (resolved)

- **Fix**: Added `PythonREPLTool` from `langchain_experimental` to TOOLS. Used for quick in-process calculations (no subprocess, no artifacts). Rule 10 distinguishes when to use `python_repl` vs `execute_python`.

### New artifact templates added

- `seaborn_heatmap.md` — district × metric correlation heatmap using seaborn
- `grouped_bar.md` — side-by-side multi-metric comparison
- `horizontal_bar.md` — ranked district lists (readable long names)

### Code runner preamble extended

`code_runner.py` preamble now auto-imports: `matplotlib (Agg)`, `plt`, `np`, `pd`, `sns` (with `whitegrid` theme), `plotly.express` (try/except). Generated code can use seaborn and plotly without extra imports.

### Current Status (Phase 2)

| Component | Status |
|---|---|
| Table-aware chunking | Fixed |
| Embedding model (text-embedding-3-small 1536-dim) | Deployed |
| Hybrid search BM25+pgvector RRF | Deployed |
| write_data_file + write_note tools | Added |
| list_templates tool | Added |
| PythonREPLTool (pre-built LangChain) | Added |
| classify_query_node | Added |
| Streaming SSE endpoint | Added |
| Streamlit streaming UI | Updated |
| seaborn + plotly in preamble | Added |
| 3 new artifact templates | Added |
| All 5 docs updated | Done |

---

## Phase 3 — Runtime Bug Fixes & Robustness

### Issue 17: langchain-experimental version conflict (resolved)

- **Symptom**: `uv pip install -r requirements.txt` failed — `langchain-experimental==0.0.65` requires `langchain-core<0.3.0` but the rest of the stack is on `langchain-core==0.3.27`.
- **Fix**: Changed pin to `langchain-experimental>=0.3.0,<0.4.0`. The 0.3.x release line aligns with `langchain-core` 0.3.x.
- **File**: `requirements.txt`

---

### Issue 18: Wrong PostgreSQL driver in `.env` (resolved)

- **Symptom**: `sqlalchemy.exc.InvalidRequestError: The asyncio extension requires an async driver. The loaded 'psycopg2' is not async.`
- **Cause**: `.env` had `DATABASE_URL=postgresql://...` which resolves to the sync `psycopg2` driver.
- **Fix**: Changed to `postgresql+asyncpg://...?ssl=require`.
- **File**: `.env`

---

### Issue 19: Memory extraction JSON leaking into streamed response (resolved)

- **Symptom**: Every agent response ended with raw JSON like `[{"fact":"User is focused on Madhya Pradesh...","type":"domain_fact"}]`. This was the output of the `memory_updater_node`'s internal GPT-4o-mini call, not part of the agent's response.
- **Root cause**: The streaming endpoint captured `on_chat_model_stream` events from **all** LLM calls in the graph, including `memory_updater_node`'s GPT-4o-mini invocation. The extraction JSON tokens were appended to `full_response`.
- **Fix**: Filter `on_chat_model_stream` by `event["metadata"]["langgraph_node"] == "agent"` — only stream tokens from the main ReAct node. Additionally, extract the authoritative final response from `final_state["messages"]` (the `on_chain_end` output) rather than from the accumulated streamed tokens.
- **File**: `app/api/chat.py`

---

### Issue 20: Image alt-text chunks flooding the retrieval index (resolved)

- **Symptom**: Every retrieval query (e.g. "literacy rate in Madhya Pradesh") returned description-only chunks like "Line graph showing literacy rates for males and females..." with very low data value — no actual numbers. The real data paragraphs and tables were never surfaced.
- **Root cause**: The census markdown files duplicate every image's alt-text as a standalone plain-text paragraph immediately after the image tag (e.g. `![Map of MP...](img.jpg)` followed on the next line by `Map of MP...` as plain text). These duplicate paragraphs contain keywords from every topic (literacy, sex ratio, population) and were indexed as searchable chunks, ranking highly because of keyword density — but containing no actual census data.
- **Fix**: `chunk_markdown()` now:
  1. Pre-scans the full document to collect all alt-text strings via `_collect_alt_texts()`.
  2. Skips lines that match `_IMG_TAG_RE` (markdown image tags `![...](...)`) .
  3. Skips plain-text lines whose content exactly matches a collected alt-text string.
- **FORCE_REINDEX**: Added `FORCE_REINDEX=true/false` env var. Set to `true` for one restart to truncate `document_chunks` and rebuild with clean chunks. Automatically resets to `false` (not self-clearing — operator must reset manually).
- **Files**: `app/retrieval/chunker.py`, `app/config.py`, `app/main.py`, `.env`

---

### Issue 21: RAG_TOP_K env override stuck at 5 (resolved)

- **Symptom**: Config default was `rag_top_k=10` but `.env` still had `RAG_TOP_K=5`, overriding it.
- **Fix**: Updated `.env` to `RAG_TOP_K=10`.
- **File**: `.env`

---

### Issue 22: LangGraph recursion limit of 25 hit during code retry loops (resolved)

- **Symptom**: `Agent error: Recursion limit of 25 reached without hitting a stop condition.` — appeared in the UI when the agent retried code execution multiple times.
- **Root cause**: LangGraph's default recursion limit is 25 graph steps. Each code error → retry → tool call cycle consumes 2–3 steps. Three retries plus classify_query, load_memory, citation_builder, memory_updater, response_formatter nodes easily exceed 25.
- **Fix**: Pass `config={"recursion_limit": 50}` to both `census_agent.ainvoke()` (blocking path) and `census_agent.astream_events()` (streaming path).
- **Files**: `app/agents/graph.py`, `app/api/chat.py`

---

### Issue 23: Missing user question bubble on agent error (resolved)

- **Symptom**: When an agent error occurred, the user's question disappeared from the chat UI while the partial streamed bot text remained visible as an orphaned message.
- **Root cause**: The error handler called `st.session_state.chat_messages.pop()` (removing the optimistic user message) and then `return` — without calling `st.rerun()`. The inline streaming rendering (the partial bot text) stayed on-screen from the current Streamlit run, but the user message was gone from state.
- **Fix**: On error, keep the user message, append an assistant error bubble (`⚠️ Sorry, an error occurred: ...`), and call `st.rerun()`. The full conversation including the question and error response is then cleanly re-rendered from `chat_messages`.
- **File**: `frontend/streamlit_app.py`

---

### Issue 24: Code execution used system Python — libraries missing (resolved)

- **Symptom**: `execute_python` returned `[ERROR] STDERR: ModuleNotFoundError: No module named 'seaborn'` (or pandas/matplotlib) even though they were installed in the venv.
- **Root cause**: `subprocess.run(["python", ...])` on Windows resolves to the system-level Python interpreter, not the virtual environment's Python. The venv packages are not visible to the system Python.
- **Fix**: Changed to `subprocess.run([sys.executable, ...])`. `sys.executable` is the exact Python binary running the FastAPI process — guaranteed to be the venv Python with all installed packages.
- **File**: `app/tools/code_runner.py`

---

### Issue 25: Generated charts not displaying as images — shown as links (resolved)

- **Symptom**: After a chart was successfully generated, the agent's text said "You can view it [here](link)" instead of the image rendering inline in Streamlit.
- **Root cause**: The streaming endpoint relied solely on `final_state.get("artifact_files", [])` to populate the artifacts list in the `done` SSE event. If `final_state` was empty or not captured (e.g. due to early return or event timing), `artifacts` in the done event was `[]` → Streamlit had no filenames to render → no `st.image()` call was made.
- **Fix**: Artifacts are now collected eagerly during the streaming event loop: each `on_tool_end` event output is scanned for `ARTIFACTS_SAVED: filename.png` markers. These are merged with `final_state.get("artifact_files", [])` as a fallback. The `done` event now reliably includes artifact filenames regardless of whether `final_state` was captured.
- **File**: `app/api/chat.py`

---

## Files Changed (Phase 3)

| File | Changes |
|---|---|
| `requirements.txt` | `langchain-experimental` version pinned to `>=0.3.0,<0.4.0` |
| `.env` | Driver changed to `asyncpg`; `RAG_TOP_K=10`; `FORCE_REINDEX` flag added |
| `app/retrieval/chunker.py` | Added `_IMG_TAG_RE`, `_IMG_ALT_RE`, `_collect_alt_texts()`; `chunk_markdown()` skips image markdown and standalone alt-text duplicates |
| `app/config.py` | Added `force_reindex: bool = False` field |
| `app/main.py` | `_init_db()` checks `settings.force_reindex` first; truncates `document_chunks` if true |
| `app/api/chat.py` | SSE token filter by `langgraph_node=="agent"`; authoritative response from `final_state`; artifact collection from `on_tool_end` events; `recursion_limit=50` passed to `astream_events` |
| `app/agents/graph.py` | `run_agent()` passes `config={"recursion_limit": 50}` to `ainvoke` |
| `app/tools/code_runner.py` | Subprocess uses `sys.executable` instead of `"python"` |
| `frontend/streamlit_app.py` | Error handler keeps user message, appends assistant error bubble, calls `st.rerun()` |

---

### Current Status (Phase 3)

| Component | Status |
|---|---|
| langchain-experimental version conflict | Fixed |
| asyncpg driver in DATABASE_URL | Fixed |
| Memory JSON leaking into streamed response | Fixed |
| Image alt-text chunks flooding RAG index | Fixed |
| FORCE_REINDEX flag for manual rebuild | Added |
| RAG_TOP_K=10 (was overridden to 5) | Fixed |
| LangGraph recursion limit raised to 50 | Fixed |
| Missing user question on agent error | Fixed |
| Code execution using system Python | Fixed |
| Artifact images rendering as links | Fixed |

