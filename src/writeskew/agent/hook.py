"""In-app SQL hook for writeskew.

Runs inside the target application container.
STDLIB + target app's SQLAlchemy and Starlette ONLY.
Never import from writeskew.* outside this package.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import os
import re
import sys
import threading
import time
import weakref
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

# ContextVar for X-Writeskew-Request header
_current_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "writeskew_request_id", default=None
)

# ContextVar for ORM execution call site (FR-20 / async await tracking)
_current_orm_call_site: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "writeskew_orm_call_site", default=None
)

# ContextVar for active flushing session (S3-A-03)
_current_flushing_session: contextvars.ContextVar[Any | None] = contextvars.ContextVar(
    "writeskew_flushing_session", default=None
)


class _WeakIdentityMap:
    """Weak identity-keyed map safe for unhashable ORM model instances (#197)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[int, tuple[weakref.ref[Any] | None, Any]] = {}

    def _evict(self, obj_id: int, dead_ref: weakref.ref[Any]) -> None:
        with self._lock:
            entry = self._data.get(obj_id)
            if entry is not None and entry[0] is dead_ref:
                del self._data[obj_id]

    def _make_ref(self, obj: Any, obj_id: int) -> weakref.ref[Any] | None:
        try:
            return weakref.ref(obj, lambda r: self._evict(obj_id, r))
        except TypeError:
            return None

    def get(self, obj: Any, default: Any = None) -> Any:
        obj_id = id(obj)
        with self._lock:
            entry = self._data.get(obj_id)
            if entry is None:
                return default
            ref, val = entry
            if ref is not None and ref() is not obj:
                return default
            return val

    def set(self, obj: Any, value: Any) -> None:
        obj_id = id(obj)
        ref = self._make_ref(obj, obj_id)
        with self._lock:
            self._data[obj_id] = (ref, value)

    def setdefault_dict(self, obj: Any) -> dict[str, dict[str, Any]]:
        obj_id = id(obj)
        with self._lock:
            entry = self._data.get(obj_id)
            if entry is not None:
                ref, val = entry
                if ref is None or ref() is obj:
                    return val
            d: dict[str, dict[str, Any]] = {}
            self._data[obj_id] = (self._make_ref(obj, obj_id), d)
            return d

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


# Identity maps for attribute set sites & session.add() sites (S3-A-03, #197)
_attr_sites = _WeakIdentityMap()
_add_sites = _WeakIdentityMap()

# Lock for thread-safe writing to the trace file
_trace_lock = threading.Lock()
_open_files: dict[tuple[str, int], Any] = {}

# Transaction sequence per DBAPI connection
_txn_seq: dict[int, int] = {}
_txn_lock = threading.Lock()

# Installation status
_installed = False
_orig_starlette_call: Any = None

_agent_file = Path(__file__).resolve()
_agent_dir = _agent_file.parent
_agent_dir_str = str(_agent_dir).lower()

# Cache (filename, app_root_str) -> (is_app, rel_path_str)
_frame_cache: dict[tuple[str, str], tuple[bool, str | None]] = {}

_RE_KIND = re.compile(r"^\s*([a-zA-Z]+)")
_RE_TABLES = re.compile(
    r"\b(?:FROM|INTO|UPDATE|JOIN)\s+[`\"'\[]?([a-zA-Z_][\w.]*)[`\"'\]]?",
    re.IGNORECASE,
)
_RE_FOR_UPDATE = re.compile(r"\bFOR\s+UPDATE\b", re.IGNORECASE)
_SQL_KEYWORDS = {"select", "only", "lateral", "where", "set", "values", "dual"}


def parse_sql(statement: str) -> tuple[str, list[str], bool]:
    """Extract kind, table names, and for_update flag from SQL."""
    clean = re.sub(r"--[^\n]*\n|/\*.*?\*/", " ", statement, flags=re.DOTALL).strip()
    match_kind = _RE_KIND.match(clean)
    first_word = match_kind.group(1).lower() if match_kind else ""
    kind = first_word if first_word in {"select", "insert", "update", "delete"} else "other"

    raw_tables = _RE_TABLES.findall(statement)
    tables = sorted({t.strip("`\"'[]") for t in raw_tables if t.lower() not in _SQL_KEYWORDS})
    for_update = bool(_RE_FOR_UPDATE.search(statement))
    return kind, tables, for_update


def _clean_parameters(parameters: Any) -> dict[str, Any] | list[Any] | None:
    """Normalize parameters into JSON-compatible dict or list."""
    if parameters is None:
        return None
    if isinstance(parameters, (str, bytes)):
        return None
    if isinstance(parameters, Mapping):
        try:
            return json.loads(json.dumps(dict(parameters), default=str))
        except Exception:
            return None
    if isinstance(parameters, Sequence):
        try:
            return json.loads(json.dumps(list(parameters), default=str))
        except Exception:
            return None
    return None


def _get_connection_id(conn: Any) -> int:
    """Extract unique DBAPI connection ID from SQLAlchemy connection."""
    try:
        raw_conn = getattr(conn, "connection", conn)
        dbapi_conn = getattr(raw_conn, "dbapi_connection", raw_conn)
        return id(dbapi_conn)
    except Exception:
        return id(conn)


def _inspect_frame(frame: Any, app_root: Path, app_root_str: str) -> dict[str, Any] | None:
    """Check if a frame belongs to the application and return its relative call site."""
    code = getattr(frame, "f_code", None)
    if code is None:
        return None
    filename = code.co_filename
    if not filename or filename.startswith("<"):
        return None

    fn_lower = filename.lower()
    if (
        "site-packages" in fn_lower
        or "dist-packages" in fn_lower
        or ".venv" in fn_lower
        or "/venv/" in fn_lower
        or "\\venv\\" in fn_lower
    ):
        return None
    if _agent_dir_str in fn_lower:
        return None

    cache_key = (filename, app_root_str)
    cached = _frame_cache.get(cache_key)
    if cached is not None:
        is_app, rel_path = cached
        if is_app and rel_path is not None:
            return {
                "file": rel_path,
                "line": frame.f_lineno,
                "function": code.co_name,
            }
        return None

    try:
        filepath = Path(filename).resolve()
    except Exception:
        _frame_cache[cache_key] = (False, None)
        return None

    try:
        if filepath == _agent_file or filepath.is_relative_to(_agent_dir):
            _frame_cache[cache_key] = (False, None)
            return None
    except (ValueError, AttributeError):
        pass

    parts = [p.lower() for p in filepath.parts]
    if any(p in {".venv", "venv", "site-packages", "dist-packages"} for p in parts):
        _frame_cache[cache_key] = (False, None)
        return None

    try:
        if filepath.is_relative_to(app_root):
            rel = filepath.relative_to(app_root).as_posix()
            _frame_cache[cache_key] = (True, rel)
            return {
                "file": rel,
                "line": frame.f_lineno,
                "function": code.co_name,
            }
        else:
            _frame_cache[cache_key] = (False, None)
    except (ValueError, AttributeError):
        _frame_cache[cache_key] = (False, None)

    return None


def _find_call_site(app_root: Path, start_frame: Any = None) -> dict[str, Any] | None:
    """Walk stack from inside out, returning the nearest application frame."""
    app_root_str = str(app_root)

    # 1. Walk current call stack
    if start_frame is None:
        try:
            curr = sys._getframe(2)
        except Exception:
            curr = None
    else:
        curr = start_frame

    while curr is not None:
        site = _inspect_frame(curr, app_root, app_root_str)
        if site is not None:
            return site
        curr = curr.f_back

    # 2. In greenlet (async SQLAlchemy execution), walk parent greenlet stack
    try:
        import greenlet

        gl = greenlet.getcurrent()
        parent = getattr(gl, "parent", None)
        if parent is not None:
            p_frame = getattr(parent, "gr_frame", None)
            while p_frame is not None:
                site = _inspect_frame(p_frame, app_root, app_root_str)
                if site is not None:
                    return site
                p_frame = p_frame.f_back
    except Exception:
        pass

    # 3. Check asyncio.current_task() stack
    try:
        import asyncio

        task = asyncio.current_task()
        if task is not None:
            for t_frame in reversed(task.get_stack()):
                site = _inspect_frame(t_frame, app_root, app_root_str)
                if site is not None:
                    return site
    except Exception:
        pass

    # 4. Check ORM call site recorded via do_orm_execute
    orm_site = _current_orm_call_site.get()
    if orm_site is not None:
        return orm_site

    return None


def _write_trace_line(event_data: dict[str, Any]) -> None:
    """Write an event dictionary as a JSON line to $WRITESKEW_TRACE_DIR/<pid>.jsonl."""
    trace_dir = os.environ.get("WRITESKEW_TRACE_DIR")
    if not trace_dir:
        return

    pid = os.getpid()
    key = (trace_dir, pid)
    line = json.dumps(event_data, default=str)
    with _trace_lock:
        f = _open_files.get(key)
        if f is None or f.closed:
            os.makedirs(trace_dir, exist_ok=True)
            path = Path(trace_dir) / f"{pid}.jsonl"
            f = open(path, "a", encoding="utf-8")  # noqa: SIM115
            _open_files[key] = f
        f.write(line + "\n")
        f.flush()


def _on_begin(conn: Any) -> None:
    """Track transaction sequence number on DBAPI connection begin."""
    try:
        cid = _get_connection_id(conn)
        with _txn_lock:
            _txn_seq[cid] = _txn_seq.get(cid, 0) + 1
    except Exception as err:
        sys.stderr.write(f"writeskew hook error on begin: {err}\n")


def _on_commit(conn: Any) -> None:
    """Capture transaction commit for timeline reconstruction."""
    trace_dir = os.environ.get("WRITESKEW_TRACE_DIR")
    if not trace_dir:
        return

    try:
        ts_ns = time.monotonic_ns()
        pid = os.getpid()
        req_id = _current_request_id.get()
        cid = _get_connection_id(conn)
        with _txn_lock:
            seq = _txn_seq.get(cid, 1)

        app_root_str = os.environ.get("WRITESKEW_APP_ROOT")
        app_root = Path(app_root_str).resolve() if app_root_str else Path.cwd().resolve()
        call_site = _find_call_site(app_root)

        event_data = {
            "ts_ns": ts_ns,
            "pid": pid,
            "request_id": req_id,
            "connection_id": cid,
            "txn_seq": seq,
            "kind": "other",
            "statement": "COMMIT",
            "parameters": None,
            "tables": [],
            "for_update": False,
            "call_site": call_site,
        }
        _write_trace_line(event_data)
    except Exception as err:
        sys.stderr.write(f"writeskew hook error on commit: {err}\n")


def _on_do_orm_execute(orm_execute_state: Any) -> None:
    """Capture application call site when an ORM execution begins."""
    try:
        app_root_str = os.environ.get("WRITESKEW_APP_ROOT")
        app_root = Path(app_root_str).resolve() if app_root_str else Path.cwd().resolve()
        site = _find_call_site(app_root, start_frame=sys._getframe(1))
        if site is not None:
            _current_orm_call_site.set(site)
    except Exception:
        pass


def _on_attribute_set(target: Any, value: Any, oldvalue: Any, initiator: Any) -> None:
    """Record application frame when a mapped attribute is modified (FR-20, S3-A-03)."""
    try:
        app_root_str = os.environ.get("WRITESKEW_APP_ROOT")
        app_root = Path(app_root_str).resolve() if app_root_str else Path.cwd().resolve()
        site = _find_call_site(app_root)
        if site is not None:
            key = getattr(initiator, "key", None)
            if key is not None:
                _attr_sites.setdefault_dict(target)[key] = site
    except Exception:
        pass


def _on_before_attach(session: Any, instance: Any) -> None:
    """Record application frame when session.add(instance) is called (S3-A-03)."""
    try:
        app_root_str = os.environ.get("WRITESKEW_APP_ROOT")
        app_root = Path(app_root_str).resolve() if app_root_str else Path.cwd().resolve()
        site = _find_call_site(app_root)
        if site is not None:
            _add_sites.set(instance, site)
    except Exception:
        pass


def _on_mapper_configured(mapper: Any, class_: Any) -> None:
    """Attach set listeners on all column attributes of mapped classes (S3-A-03)."""
    try:
        from sqlalchemy import event

        for prop in getattr(mapper, "column_attrs", []):
            attr = getattr(class_, prop.key, None)
            if attr is not None and not event.contains(attr, "set", _on_attribute_set):
                event.listen(attr, "set", _on_attribute_set)
    except Exception:
        pass


def _on_before_flush(session: Any, flush_context: Any, instances: Any) -> None:
    """Track the currently flushing session (S3-A-03)."""
    _current_flushing_session.set(session)


def _on_after_flush(session: Any, flush_context: Any) -> None:
    """Clear the currently flushing session (S3-A-03)."""
    _current_flushing_session.set(None)


def _before_cursor_execute(
    conn: Any,
    cursor: Any,
    statement: str,
    parameters: Any,
    context: Any,
    executemany: bool,
) -> None:
    """Capture SQL execution before cursor execute."""
    trace_dir = os.environ.get("WRITESKEW_TRACE_DIR")
    if not trace_dir:
        return

    try:
        ts_ns = time.monotonic_ns()
        pid = os.getpid()
        req_id = _current_request_id.get()
        cid = _get_connection_id(conn)
        with _txn_lock:
            seq = _txn_seq.get(cid, 1)

        kind, tables, for_update = parse_sql(statement)

        app_root_str = os.environ.get("WRITESKEW_APP_ROOT")
        app_root = Path(app_root_str).resolve() if app_root_str else Path.cwd().resolve()
        call_site = None

        flushing_sess = _current_flushing_session.get()
        if flushing_sess is not None:
            try:
                table = tables[0] if tables else ""
                if kind == "update":
                    matching_objs = [
                        obj
                        for obj in getattr(flushing_sess, "dirty", ())
                        if getattr(getattr(obj, "__table__", None), "name", "").lower()
                        == table.lower()
                    ]
                    target_obj = None
                    if len(matching_objs) == 1:
                        target_obj = matching_objs[0]
                    elif len(matching_objs) > 1:
                        param_vals = set()
                        if hasattr(context, "compiled_parameters") and context.compiled_parameters:
                            for pdict in context.compiled_parameters:
                                if isinstance(pdict, dict):
                                    param_vals.update(pdict.values())
                        for obj in matching_objs:
                            try:
                                from sqlalchemy import inspect

                                state = inspect(obj)
                                if state.identity and any(
                                    val in param_vals for val in state.identity
                                ):
                                    target_obj = obj
                                    break
                            except Exception:
                                pass
                        if target_obj is None:
                            target_obj = matching_objs[0]

                    if target_obj is not None:
                        from sqlalchemy import inspect

                        state = inspect(target_obj)
                        obj_sites = _attr_sites.get(target_obj, {})
                        for a in state.attrs:
                            if a.history.has_changes() and a.key in obj_sites:
                                call_site = obj_sites[a.key]
                                break

                elif kind == "insert":
                    matching_objs = [
                        obj
                        for obj in getattr(flushing_sess, "new", ())
                        if getattr(getattr(obj, "__table__", None), "name", "").lower()
                        == table.lower()
                    ]
                    for obj in matching_objs:
                        site = _add_sites.get(obj)
                        if site is not None:
                            call_site = site
                            break
            except Exception as err:
                sys.stderr.write(f"writeskew hook warning (call site): {err}\n")

        if call_site is None:
            call_site = _find_call_site(app_root)

        event_data = {
            "ts_ns": ts_ns,
            "pid": pid,
            "request_id": req_id,
            "connection_id": cid,
            "txn_seq": seq,
            "kind": kind,
            "statement": " ".join(statement.split()),
            "parameters": _clean_parameters(parameters),
            "tables": tables,
            "for_update": for_update,
            "call_site": call_site,
        }
        _write_trace_line(event_data)
    except Exception as err:
        sys.stderr.write(f"writeskew hook error: {err}\n")


def _extract_request_id(scope: dict[str, Any]) -> str | None:
    """Extract X-Writeskew-Request header from ASGI HTTP scope."""
    if scope.get("type") == "http":
        for k, v in scope.get("headers", []):
            if k.lower() == b"x-writeskew-request":
                try:
                    return v.decode("utf-8")
                except Exception:
                    return v.decode("latin1", errors="replace")
    return None


def _wrap_starlette() -> None:
    """Wrap Starlette.__call__ to propagate request ID and trace request start/end (S3-B-03).

    Contract note:
      Emits two trace lines per HTTP request when an X-Writeskew-Request header is present:
      - kind: "other", statement: "-- request start" before awaiting the handler.
      - kind: "other", statement: "-- request end" in the finally block after handler completion.
      Both use the request's ID and time.monotonic_ns(), enabling cross-process concurrency
      measurement without altering handler execution or responses.

    Limitation:
      Only Starlette and FastAPI applications are covered by this wrapper. For other ASGI
      or WSGI frameworks, request start/end lines are not emitted, and doctor concurrency
      checks report NOT_PROVEN (never PASS).
    """
    global _orig_starlette_call
    try:
        from starlette.applications import Starlette
    except ImportError:
        return

    if _orig_starlette_call is not None:
        return

    _orig_starlette_call = Starlette.__call__

    async def _wrapped_call(self: Any, scope: Any, receive: Any, send: Any) -> None:
        req_id = _extract_request_id(scope)
        token = _current_request_id.set(req_id)
        if req_id is not None:
            with contextlib.suppress(Exception):
                _write_trace_line(
                    {
                        "ts_ns": time.monotonic_ns(),
                        "pid": os.getpid(),
                        "request_id": req_id,
                        "connection_id": 0,
                        "txn_seq": 0,
                        "kind": "other",
                        "statement": "-- request start",
                        "parameters": None,
                        "tables": [],
                        "for_update": False,
                        "call_site": None,
                    }
                )
        try:
            await _orig_starlette_call(self, scope, receive, send)
        finally:
            if req_id is not None:
                with contextlib.suppress(Exception):
                    _write_trace_line(
                        {
                            "ts_ns": time.monotonic_ns(),
                            "pid": os.getpid(),
                            "request_id": req_id,
                            "connection_id": 0,
                            "txn_seq": 0,
                            "kind": "other",
                            "statement": "-- request end",
                            "parameters": None,
                            "tables": [],
                            "for_update": False,
                            "call_site": None,
                        }
                    )
            _current_request_id.reset(token)

    Starlette.__call__ = _wrapped_call


def install() -> None:
    """Install the writeskew hook into SQLAlchemy Engine, Session and Starlette."""
    global _installed
    if _installed:
        return
    _installed = True

    _wrap_starlette()

    try:
        from sqlalchemy import event
        from sqlalchemy.engine import Engine

        if not event.contains(Engine, "before_cursor_execute", _before_cursor_execute):
            event.listen(Engine, "before_cursor_execute", _before_cursor_execute)
        if not event.contains(Engine, "begin", _on_begin):
            event.listen(Engine, "begin", _on_begin)
        if not event.contains(Engine, "commit", _on_commit):
            event.listen(Engine, "commit", _on_commit)
    except ImportError:
        pass

    try:
        from sqlalchemy import event
        from sqlalchemy.orm import Mapper, Session, configure_mappers

        if not event.contains(Session, "do_orm_execute", _on_do_orm_execute):
            event.listen(Session, "do_orm_execute", _on_do_orm_execute)
        if not event.contains(Mapper, "mapper_configured", _on_mapper_configured):
            event.listen(Mapper, "mapper_configured", _on_mapper_configured)
        if not event.contains(Session, "before_attach", _on_before_attach):
            event.listen(Session, "before_attach", _on_before_attach)
        if not event.contains(Session, "before_flush", _on_before_flush):
            event.listen(Session, "before_flush", _on_before_flush)
        if not event.contains(Session, "after_flush", _on_after_flush):
            event.listen(Session, "after_flush", _on_after_flush)

        with contextlib.suppress(Exception):
            configure_mappers()
    except (ImportError, AttributeError):
        pass


def uninstall() -> None:
    """Remove listeners and wrappers; clean up open file descriptors."""
    global _installed, _orig_starlette_call
    if not _installed:
        return

    try:
        from sqlalchemy import event
        from sqlalchemy.engine import Engine

        if event.contains(Engine, "before_cursor_execute", _before_cursor_execute):
            event.remove(Engine, "before_cursor_execute", _before_cursor_execute)
        if event.contains(Engine, "begin", _on_begin):
            event.remove(Engine, "begin", _on_begin)
        if event.contains(Engine, "commit", _on_commit):
            event.remove(Engine, "commit", _on_commit)
    except Exception:
        pass

    try:
        from sqlalchemy import event
        from sqlalchemy.orm import Mapper, Session

        if event.contains(Session, "do_orm_execute", _on_do_orm_execute):
            event.remove(Session, "do_orm_execute", _on_do_orm_execute)
        if event.contains(Mapper, "mapper_configured", _on_mapper_configured):
            event.remove(Mapper, "mapper_configured", _on_mapper_configured)
        if event.contains(Session, "before_attach", _on_before_attach):
            event.remove(Session, "before_attach", _on_before_attach)
        if event.contains(Session, "before_flush", _on_before_flush):
            event.remove(Session, "before_flush", _on_before_flush)
        if event.contains(Session, "after_flush", _on_after_flush):
            event.remove(Session, "after_flush", _on_after_flush)
    except Exception:
        pass

    _current_orm_call_site.set(None)
    _current_flushing_session.set(None)
    _attr_sites.clear()
    _add_sites.clear()

    if _orig_starlette_call is not None:
        try:
            from starlette.applications import Starlette

            Starlette.__call__ = _orig_starlette_call
        except Exception:
            pass
        _orig_starlette_call = None

    with _trace_lock:
        for f in _open_files.values():
            with contextlib.suppress(Exception):
                f.close()
        _open_files.clear()

    with _txn_lock:
        _txn_seq.clear()

    _frame_cache.clear()
    _installed = False
