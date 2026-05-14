# Design Document — Census Q&A Chatbot

## Problem Shape

Three distinct query types require different agent behaviours:

| Type | Example | What the agent must do |
|------|---------|------------------------|
| Lookup | "What is the literacy rate in Yadgir?" | Retrieve → cite → answer |
| Summary | "Summarize key findings for Odisha" | Retrieve multiple chunks → synthesize |
| Artifact | "Show a bar chart comparing populations" | Retrieve → read template → generate + execute code → render |

A single LLM call cannot reliably handle all three. The system needs an agentic loop where the model decides which tools to invoke, in what order, based on the query.

---

## Architecture Decisions

### 1. LangGraph for Agent Orchestration

**Choice**: LangGraph `StateGraph` with a ReAct-style tool loop.

**Why**: LangGraph makes agent topology explicit and auditable. The graph shows exactly which nodes run, in what order, and under what conditions. This is easier to debug than opaque agent loops (e.g. `AgentExecutor`). Built-in `add_messages` reducer handles message accumulation correctly across turns.

**Graph flow**:
```
START → load_memory → agent → (tool_calls?) → tools → agent → ...
                                                    → citation_builder → memory_updater → response_formatter → END
```

**Alternative considered**: LangChain `AgentExecutor`. Rejected because it hides the loop structure and makes it harder to inject custom nodes (like `load_memory` and `memory_updater`).

### 2. Render PostgreSQL + pgvector as Unified Store

**Choice**: One hosted PostgreSQL instance (Render) handles RAG document chunks, session memory, and long-term memory.

**Why**: Avoids running a separate vector database (ChromaDB, Pinecone) and eliminates the local `db` Docker container. Render's PostgreSQL has pgvector pre-available, is accessible from any machine, and means `docker compose up` needs zero local DB setup.

**Connection string** (asyncpg driver + SSL required by Render):
```
postgresql+asyncpg://<user>:<password>@<host>.render.com/<dbname>?ssl=require
```

**Engine tuning for Render free tier** (max 25 connections):
```python
create_async_engine(url, pool_size=5, max_overflow=10,
                    pool_pre_ping=True, pool_recycle=300)
```
- `pool_pre_ping` — detects connections Render killed after 5 min idle
- `pool_recycle=300` — proactively replaces connections before Render drops them

**Schema** (auto-applied on first startup — no manual SQL needed):
- `document_chunks` — census text with `vector(384)` embeddings
- `users` — identity: `SHA-256(display_id)` → UUID
- `sessions` / `messages` — short-term conversation history per user
- `long_term_memory` — cross-session facts with `vector(384)` for semantic recall

**Auto-init in `app/main.py` lifespan**:
```python
await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
await conn.run_sync(Base.metadata.create_all)
```
This runs on every startup and is fully idempotent — safe to restart without re-creating tables.

### 3. Filesystem as Working Memory

**Choice**: Every code file and tool trace is written to disk under `working_memory/{session_id}/`.

**Why**: The assignment explicitly asks for "filesystem as working memory." Writing code to disk before executing it means:
- The code is auditable (not ephemeral)
- The trace.jsonl file captures the full tool call history per session
- Artifacts (charts, tables) persist under `artifacts/{session_id}/` and are served via FastAPI's StaticFiles

### 4. Declarative Artifact Templates

**Choice**: Markdown files in `artifact_templates/` describe how to produce each output type. The agent reads these before generating code.

**Why**: Decouples the "how to make a chart" knowledge from the LLM's prompt. Templates can be updated without redeploying. The agent reads `bar_chart.md`, sees the exact pattern to follow, and generates code that conforms to it — rather than hallucinating matplotlib idioms.

**Alternative**: Hardcode chart generation logic as Python functions. Rejected because it prevents the agent from writing code "as reasoning" — the assignment specifically asks for agents that write and execute code, not just call pre-built functions.

### 5. Two-Tier Memory

**Short-term** (per session):
- LangGraph `AgentState.messages` holds the full conversation for the current turn
- PostgreSQL `messages` table persists this across restarts
- Last 20 messages loaded as context on each turn

**Long-term** (cross-session):
- After each assistant response, `memory_updater` uses `gpt-4o-mini` to extract 0–2 saveable facts
- Facts are embedded and stored in `long_term_memory` with pgvector
- At turn start, `load_memory` runs semantic search and injects top-3 relevant facts as system context
- This enables the agent to remember user preferences (e.g. "User prefers bar charts") across sessions

### 6. User Identity via Deterministic UUID

**Choice**: `SHA-256(display_id.lower().strip())` → UUID. No passwords.

**Why**: For a demo system, this gives persistent identity without authentication complexity. The same string always maps to the same UUID, so users can re-enter their ID on any device and recover their history. The display_id string is user-friendly; the UUID is what the database stores internally.

### 7. subprocess for Code Execution

**Choice**: `subprocess.run(["python", code_file], capture_output=True, timeout=30)`.

**Why**: Simple, reliable, captures both stdout and stderr. The 30-second timeout prevents runaway code. Errors are returned to the agent as part of tool output, so the agent can retry with a corrected version (up to 3 times).

**Alternative considered**: RestrictedPython. Rejected because it doesn't support all stdlib modules (e.g. pathlib) and adds complexity without proportionate security benefit for a controlled demo environment.

### 8. OpenAI GPT-4o + text-embedding-3-small

**LLM**: GPT-4o — best tool use reliability, reliable JSON extraction for memory facts.

**Embeddings**: `text-embedding-3-small` (1536 dimensions) via OpenAI API — significantly better than the initial `all-MiniLM-L6-v2` (384-dim, general English) for Indian census vocabulary (district names, administrative terms, caste categories). Embedding calls are batched in groups of 100 to stay within API limits.

**Deliberate deviation from spec**: The assignment suggests Groq/Nebius/NVIDIA (free-credits providers). GPT-4o was chosen for superior tool-use reliability and structured JSON extraction. With another day I'd add a `PROVIDER` env var to switch between providers — LangChain's `ChatOpenAI` and `ChatGroq` are a one-line swap.

---

## Citation Design

Every call to `census_search` returns chunks prefixed with:
```
[SOURCE: Karnataka | SECTION: Chapter 3 > Literacy | CHUNK_ID: abc-123 | SCORE: 0.92]
```

The `citation_builder` node scans all `ToolMessage` content for these markers and builds `Citation` objects that are returned to the frontend. This makes citations automatic and consistent — the agent doesn't need to be prompted to cite; the structure is baked into the tool output format.

---

## Running the System (Render PostgreSQL)

The database is hosted on Render — no local Postgres container is needed.

### Prerequisites
- Python 3.11+
- Docker + Docker Compose (for containerised run)
- OpenAI API key
- The Render DB is already provisioned at:
  `dpg-d829t11kh4rs73c1kr3g-a.singapore-postgres.render.com/census_db_qnls`

---

### Option A — Docker Compose (recommended)

```bash
# 1. Copy env file and fill in your OpenAI key
cp .env.example .env
# Open .env and set:  OPENAI_API_KEY=sk-...

# 2. Build and start (app + frontend — no local db container)
docker compose up --build
```

- Chatbot UI → http://localhost:8501
- API docs  → http://localhost:8000/docs
- Health    → http://localhost:8000/health

On **first run** the app automatically:
1. Connects to Render PostgreSQL via SSL
2. Runs `CREATE EXTENSION IF NOT EXISTS vector`
3. Creates all five tables (`users`, `sessions`, `messages`, `document_chunks`, `long_term_memory`)
4. Chunks + embeds the three census markdown files and inserts them into `document_chunks` (~2–3 min)

Subsequent starts skip step 4 (index already populated).

---

### Option B — Local Python (no Docker)

```bash
# 1. Create and activate a virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # Mac/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set up environment
cp .env.example .env
# Open .env and set:  OPENAI_API_KEY=sk-...
# DATABASE_URL is already set to the Render URL — no change needed

# 4. Start the API (terminal 1)
uvicorn app.main:app --reload

# 5. Start the frontend (terminal 2)
streamlit run frontend/streamlit_app.py
```

- Chatbot UI → http://localhost:8501
- API        → http://localhost:8000

---

### Option C — Run tests only (no DB required for most tests)

```bash
pip install -r requirements.txt
pytest tests/ -v
```

Tests that hit the DB are mocked — only `test_retrieval.py` embedder tests require the model download (~80 MB, cached after first run).

---

### Environment Variables (`.env`)

| Variable | Required | Description |
|---|---|---|
| `OPENAI_API_KEY` | **Yes** | Your OpenAI key (`sk-...`) |
| `DATABASE_URL` | Pre-filled | Render PostgreSQL — asyncpg + ssl=require |
| `CENSUS_DATA_DIR` | Optional | Path to census `.md` files (default `./data/census`) |
| `ARTIFACTS_DIR` | Optional | Where charts/tables are saved (default `./artifacts`) |
| `WORKING_MEMORY_DIR` | Optional | Code + trace files (default `./working_memory`) |
| `OPENAI_MODEL` | Optional | Default `gpt-4o` |
| `CODE_EXEC_TIMEOUT` | Optional | Subprocess timeout in seconds (default `30`) |

---

### Verifying the Render DB connection

```bash
# Quick connection test (after setting up .env)
python -c "
import asyncio, asyncpg, os
from dotenv import load_dotenv
load_dotenv()
url = os.getenv('DATABASE_URL').replace('postgresql+asyncpg','postgresql')
async def test():
    conn = await asyncpg.connect(url)
    ver = await conn.fetchval('SELECT version()')
    print('Connected:', ver[:50])
    await conn.close()
asyncio.run(test())
"
```

---

---

## Phase 2 Architecture Additions

### 9. Query-Type Classification Node

A `classify_query_node` runs immediately after `load_memory` using GPT-4o-mini (cheap, fast). It classifies the user query into `lookup | summary | artifact` before the ReAct loop starts. The classified type is injected into the system prompt so the agent knows its strategy upfront:

- **lookup**: call census_search + cite every claim
- **summary**: call census_search multiple times, synthesize into bullet points
- **artifact**: list_templates → read_template → write_data_file → execute_python

**Why**: The previous approach guessed query type AFTER the agent finished (in `response_formatter.py`). That was just labelling, not routing. Upfront classification gives the agent a clear strategy from the first token.

### 10. Hybrid Search (BM25 + pgvector, RRF Fusion)

Census queries frequently reference specific proper nouns (district names like "Yadgir", "Vizianagaram"). Dense retrieval alone misses these when the embedding model hasn't seen them in training. PostgreSQL's built-in `ts_vector` + `plainto_tsquery` catches exact tokens.

Both result sets are combined using Reciprocal Rank Fusion: `score = 1/(60+rank_vector) + 1/(60+rank_bm25)`. No additional infrastructure required — PostgreSQL handles both.

### 11. Table-Aware Chunking (Bug Fix)

`_TABLE_ROW_RE` was defined in the original chunker but never used. Tables were treated as plain text and split at 2000-char boundaries mid-row. A 30-district sex-ratio table became 2–3 broken chunks, causing "which district has the lowest sex ratio?" to return wrong answers.

Tables are now collected as contiguous `|`-prefixed blocks and kept intact up to `MAX_TABLE_CHARS = 6000`. Only oversized tables are split at row boundaries (every 40 rows).

### 12. Streaming (LangGraph `astream_events` → SSE → Streamlit)

A `POST /chat/stream` endpoint uses LangGraph's `astream_events(version="v2")` to emit SSE events:
- `tool_start` / `tool_end`: visible in the Streamlit UI as live status messages
- `token`: streamed response character-by-character with a typing cursor
- `done`: final citations, artifacts, tool trace

Streamlit uses `requests.post(..., stream=True)` with `iter_lines()` to consume events. Tool calls appear as "🔧 Calling census_search…" inline as they fire.

### 13. Enhanced Tool Set

| Tool | Type | Purpose |
|---|---|---|
| `write_data_file` | Custom | Saves retrieved data (CSV/JSON) to `working_memory/` so `execute_python` can read it |
| `write_note` | Custom | Appends reasoning notes to `notes.md` in `working_memory/` |
| `list_templates` | Custom | Reads `artifact_templates/` directory, returns names + descriptions |
| `python_repl` | LangChain pre-built | Quick in-process calculations (no subprocess, no artifacts) |

### 14. Working Memory Filesystem Layout

```
working_memory/{session_id}/
├── notes.md            ← agent's intermediate reasoning (write_note)
├── code_{ts}.py        ← generated Python code (execute_python)
├── trace.jsonl         ← full execution log per tool call
└── data_{ts}.csv/json  ← data files written for code to consume (write_data_file)

artifacts/{session_id}/
├── bar_chart.png
├── heatmap.png
└── comparison_table.md
```

### 15. Image Alt-text Stripping in the Chunker

**Problem discovered in production**: Every census markdown file duplicates each image's alt-text as a standalone plain-text paragraph immediately after the image tag. With hundreds of charts and maps per document, this produced thousands of description-only chunks ("Line graph showing literacy rates for males, females, and the gender gap in urban Madhya Pradesh from 1981 to 2011…"). Because these chunks contain topic keywords from every section, they ranked highly for almost every query — returning map descriptions instead of actual data.

**Fix in `chunk_markdown()`**:
```python
_alt_texts = _collect_alt_texts(content)   # collect all ![alt](url) alt-texts
for line in content.split("\n"):
    if _IMG_TAG_RE.match(line): continue    # skip the image tag itself
    if line.strip() in _alt_texts: continue # skip the duplicate plain-text copy
    ...
```

**FORCE_REINDEX flag**: Since the auto-migrate only triggers on embedding dimension change, a `FORCE_REINDEX=true` env var was added. When set, the startup lifecycle truncates `document_chunks` before calling `ensure_indexed()`, forcing a full clean rebuild. Operator resets to `false` after the first clean start.

### 16. Streaming Token Isolation

**Problem**: LangGraph's `astream_events(version="v2")` emits `on_chat_model_stream` events for **every** LLM call inside any graph node — including `memory_updater_node`'s internal GPT-4o-mini call. The SSE consumer was collecting all tokens, so the memory extraction JSON appeared at the end of every user-facing response.

**Fix**: Filter `on_chat_model_stream` events by metadata:
```python
node = event.get("metadata", {}).get("langgraph_node", "")
if node == "agent":
    # stream this token
```
This ensures only tokens from the main ReAct node reach the client. The authoritative final response is also cross-checked against `final_state["messages"]` from the `on_chain_end` event.

### 17. Subprocess Python Interpreter

**Problem**: `subprocess.run(["python", code_file])` resolves `python` from the system PATH on Windows, not from the active virtual environment. The venv's packages (seaborn, pandas, plotly) are invisible to the system Python, causing every chart generation attempt to fail with `ModuleNotFoundError`.

**Fix**: `subprocess.run([sys.executable, code_file])` — `sys.executable` is the exact Python binary running the FastAPI process, guaranteed to have all venv packages.

### 18. LangGraph Recursion Limit

The default LangGraph recursion limit is 25 graph steps. A single code-retry sequence (agent → tools → agent → tools → agent) plus the fixed overhead nodes (load_memory, classify_query, citation_builder, memory_updater, response_formatter) easily consumes 25 steps under adversarial inputs. Raised to 50 via `config={"recursion_limit": 50}` passed to both `ainvoke` and `astream_events`.

### 19. Artifact Streaming Reliability

The `done` SSE event was built from `final_state.get("artifact_files", [])`. If `on_chain_end` fired before `response_formatter_node` updated the state (or if the state object was not fully propagated), `artifact_files` was empty and Streamlit rendered no images.

**Fix**: Artifact filenames are now collected eagerly during the event loop by scanning every `on_tool_end` output for `ARTIFACTS_SAVED:` markers. These are merged with `final_state.get("artifact_files", [])`. The `done` event now reliably includes filenames regardless of state capture timing.

---

## Shortcuts and What I'd Do With More Time

1. **Auth**: The current user identity uses SHA-256 as a password-free convenience. Production would need OAuth or at least a PIN.

2. ~~**Streaming**~~: **DONE** — `POST /chat/stream` SSE endpoint with Streamlit live token streaming.

3. **Evaluation harness**: I'd add a golden-set evaluator that runs 20 known Q&A pairs and checks citation accuracy and answer quality.

4. **Cross-encoder re-ranking**: Hybrid search (BM25 + pgvector) greatly improves recall. Adding a cross-encoder re-ranker (e.g. `ms-marco-MiniLM-L-6-v2`) as a final precision step would be the next upgrade.

5. **Async code execution**: `execute_python` uses `loop.run_in_executor` for the subprocess. A proper implementation would run code in an isolated container (Dagger, Firecracker) for stronger sandboxing.

6. **Index refresh**: The indexer runs once on startup if empty. A proper system would watch for file changes and re-index incrementally.
