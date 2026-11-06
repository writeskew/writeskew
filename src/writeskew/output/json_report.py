"""`writeskew-findings.json` (S1-D-02, FR-23): the ScanReport as JSON, in `<app>/.writeskew/`.

The driver container writes it (it sees that folder at /writeskew/out) and the host reads it
back, so both halves of `writeskew scan` go through these two functions.
"""

from __future__ import annotations

from pathlib import Path

from writeskew.core.models import ScanReport

FINDINGS_FILE = "writeskew-findings.json"


def write(report: ScanReport, out_dir: Path) -> Path:
    """Write the report as indented UTF-8 JSON and return its path."""
    path = Path(out_dir) / FINDINGS_FILE
    path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path


def read(out_dir: Path) -> ScanReport:
    return ScanReport.model_validate_json((Path(out_dir) / FINDINGS_FILE).read_text("utf-8"))
