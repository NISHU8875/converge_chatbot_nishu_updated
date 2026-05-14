# Census Q&A Chatbot

A production-grade agentic chatbot for Indian Census 2011 data (Karnataka, Odisha, Madhya Pradesh).

## Quick Start

### Prerequisites
- Docker + Docker Compose
- OpenAI API key

### Run

```bash
# 1. Clone and enter the repo
git clone <repo-url>
cd converge-census-chatbot

# 2. Set your API key
cp .env.example .env
echo "OPENAI_API_KEY=sk-..." >> .env

# 3. Start everything
docker compose up --build
```

- **Chatbot UI**: http://localhost:8501
- **API docs**: http://localhost:8000/docs
- **Health check**: http://localhost:8000/health

On first run, the app automatically indexes all census documents into PostgreSQL (~2–3 min).
If the embedding model was changed (384-dim → 1536-dim), `document_chunks` is automatically
truncated and rebuilt — no manual intervention needed.
To force a full re-index after chunker changes, set `FORCE_REINDEX=true` in `.env` for one restart,
then set it back to `false`.

### Local Development (without Docker)

```bash
# Install dependencies
pip install -r requirements.txt

# Set env vars
cp .env.example .env
# Edit .env: set OPENAI_API_KEY and DATABASE_URL

# Start API
uvicorn app.main:app --reload

# Start frontend (separate terminal)
streamlit run frontend/streamlit_app.py
```

### Running Tests

```bash
pip install -r requirements.txt
pytest tests/ -v
```

---

## Usage

1. Open http://localhost:8501
2. Enter a User ID (any string — your chat history persists under this ID)
3. Ask questions about the census data

### Example Questions

| Type | Example |
|------|---------|
| Lookup | "What was the literacy rate in Karnataka in 2011?" |
| Lookup | "Which district in Karnataka had the lowest sex ratio?" |
| Lookup | "What is the sex ratio in Yadgir district?" |
| Summary | "Summarize the key findings for Odisha" |
| Artifact | "Show a bar chart comparing population of all 3 states" |
| Artifact | "Build a heatmap of literacy and sex ratio for Karnataka districts" |
| Artifact | "Show a grouped bar chart comparing literacy and urban % across states" |
| Quick calc | "What percentage of Karnataka's population is urban?" |
| Unanswerable | "What is the GDP of Karnataka?" (graceful refusal) |

### Features

- **Streaming UI**: Tool calls appear live ("🔧 Calling census_search…"), response tokens stream character-by-character; images render inline (not as links)
- **Citations**: Every claim traced to source + section + snippet with confidence indicator (🟢/🟡/🔴)
- **Hybrid RAG**: Semantic (pgvector 1536-dim) + BM25 keyword search, fused via RRF — catches both semantic and proper-noun lookups; image alt-text stripped from index
- **Query classification**: GPT-4o-mini classifies lookup/summary/artifact upfront; agent gets a clear strategy
- **Code execution**: seaborn/matplotlib/plotly charts saved as PNG; uses venv Python (`sys.executable`) to avoid missing-library errors on Windows
- **Working memory**: `write_data_file` bridges retrieval→code; `write_note` records intermediate reasoning
- **Two-tier memory**: Short-term (per session) + Long-term (cross-session, semantic search)
- **Tool trace**: Expand the "Tool Trace" panel to see which tools fired and what they returned
- **Error resilience**: Agent errors show a clear error bubble alongside the original question — no lost context

---

## Architecture

```
Streamlit UI (streaming SSE consumer)
    ↓  POST /chat/stream
FastAPI → LangGraph ReAct graph
    ├── load_memory → classify_query → agent
    │                      ↓
    │   Tools: census_search (hybrid BM25+pgvector)
    │           execute_python (seaborn/plotly/matplotlib)
    │           python_repl (pre-built LangChain, quick calcs)
    │           list_templates | read_template
    │           write_data_file | write_note
    │           recall_memory | save_memory
    │                      ↓
    └── citation_builder → memory_updater → response_formatter
                 ↓
    PostgreSQL + pgvector (Render)
    ├─ document_chunks     (RAG index, 1536-dim embeddings)
    ├─ users               (deterministic UUID identity)
    ├─ sessions            (short-term memory)
    ├─ messages            (conversation history + citations JSONB)
    └─ long_term_memory    (cross-session facts, 1536-dim embeddings)

working_memory/{session_id}/
    ├── notes.md            ← agent intermediate reasoning
    ├── code_{ts}.py        ← generated code
    ├── trace.jsonl         ← tool execution audit log
    └── data_{ts}.csv/json  ← data bridge for code execution

artifacts/{session_id}/
    └── *.png / *.md        ← generated charts and tables
```

See [DESIGN.md](DESIGN.md) for the full architecture rationale.
See [FAILURE_ANALYSIS.md](FAILURE_ANALYSIS.md) for 7 documented failure cases and fixes.
See [chatbot.md](chatbot.md) for full implementation details.

---

## Project Structure

```
converge-census-chatbot/
├── app/
│   ├── agents/
│   │   ├── graph.py                  # LangGraph topology
│   │   ├── state.py                  # AgentState TypedDict
│   │   └── nodes/
│   │       ├── agent.py              # ReAct node (9 tools)
│   │       ├── classify_query.py     # NEW: upfront query classification
│   │       ├── load_memory.py        # Long-term memory injection
│   │       ├── citation_builder.py   # [SOURCE:...] marker extraction
│   │       ├── memory_updater.py     # GPT-4o-mini fact extraction
│   │       └── response_formatter.py # Artifact collection
│   ├── api/
│   │   ├── chat.py                   # POST /chat + POST /chat/stream (SSE)
│   │   ├── users.py
│   │   ├── sessions.py
│   │   └── health.py
│   ├── db/
│   │   ├── models.py                 # Vector(1536) for both embedding columns
│   │   ├── connection.py
│   │   └── repositories/
│   │       └── memory_repo.py        # hybrid_search_chunks (BM25+pgvector RRF)
│   ├── retrieval/
│   │   ├── chunker.py                # Table-aware markdown splitter
│   │   ├── embedder.py               # OpenAI text-embedding-3-small
│   │   └── indexer.py
│   ├── tools/
│   │   ├── census_search.py          # Hybrid search tool
│   │   ├── code_runner.py            # Subprocess executor (seaborn/plotly preamble)
│   │   ├── memory_tools.py           # recall/save/write_data_file/write_note
│   │   └── template_reader.py        # list_templates + read_template
│   ├── config.py                     # embedding_model, embedding_dims, rag_top_k=10
│   └── main.py                       # Startup migration (auto-truncate on dim mismatch)
├── frontend/
│   └── streamlit_app.py              # Streaming SSE consumer, live tool display
├── artifact_templates/
│   ├── bar_chart.md
│   ├── line_chart.md
│   ├── comparison_table.md
│   ├── district_summary.md
│   ├── seaborn_heatmap.md            # NEW
│   ├── grouped_bar.md                # NEW
│   └── horizontal_bar.md             # NEW
├── data/census/
├── artifacts/
├── working_memory/
└── tests/
```
