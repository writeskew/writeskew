"""Single-file HTML report (S2-D-01, FR-23): renders ``report.html.j2`` from a ``ScanReport``."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from writeskew.core.models import ScanReport

REPORT_FILE = "writeskew-report.html"
_TEMPLATES_DIR = Path(__file__).resolve().parent / "report" / "templates"


def render(report: ScanReport) -> str:
    """Render the single-file HTML report for ``report``."""
    env = Environment(
        loader=FileSystemLoader(_TEMPLATES_DIR),
        autoescape=True,
        undefined=StrictUndefined,
    )
    return env.get_template("report.html.j2").render(report=report)


def write(report: ScanReport, out_dir: Path) -> Path:
    """Write the HTML report to ``<out_dir>/writeskew-report.html`` and return its path."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    path = out_path / REPORT_FILE
    path.write_text(render(report), encoding="utf-8")
    return path
