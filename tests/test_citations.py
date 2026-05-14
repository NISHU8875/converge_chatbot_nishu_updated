"""Tests for citation extraction and deduplication."""
import pytest

from app.agents.nodes.citation_builder import _extract_citations
from app.schemas.tool_results import ChunkResult


def _make_tool_output(source, section, chunk_id, score, text):
    return (
        f"[SOURCE: {source} | SECTION: {section} | CHUNK_ID: {chunk_id} | SCORE: {score}]\n"
        f"{text}\n"
    )


def test_extract_single_citation():
    output = _make_tool_output(
        "Karnataka", "Chapter 3 > Literacy", "abc-123", "0.92",
        "The literacy rate was 75.36% in 2011."
    )
    citations = _extract_citations(output)
    assert len(citations) == 1
    assert citations[0]["source_file"] == "Karnataka"
    assert citations[0]["chunk_id"] == "abc-123"
    assert abs(citations[0]["relevance_score"] - 0.92) < 0.001


def test_extract_multiple_citations():
    out1 = _make_tool_output("Karnataka", "Ch3", "id-1", "0.9", "Literacy 75%")
    out2 = _make_tool_output("Odisha", "Ch3", "id-2", "0.8", "Literacy 72%")
    combined = out1 + "---\n" + out2
    citations = _extract_citations(combined)
    assert len(citations) == 2


def test_no_source_markers_returns_empty():
    output = "No markers here, just plain text."
    citations = _extract_citations(output)
    assert citations == []


def test_snippet_truncated_to_300():
    long_text = "A" * 500
    output = _make_tool_output("MP", "Ch1", "long-id", "0.7", long_text)
    citations = _extract_citations(output)
    assert len(citations[0]["snippet"]) <= 300


def test_chunk_result_to_citation():
    chunk = ChunkResult(
        chunk_id="c1",
        source_file="Odisha",
        section="Population",
        chunk_text="Total population is 4.19 crore.",
        score=0.85,
    )
    cit = chunk.to_citation()
    assert cit.chunk_id == "c1"
    assert cit.source_file == "Odisha"
    assert cit.relevance_score == 0.85
    assert len(cit.snippet) <= 300
