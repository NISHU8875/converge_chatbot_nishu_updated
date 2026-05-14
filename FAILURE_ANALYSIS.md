# Failure Analysis

Seven documented failures — root cause + fix for each.
**All failures resolved as of Phase 3.**

---

## Failure 1: Cross-table Arithmetic Questions

**Input**: "What is the combined population of all three states?"

**What happens**: The agent retrieves population figures from three separate chunks. GPT-4o may compute the sum inline in text rather than writing code. If it writes code, the code must reproduce the three figures from retrieval — but the code has no direct access to the retrieved data, so it hard-codes numbers from the context window.

**Root cause**: There was no "pass data to code" bridge. The agent sees numbers in the LLM context but the Python subprocess runs in isolation. If the LLM's in-context arithmetic is correct, the answer is fine. But for complex multi-step computations, the lack of a shared data layer between retrieval and code execution is a gap.

**Fix**: Added `write_data_file` tool that serializes retrieved chunks into a temporary CSV/JSON file under `working_memory/{session_id}/`. The code executor can then read this file via `pd.read_csv()` or `json.load()`. This creates a clean data handoff: retrieval writes → code reads.

**STATUS: FIXED** — `write_data_file` tool added. System prompt Rule 10 instructs agent to use it before execute_python.

---

## Failure 2: Tables That Span Multiple Chunks

**Input**: "Which of the 30 Karnataka districts has the lowest sex ratio?"

**What happens**: The sex ratio comparison table for all 30 districts is large enough to be split across multiple chunks during indexing. The `census_search` tool returns only the top-k chunks by cosine similarity, which may not include all 30 districts. The agent answers based on the partial data it sees, potentially returning the wrong district.

**Root cause**: The markdown chunker split large sections at 2000 characters. A 30-row comparison table exceeds this. Worse, `_TABLE_ROW_RE` was defined in the original chunker but never used — tables were treated identically to plain text and split mid-row at character boundaries.

**Fix**: Table-aware chunking now collects contiguous `|`-prefixed lines into table blocks and keeps them intact up to `MAX_TABLE_CHARS = 6000`. Oversized tables are split only at row boundaries (every 40 rows), never mid-row. The `document_chunks` table is automatically truncated and rebuilt on startup when the embedding dimension changes.

**STATUS: FIXED** — Table-aware chunker deployed. Re-index runs automatically on startup.

---

## Failure 3: Code Execution Writes to Wrong Path

**Input**: "Show me a bar chart of literacy rates" (when run outside Docker, with relative paths)

**What happens**: The code executor injects `_ARTIFACT_DIR` as an absolute path. But if `ARTIFACTS_DIR` is set to a relative path (`./artifacts`) in `.env`, `Path("./artifacts")` resolves relative to the Python working directory — which may differ between the FastAPI process and the subprocess.

**Root cause**: `settings.artifacts_dir` was a `Path` object initialized from the environment variable without calling `.resolve()`.

**Fix**: `config.py` calls `.resolve()` on all path settings at construction time via `@field_validator`. The Docker Compose setup already uses absolute paths (`/app/artifacts`), so this only affects local dev.

**STATUS: FIXED** — `config.py` resolves all paths at startup.

---

## Failure 4: Specific District Name Not Retrieved (NEW)

**Input**: "What is the sex ratio in Yadgir district?"

**What happens**: "Yadgir" is a specific proper noun. Dense (vector) retrieval may not rank the correct chunk first if the embedding model's representation of "Yadgir" is imprecise (general-English models underfit Indian administrative vocabulary).

**Root cause**: The original RAG used pure cosine similarity with `all-MiniLM-L6-v2` (384-dim, general English). Proper-noun lookups are better handled by exact keyword matching.

**Fix**: Hybrid search using PostgreSQL `ts_vector` full-text search (BM25) + pgvector cosine, fused via Reciprocal Rank Fusion (RRF). The keyword path catches "Yadgir" directly from the index. The embedding was also upgraded to `text-embedding-3-small` (1536-dim) which produces better representations for domain-specific vocabulary.

**STATUS: FIXED** — Hybrid search deployed in `hybrid_search_chunks()` in `memory_repo.py`.

---

## Failure 5: Memory Extraction JSON Appearing in Agent Response

**Input**: Any question (symptom appears on every response)

**What happens**: The agent's reply ends with raw JSON like `[{"fact":"User is focused on Madhya Pradesh tribal demographics","type":"domain_fact"},{"fact":"User often asks comparative questions","type":"query_pattern"}]`. This is the output of the `memory_updater_node`'s GPT-4o-mini call — not part of the agent's answer.

**Root cause**: The streaming endpoint collected `on_chat_model_stream` events from **all** LLM calls in the graph, not just the main agent node. `memory_updater_node` calls GPT-4o-mini internally via `llm.ainvoke()`. LangGraph's event stream emits `on_chat_model_stream` events for this call too. The streaming consumer appended those tokens to `full_response`, which then appeared in the UI.

**Fix**: Filter `on_chat_model_stream` by `event["metadata"]["langgraph_node"] == "agent"` — only tokens from the main ReAct agent node are streamed to the client. Additionally, the final authoritative response is now extracted from `final_state["messages"]` (the `on_chain_end` graph output) rather than from the accumulated streamed tokens.

**STATUS: FIXED** — `app/api/chat.py` streaming loop now filters by `langgraph_node`.

---

## Failure 6: Image Alt-text Chunks Flood the Retrieval Index

**Input**: "What was the literacy rate in Madhya Pradesh in 2011?" (or any factual query)

**What happens**: The top 10 retrieved chunks are all image/graph descriptions ("Line graph showing literacy rates for males, females, and the gender gap in urban Madhya Pradesh from 1981 to 2011..."). The actual data paragraph ("The effective literacy rate in Madhya Pradesh is 69.3%") and data tables are never returned. The agent either hallucinates or gives a vague answer about map color codes.

**Root cause**: The census markdown files duplicate every image's alt-text as a standalone plain-text paragraph immediately after the image tag:
```
![Map of Madhya Pradesh showing...](img.jpg)
                                             ← blank line
Map of Madhya Pradesh showing...             ← identical plain-text duplicate
```
The chunker treated these as ordinary text chunks and indexed them. Because they contain topic-relevant keywords ("literacy rate", "Madhya Pradesh", "2011") from every section, they match almost every query via both BM25 and vector search — outranking the actual numeric data which is more sparse.

**Fix**: `chunk_markdown()` now:
1. Pre-scans the document to collect all image alt-text strings via `_collect_alt_texts()` using `_IMG_ALT_RE`.
2. Skips lines matching `_IMG_TAG_RE` (the `![...]()` markdown image tags).
3. Skips any plain-text line whose stripped content exactly matches a collected alt-text.

A `FORCE_REINDEX=true` env var was added to trigger a one-time `TRUNCATE TABLE document_chunks` on startup so the clean chunks replace the polluted ones.

**STATUS: FIXED** — `app/retrieval/chunker.py` strips image alt-text; `FORCE_REINDEX` flag rebuilds the index.

---

## Failure 7: Code Execution Fails with "Module Not Found" on Windows

**Input**: "Show a bar chart of literacy rates by gender in Madhya Pradesh"

**What happens**: `execute_python` returns `[ERROR] STDERR: ModuleNotFoundError: No module named 'seaborn'` (or `pandas`, `matplotlib`). The agent retries multiple times, eventually hitting the recursion limit, and the user sees either a text fallback or an agent error.

**Root cause**: The subprocess was launched with `["python", str(code_file)]`. On Windows, `python` in PATH resolves to the system-level Python installation, not the active virtual environment. The venv has `seaborn`, `pandas`, `matplotlib`, etc. installed — but they are invisible to the system Python.

**Fix**: Changed to `[sys.executable, str(code_file)]`. `sys.executable` is the exact Python binary running the FastAPI process (the venv Python), so all installed packages are accessible.

**STATUS: FIXED** — `app/tools/code_runner.py` uses `sys.executable`.
