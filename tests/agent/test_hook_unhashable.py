"""Minimal reproduction test for issue #197: unhashable ORM models in the SQL hook."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import Integer, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from writeskew.agent import hook


class _Base(DeclarativeBase):
    pass


class _UnhashableOrder(_Base):
    """ORM model defining __eq__ without __hash__ (so Python sets __hash__ = None)."""

    __tablename__ = "unhashable_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64))

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, _UnhashableOrder):
            return False
        return self.id == other.id


def test_hook_records_insert_and_update_on_unhashable_orm_models(
    tmp_path: Path, monkeypatch: Any, capsys: Any
) -> None:
    """Issue #197: unhashable ORM instances must never drop INSERT/UPDATE trace events."""
    trace_dir = tmp_path / "trace"
    app_root = Path(__file__).resolve().parents[2]
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))
    monkeypatch.setenv("WRITESKEW_APP_ROOT", str(app_root))

    engine = create_engine("sqlite:///:memory:")
    _Base.metadata.create_all(engine)

    hook.uninstall()
    hook.install()
    try:
        with Session(engine) as session:
            item = _UnhashableOrder(id=1, code="initial")
            session.add(item)
            session.commit()

            item.code = "updated"
            session.commit()
    finally:
        hook.uninstall()
        engine.dispose()

    stderr = capsys.readouterr().err
    assert "unhashable type" not in stderr

    files = list(trace_dir.glob("*.jsonl"))
    assert files, "expected trace jsonl output"
    events = [
        json.loads(line) for f in files for line in f.read_text().splitlines() if line.strip()
    ]
    kinds = [ev["kind"] for ev in events]
    assert "insert" in kinds, f"INSERT event was dropped! events={events}"
    assert "update" in kinds, f"UPDATE event was dropped! events={events}"
