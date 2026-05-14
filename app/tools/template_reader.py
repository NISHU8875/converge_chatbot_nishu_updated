"""Tool: read declarative artifact templates and list available ones."""
from __future__ import annotations

import logging

from langchain_core.tools import tool

from app.config import settings

logger = logging.getLogger(__name__)


@tool
def list_templates() -> str:
    """List all available artifact templates with a one-line description each.

    Call this FIRST when the user asks for any chart, table, or visual output,
    so you can choose the best template before calling read_template.
    """
    templates_dir = settings.templates_dir
    result: list[str] = []
    for path in sorted(templates_dir.glob("*.md")):
        name = path.stem
        try:
            first_line = path.read_text(encoding="utf-8").split("\n")[0].lstrip("#").strip()
        except Exception:
            first_line = ""
        result.append(f"- {name}: {first_line}")
    return "\n".join(result) if result else "No templates found."


@tool
def read_template(template_name: str) -> str:
    """Read an artifact template that describes how to produce a specific output.

    Call list_templates first to discover available templates, then call this
    with the chosen template name BEFORE generating code for charts or tables.

    Args:
        template_name: Template stem name, e.g. 'bar_chart', 'seaborn_heatmap'.
    """
    name = template_name.strip().lower().replace(" ", "_").replace("-", "_")
    path = settings.templates_dir / f"{name}.md"
    if not path.exists():
        available = [p.stem for p in sorted(settings.templates_dir.glob("*.md"))]
        return (
            f"Template '{template_name}' not found. "
            f"Available: {', '.join(available)}. "
            "Call list_templates() to see descriptions."
        )
    return path.read_text(encoding="utf-8")
