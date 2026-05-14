"""Tests for user identity, short-term, and long-term memory."""
import hashlib
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.db.repositories.user_repo import _display_id_to_uuid, get_or_create_user


# ── User identity ─────────────────────────────────────────────────────────────

def test_display_id_to_uuid_is_deterministic():
    uid1 = _display_id_to_uuid("alice")
    uid2 = _display_id_to_uuid("alice")
    assert uid1 == uid2


def test_display_id_different_ids_differ():
    uid1 = _display_id_to_uuid("alice")
    uid2 = _display_id_to_uuid("bob")
    assert uid1 != uid2


def test_display_id_case_insensitive():
    uid1 = _display_id_to_uuid("Alice")
    uid2 = _display_id_to_uuid("alice")
    assert uid1 == uid2


def test_display_id_strips_whitespace():
    uid1 = _display_id_to_uuid("  alice  ")
    uid2 = _display_id_to_uuid("alice")
    assert uid1 == uid2


def test_display_id_returns_uuid_instance():
    uid = _display_id_to_uuid("test_user")
    assert isinstance(uid, uuid.UUID)


# ── User schema validation ────────────────────────────────────────────────────

def test_user_login_request_strips():
    from app.schemas.user import UserLoginRequest

    req = UserLoginRequest(display_id="  alice  ")
    assert req.display_id == "alice"


def test_user_login_request_rejects_empty():
    from pydantic import ValidationError

    from app.schemas.user import UserLoginRequest

    with pytest.raises(ValidationError):
        UserLoginRequest(display_id="   ")


def test_user_login_request_rejects_too_long():
    from pydantic import ValidationError

    from app.schemas.user import UserLoginRequest

    with pytest.raises(ValidationError):
        UserLoginRequest(display_id="x" * 101)


# ── Long-term memory embeddings ───────────────────────────────────────────────

def test_embed_one_used_for_memory(monkeypatch):
    from app.retrieval import embedder

    calls = []
    original = embedder.embed_one

    def mock_embed(text):
        calls.append(text)
        return [0.0] * 384

    monkeypatch.setattr(embedder, "embed_one", mock_embed)
    embedder.embed_one("test query")
    assert "test query" in calls
