"""Tool: execute Python code in a sandboxed subprocess."""
from __future__ import annotations

import json
import logging
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from langchain_core.tools import tool

from app.config import settings

logger = logging.getLogger(__name__)


def _run_code(code: str, session_id: str, timeout: int) -> dict:
    """Write code to disk, execute in subprocess, return result dict."""
    session_dir = settings.working_memory_dir / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    artifact_dir = settings.artifacts_dir / session_id
    artifact_dir.mkdir(parents=True, exist_ok=True)

    ts = int(time.time() * 1000)
    code_file = session_dir / f"code_{ts}.py"

    # Inject common imports and artifact output dir so agent code saves files there
    preamble = (
        f"import os, sys\n"
        f"os.makedirs(r'{artifact_dir}', exist_ok=True)\n"
        f"_ARTIFACT_DIR = r'{artifact_dir}'\n"
        f"import matplotlib\nmatplotlib.use('Agg')\n"
        f"import matplotlib.pyplot as plt\n"
        f"import numpy as np\n"
        f"import pandas as pd\n"
        f"import seaborn as sns\n"
        f"sns.set_theme(style='whitegrid', palette='muted')\n"
        f"try:\n"
        f"    import plotly.express as px\n"
        f"    import plotly.io as pio\n"
        f"    pio.kaleido.scope.default_format = 'png'\n"
        f"except ImportError:\n"
        f"    pass\n"
    )
    full_code = preamble + "\n" + code
    code_file.write_text(full_code, encoding="utf-8")

    before_files = set(artifact_dir.iterdir()) if artifact_dir.exists() else set()

    try:
        proc = subprocess.run(
            [sys.executable, str(code_file)],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        stdout = proc.stdout
        stderr = proc.stderr
        success = proc.returncode == 0
    except subprocess.TimeoutExpired:
        stdout = ""
        stderr = f"TimeoutError: code execution exceeded {timeout}s"
        success = False

    after_files = set(artifact_dir.iterdir()) if artifact_dir.exists() else set()
    new_files = [f.name for f in (after_files - before_files)]

    # Log trace
    trace_file = session_dir / "trace.jsonl"
    with trace_file.open("a", encoding="utf-8") as tf:
        tf.write(
            json.dumps(
                {
                    "ts": ts,
                    "code_file": str(code_file),
                    "success": success,
                    "stdout": stdout[:2000],
                    "stderr": stderr[:2000],
                    "artifacts": new_files,
                }
            )
            + "\n"
        )

    return {
        "success": success,
        "stdout": stdout,
        "stderr": stderr,
        "artifact_files": new_files,
        "code": code,
    }


def _format_result(result: dict) -> str:
    output_parts = []
    if result["stdout"]:
        output_parts.append(f"STDOUT:\n{result['stdout']}")
    if result["stderr"]:
        output_parts.append(f"STDERR:\n{result['stderr']}")
    if result["artifact_files"]:
        output_parts.append(f"ARTIFACTS_SAVED: {', '.join(result['artifact_files'])}")
    if not output_parts:
        output_parts.append("(no output)")
    status = "SUCCESS" if result["success"] else "ERROR"
    return f"[{status}]\n" + "\n".join(output_parts)


@tool
async def execute_python(code: str, session_id: str) -> str:
    """Execute Python code and return the output.
    Use this to perform computations or generate charts/tables.
    Charts should be saved as PNG files to _ARTIFACT_DIR (pre-defined in scope).
    Tables can be printed as markdown using the tabulate library.

    Args:
        code: Valid Python code to execute.
        session_id: Current session ID (used for artifact storage).
    """
    import asyncio
    import functools

    timeout = settings.code_exec_timeout
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None, functools.partial(_run_code, code, session_id, timeout)
    )
    return _format_result(result)
