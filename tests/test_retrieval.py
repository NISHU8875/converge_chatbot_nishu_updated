"""Tests for the markdown chunker and embedder."""
import pytest

from app.retrieval.chunker import Chunk, chunk_markdown
from app.retrieval.embedder import embed, embed_one


# ── Chunker Tests ─────────────────────────────────────────────────────────────

def test_chunk_produces_output():
    md = "# State Overview\n\nSome text here.\n\n## District Data\n\nMore data."
    chunks = chunk_markdown("TestState", md)
    assert len(chunks) >= 1
    assert all(isinstance(c, Chunk) for c in chunks)


def test_chunk_section_hierarchy():
    md = "# Chapter 1\n\nIntro.\n\n## Section A\n\nDetail here."
    chunks = chunk_markdown("Test", md)
    sections = [c.section for c in chunks]
    assert any("Chapter 1 > Section A" in s for s in sections)


def test_chunk_source_file_set():
    md = "# Heading\n\nContent"
    chunks = chunk_markdown("Karnataka", md)
    assert all(c.source_file == "Karnataka" for c in chunks)


def test_large_section_is_split():
    # Generate text larger than MAX_CHUNK_CHARS (2000)
    large_text = "word " * 1000
    md = f"## Big Section\n\n{large_text}"
    chunks = chunk_markdown("Source", md)
    assert len(chunks) > 1


def test_chunk_index_is_sequential():
    md = "# A\n\nText.\n\n## B\n\nMore text.\n\n### C\n\nEven more."
    chunks = chunk_markdown("S", md)
    indices = [c.chunk_index for c in chunks]
    assert indices == list(range(len(indices)))


def test_empty_content_returns_no_chunks():
    chunks = chunk_markdown("Empty", "")
    assert chunks == []


# ── Embedder Tests ────────────────────────────────────────────────────────────

def test_embed_one_returns_correct_dimension():
    vec = embed_one("What is the literacy rate in Karnataka?")
    assert isinstance(vec, list)
    assert len(vec) == 384


def test_embed_batch_length_matches():
    texts = ["hello", "world", "census"]
    vecs = embed(texts)
    assert len(vecs) == 3
    assert all(len(v) == 384 for v in vecs)


def test_different_texts_produce_different_embeddings():
    v1 = embed_one("literacy rate Karnataka")
    v2 = embed_one("population growth Odisha")
    assert v1 != v2


def test_same_text_produces_same_embedding():
    text = "sex ratio in MP 2011"
    v1 = embed_one(text)
    v2 = embed_one(text)
    assert v1 == v2
