"""Tests for LangGraph tool implementations."""
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.tools.template_reader import read_template


# ── Template Reader ───────────────────────────────────────────────────────────

def test_read_template_returns_content(tmp_path, monkeypatch):
    from app import config as cfg

    monkeypatch.setattr(cfg.settings, "templates_dir", tmp_path)
    (tmp_path / "bar_chart.md").write_text("# Bar Chart\nUse matplotlib.")

    result = read_template.invoke({"template_name": "bar_chart"})
    assert "Bar Chart" in result
    assert "matplotlib" in result


def test_read_template_unknown_returns_error():
    result = read_template.invoke({"template_name": "unknown_type"})
    assert "Unknown template" in result


def test_read_template_missing_file(tmp_path, monkeypatch):
    from app import config as cfg

    monkeypatch.setattr(cfg.settings, "templates_dir", tmp_path)
    result = read_template.invoke({"template_name": "bar_chart"})
    assert "not found" in result.lower()


def test_read_template_normalises_name(tmp_path, monkeypatch):
    from app import config as cfg

    monkeypatch.setattr(cfg.settings, "templates_dir", tmp_path)
    (tmp_path / "bar_chart.md").write_text("content")

    result = read_template.invoke({"template_name": "bar-chart"})
    assert "content" in result


# ── Census Search (mocked DB) ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_census_search_returns_formatted_output(monkeypatch):
    from app.db.repositories import memory_repo
    from app.retrieval import embedder

    monkeypatch.setattr(embedder, "embed_one", lambda t: [0.1] * 384)

    async def mock_search(db, emb, top_k=5, source_filter=None):
        return [
            {
                "id": "chunk-1",
                "source_file": "Karnataka",
                "section": "Chapter 3 > Literacy",
                "chunk_text": "Literacy rate is 75.36%",
                "chunk_index": 0,
                "score": 0.92,
            }
        ]

    monkeypatch.setattr(memory_repo, "search_document_chunks", mock_search)

    from app.tools.census_search import census_search

    result = await census_search.ainvoke({"query": "literacy rate Karnataka", "top_k": 1})
    assert "Karnataka" in result
    assert "75.36%" in result
    assert "SOURCE:" in result


@pytest.mark.asyncio
async def test_census_search_no_results(monkeypatch):
    from app.db.repositories import memory_repo
    from app.retrieval import embedder

    monkeypatch.setattr(embedder, "embed_one", lambda t: [0.0] * 384)

    async def mock_search(db, emb, top_k=5, source_filter=None):
        return []

    monkeypatch.setattr(memory_repo, "search_document_chunks", mock_search)

    from app.tools.census_search import census_search

    result = await census_search.ainvoke({"query": "nothing here", "top_k": 5})
    assert "No relevant" in result
