"""`writeskew-findings.json` (S1-D-02, FR-23): the ScanReport, written once, read back as is."""

from __future__ import annotations

from pathlib import Path

from writeskew.core.models import AppInfo, ScanReport
from writeskew.output.json_report import FINDINGS_FILE, read, write

FIXTURE = Path(__file__).parent / "fixtures" / "scan_report_bookshop.json"
REPORT = ScanReport.model_validate_json(FIXTURE.read_text(encoding="utf-8"))


def test_the_report_is_written_as_indented_json_in_the_out_folder(tmp_path: Path) -> None:
    path = write(REPORT, tmp_path)
    assert path == tmp_path / FINDINGS_FILE == tmp_path / "writeskew-findings.json"
    assert path.read_text(encoding="utf-8") == REPORT.model_dump_json(indent=2) + "\n"


def test_what_is_written_reads_back_unchanged(tmp_path: Path) -> None:
    write(REPORT, tmp_path)
    assert read(tmp_path) == REPORT


def test_the_file_is_utf8_whatever_the_host_locale(tmp_path: Path) -> None:
    report = REPORT.model_copy(update={"app": AppInfo(name="bücher", stack="FastAPI")})
    raw = write(report, tmp_path).read_bytes()
    assert ScanReport.model_validate_json(raw.decode("utf-8")).app.name == "bücher"
