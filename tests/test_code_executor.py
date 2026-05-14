"""Tests for the Python code execution tool."""
import os
import time
from pathlib import Path

import pytest

from app.tools.code_runner import _run_code


@pytest.fixture(autouse=True)
def tmp_dirs(tmp_path, monkeypatch):
    """Redirect working_memory and artifacts to temp dirs."""
    from app import config as cfg

    monkeypatch.setattr(cfg.settings, "working_memory_dir", tmp_path / "working_memory")
    monkeypatch.setattr(cfg.settings, "artifacts_dir", tmp_path / "artifacts")
    monkeypatch.setattr(cfg.settings, "code_exec_timeout", 10)


def test_successful_execution(sample_session_id):
    result = _run_code("print('hello census')", sample_session_id, timeout=10)
    assert result["success"] is True
    assert "hello census" in result["stdout"]
    assert result["stderr"] == ""


def test_stderr_capture(sample_session_id):
    result = _run_code("import sys; sys.stderr.write('err msg')", sample_session_id, timeout=10)
    assert "err msg" in result["stderr"]


def test_syntax_error_captured(sample_session_id):
    result = _run_code("def broken(: pass", sample_session_id, timeout=10)
    assert result["success"] is False
    assert result["stderr"]


def test_timeout_exceeded(sample_session_id):
    result = _run_code("import time; time.sleep(60)", sample_session_id, timeout=2)
    assert result["success"] is False
    assert "TimeoutError" in result["stderr"]


def test_artifact_file_detected(tmp_path, sample_session_id, monkeypatch):
    from app import config as cfg

    monkeypatch.setattr(cfg.settings, "artifacts_dir", tmp_path / "artifacts")
    monkeypatch.setattr(cfg.settings, "working_memory_dir", tmp_path / "wm")

    code = (
        "import matplotlib\n"
        "matplotlib.use('Agg')\n"
        "import matplotlib.pyplot as plt\n"
        "import os\n"
        "fig, ax = plt.subplots()\n"
        "ax.bar(['a'], [1])\n"
        "out = os.path.join(_ARTIFACT_DIR, 'test_chart.png')\n"
        "plt.savefig(out)\n"
        "plt.close()\n"
    )
    result = _run_code(code, sample_session_id, timeout=15)
    assert result["success"] is True
    assert "test_chart.png" in result["artifact_files"]


def test_code_written_to_disk(sample_session_id):
    from app.config import settings

    _run_code("x = 1", sample_session_id, timeout=10)
    session_dir = settings.working_memory_dir / sample_session_id
    py_files = list(session_dir.glob("code_*.py"))
    assert len(py_files) >= 1


def test_trace_jsonl_written(sample_session_id):
    from app.config import settings

    _run_code("print('trace test')", sample_session_id, timeout=10)
    trace_file = settings.working_memory_dir / sample_session_id / "trace.jsonl"
    assert trace_file.exists()
    import json

    with trace_file.open() as f:
        entry = json.loads(f.readline())
    assert entry["success"] is True
