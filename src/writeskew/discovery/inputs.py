"""Better dry-run inputs: examples, enums, formats, constraints, path params (FR-3, S2-A-04)."""

from __future__ import annotations

import re
from typing import Any

from psycopg import sql

from writeskew.core.interfaces import Sandbox
from writeskew.core.models import Route

# Known non-FK words ending in "id"
_NON_FK_WORDS = {
    "acid",
    "amid",
    "avid",
    "bid",
    "fluid",
    "gelid",
    "grid",
    "humid",
    "hybrid",
    "kid",
    "lipid",
    "liquid",
    "lucid",
    "mid",
    "morbid",
    "paid",
    "pallid",
    "placid",
    "putrid",
    "rabid",
    "rancid",
    "rapid",
    "rigid",
    "solid",
    "sordid",
    "squid",
    "stolid",
    "tepid",
    "timid",
    "torpid",
    "turbid",
    "uuid",
    "valid",
    "vapid",
    "viscid",
    "vivid",
    "void",
}

_EMAIL_DEFAULT = "writeskew@example.com"
_UUID_DEFAULT = "00000000-0000-0000-0000-000000000001"
_DATETIME_DEFAULT = "2026-11-13T00:00:00Z"
_DATE_DEFAULT = "2026-11-13"
_TIME_DEFAULT = "00:00:00"
_URI_DEFAULT = "https://example.com/writeskew"
_STRING_DEFAULT = "writeskew"

# Candidate strings for simple pattern matching
_PATTERN_CANDIDATES = [
    _STRING_DEFAULT,
    _EMAIL_DEFAULT,
    "12345",
    "WRITESKEW",
    _DATE_DEFAULT,
    _UUID_DEFAULT,
    "writeskew1",
    "true",
]


def _extract_fk_base(field_name: str) -> str | None:
    """Extract table base name if field ends with _id or Id (case-sensitive).

    Does not match names ending in 'id' that are not foreign keys (e.g. paid, valid, uuid, void).
    """
    if field_name.endswith("_id") and len(field_name) > 3:
        base = field_name[:-3]
    elif field_name.endswith("Id") and len(field_name) > 2:
        base = field_name[:-2]
    else:
        return None

    if base.lower() in _NON_FK_WORDS:
        return None
    return base if base else None


_UUID_LIKE_TYPES = frozenset({"uuid", "character varying", "varchar", "text", "char"})
_SKIP_PATH_SEGMENTS = frozenset({"api", "v1", "v2", "v3", "public", "rest"})


def _candidate_tables_for(field_name: str, path_segments: tuple[str, ...] = ()) -> list[str]:
    """Build ordered candidate table names from an FK/PK field or preceding URL segments."""
    candidates: list[str] = []
    seen: set[str] = set()

    def _add_base(base: str) -> None:
        bl = base.lower()
        for cand in (f"{bl}s", f"{bl}es", bl):
            if cand not in seen:
                seen.add(cand)
                candidates.append(cand)

    base = _extract_fk_base(field_name)
    if base:
        _add_base(base)

    for seg in reversed(path_segments):
        seg_clean = seg.strip().lower()
        if not seg_clean or seg_clean.startswith("{") or seg_clean in _SKIP_PATH_SEGMENTS:
            continue
        _add_base(seg_clean)
        if seg_clean.endswith("s") and seg_clean not in seen:
            seen.add(seg_clean)
            candidates.append(seg_clean)

    return candidates


def resolve_existing_pk(
    sandbox: Sandbox | Any,
    field_name: str,
    cache: dict[str, int | str] | None = None,
    catalog: Any = None,
    path_segments: tuple[str, ...] = (),
) -> int | str | None:
    """Find an existing primary key (int or UUID/str) for a field or path resource (#198).

    Uses catalog if available (S4-A-03 fast-path) or queries information_schema over
    sandbox.connect() through the database guard.
    Returns None if no matching table or row exists.
    """
    candidates = _candidate_tables_for(field_name, path_segments)
    if not candidates:
        return None

    if cache is not None:
        for cand in candidates:
            if cand in cache:
                return cache[cand]

    target_table = None
    pk_col = "id"
    pk_is_text_or_uuid = False
    if catalog is not None and hasattr(catalog, "table"):
        for cand in candidates:
            tbl_meta = catalog.table(cand)
            if tbl_meta is not None:
                target_table = tbl_meta.name
                if tbl_meta.primary_key:
                    pk_col = tbl_meta.primary_key[0]
                cols = getattr(tbl_meta, "columns", None)
                col_info = (
                    cols.get(pk_col)
                    if isinstance(cols, dict)
                    else next(
                        (c for c in (cols or []) if getattr(c, "name", "") == pk_col),
                        None,
                    )
                )
                if (
                    col_info is not None
                    and getattr(col_info, "type_name", "").lower() in _UUID_LIKE_TYPES
                ):
                    pk_is_text_or_uuid = True
                break

    connect_fn = getattr(sandbox, "connect", None)
    if not callable(connect_fn):
        if callable(sandbox):
            connect_fn = sandbox
        else:
            return None

    try:
        with connect_fn() as conn:
            cur_ctx = conn.cursor()
            cur = cur_ctx.__enter__() if hasattr(cur_ctx, "__enter__") else cur_ctx
            try:
                if target_table is None:
                    cur.execute(
                        """
                        SELECT table_name
                        FROM information_schema.tables
                        WHERE table_schema = 'public' AND table_type = 'BASE TABLE';
                        """
                    )
                    existing_tables = {row[0].lower(): row[0] for row in cur.fetchall()}

                    for cand in candidates:
                        if cand in existing_tables:
                            target_table = existing_tables[cand]
                            break

                    if not target_table:
                        return None

                    cur.execute(
                        """
                        SELECT kcu.column_name
                        FROM information_schema.table_constraints tc
                        JOIN information_schema.key_column_usage kcu
                            ON tc.constraint_name = kcu.constraint_name
                            AND tc.table_schema = kcu.table_schema
                        WHERE tc.constraint_type = 'PRIMARY KEY'
                            AND tc.table_schema = 'public'
                            AND tc.table_name = %s
                        ORDER BY kcu.ordinal_position
                        LIMIT 1;
                        """,
                        (target_table,),
                    )
                    row = cur.fetchone()
                    pk_col = row[0] if row else "id"

                res = None
                if not pk_is_text_or_uuid:
                    try:
                        query = sql.SQL("SELECT min({}) FROM {}").format(
                            sql.Identifier(pk_col),
                            sql.Identifier(target_table),
                        )
                        cur.execute(query)
                        res = cur.fetchone()
                    except Exception:
                        res = None
                if res is None:
                    query = sql.SQL("SELECT {} FROM {} LIMIT 1").format(
                        sql.Identifier(pk_col),
                        sql.Identifier(target_table),
                    )
                    cur.execute(query)
                    res = cur.fetchone()

                if res and res[0] is not None:
                    raw = res[0]
                    val: int | str = (
                        int(raw) if isinstance(raw, int) and not isinstance(raw, bool) else str(raw)
                    )
                    if cache is not None:
                        cache[target_table.lower()] = val
                    return val
            finally:
                if hasattr(cur_ctx, "__exit__"):
                    cur_ctx.__exit__(None, None, None)
                elif hasattr(cur, "close"):
                    cur.close()
    except Exception:
        pass

    return None


def resolve_fk_value(
    sandbox: Sandbox | Any,
    field_name: str,
    cache: dict[str, int | str] | None = None,
    catalog: Any = None,
) -> int | str:
    """Find the smallest existing primary key for a field named <x>_id or <x>Id.

    Uses catalog if available (S4-A-03 fast-path) or queries information_schema over
    sandbox.connect() through the database guard.
    If no such table or row exists, returns 1.
    """
    found = resolve_existing_pk(sandbox, field_name, cache=cache, catalog=catalog)
    return found if found is not None else 1


def _generate_for_pattern(pattern: str) -> str | None:
    """Match a simple regex pattern against deterministic candidate values."""
    try:
        rx = re.compile(pattern)
        for cand in _PATTERN_CANDIDATES:
            if rx.search(cand):
                return cand
    except Exception:
        pass
    return None


def generate_sample_value(
    prop_schema: dict[str, Any],
    prop_name: str,
    sandbox: Sandbox | Any = None,
    fk_cache: dict[str, int] | None = None,
    catalog: Any = None,
) -> Any:
    """Generate a sample value adhering to OpenAPI schema constraints and keywords."""
    if not isinstance(prop_schema, dict):
        return _STRING_DEFAULT

    # 1. Explicit examples or defaults
    if "example" in prop_schema:
        return prop_schema["example"]
    if "examples" in prop_schema:
        examples = prop_schema["examples"]
        if isinstance(examples, list) and examples:
            return examples[0]
        if isinstance(examples, dict) and examples:
            first_val = next(iter(examples.values()))
            if isinstance(first_val, dict) and "value" in first_val:
                return first_val["value"]
            return first_val
    if "default" in prop_schema:
        return prop_schema["default"]

    # 2. Enum
    if prop_schema.get("enum"):
        return prop_schema["enum"][0]

    # 3. anyOf / oneOf / allOf
    if prop_schema.get("anyOf"):
        return generate_sample_value(
            prop_schema["anyOf"][0], prop_name, sandbox, fk_cache, catalog=catalog
        )
    if prop_schema.get("oneOf"):
        return generate_sample_value(
            prop_schema["oneOf"][0], prop_name, sandbox, fk_cache, catalog=catalog
        )
    if prop_schema.get("allOf"):
        merged: dict[str, Any] = {}
        for sub in prop_schema["allOf"]:
            if isinstance(sub, dict):
                merged.update(sub)
                if "properties" in sub:
                    merged.setdefault("properties", {}).update(sub["properties"])
                if "required" in sub:
                    merged.setdefault("required", []).extend(sub["required"])
        return generate_sample_value(merged, prop_name, sandbox, fk_cache, catalog=catalog)

    prop_type = prop_schema.get("type")

    # 4. Foreign Key heuristic on integer/number or untyped fields
    if (prop_type in {"integer", "number"} or prop_type is None) and _extract_fk_base(
        prop_name
    ) is not None:
        return resolve_fk_value(sandbox, prop_name, fk_cache, catalog=catalog)

    # 5. String type & formats
    if prop_type == "string":
        fmt = str(prop_schema.get("format", "")).lower()
        if fmt == "email":
            return _EMAIL_DEFAULT
        if fmt == "uuid":
            if sandbox is not None and _extract_fk_base(prop_name) is not None:
                found = resolve_existing_pk(sandbox, prop_name, fk_cache, catalog=catalog)
                if found is not None:
                    return str(found)
            return _UUID_DEFAULT
        if fmt == "date-time":
            return _DATETIME_DEFAULT
        if fmt == "date":
            return _DATE_DEFAULT
        if fmt == "time":
            return _TIME_DEFAULT
        if fmt in {"uri", "url"}:
            return _URI_DEFAULT
        if fmt == "hostname":
            return "example.com"
        if fmt == "ipv4":
            return "127.0.0.1"
        if fmt == "ipv6":
            return "::1"

        # Pattern
        pattern = prop_schema.get("pattern")
        if pattern:
            cand = _generate_for_pattern(pattern)
            if cand is not None:
                return cand

        # Email field name heuristic
        if prop_name.lower() in {"email", "user_email", "mail", "email_address"}:
            val = _EMAIL_DEFAULT
        else:
            val = _STRING_DEFAULT

        # minLength / maxLength
        min_len = prop_schema.get("minLength")
        max_len = prop_schema.get("maxLength")
        if min_len is not None and len(val) < min_len:
            val = val + "x" * (min_len - len(val))
        if max_len is not None and len(val) > max_len:
            val = val[:max_len]
        return val

    # 6. Integer / Number type & bounds
    if prop_type in {"integer", "number"}:
        is_int = prop_type == "integer"
        min_val = prop_schema.get("minimum")
        ex_min = prop_schema.get("exclusiveMinimum")
        max_val = prop_schema.get("maximum")
        ex_max = prop_schema.get("exclusiveMaximum")
        mult = prop_schema.get("multipleOf")

        val: float | int = 1 if is_int else 1.0

        if ex_min is not None:
            if isinstance(ex_min, bool) and ex_min and min_val is not None:
                val = max(val, min_val + (1 if is_int else 0.1))
            elif isinstance(ex_min, (int, float)):
                val = max(val, ex_min + (1 if is_int else 0.1))
        elif min_val is not None:
            val = max(val, min_val)

        if ex_max is not None:
            if isinstance(ex_max, bool) and ex_max and max_val is not None:
                val = min(val, max_val - (1 if is_int else 0.1))
            elif isinstance(ex_max, (int, float)):
                val = min(val, ex_max - (1 if is_int else 0.1))
        elif max_val is not None:
            val = min(val, max_val)

        if mult is not None and mult > 0 and is_int:
            val = int(val)
            rem = val % int(mult)
            if rem != 0:
                val = val + (int(mult) - rem)

        return int(val) if is_int else float(val)

    # 7. Boolean
    if prop_type == "boolean":
        return False

    # 8. Array
    if prop_type == "array":
        items = prop_schema.get("items", {})
        min_items = prop_schema.get("minItems", 1)
        item = generate_sample_value(items, f"{prop_name}_item", sandbox, fk_cache, catalog=catalog)
        return [item] * max(1, min_items)

    # 9. Object
    if prop_type == "object":
        return build_body_from_schema(prop_schema, sandbox, fk_cache, catalog=catalog)

    # 10. Null / None
    if prop_type == "null":
        return None

    return 1


def build_body_from_schema(
    schema: dict[str, Any],
    sandbox: Sandbox | Any = None,
    fk_cache: dict[str, int] | None = None,
    catalog: Any = None,
) -> dict[str, Any]:
    """Construct minimal payload for required fields defined in schema."""
    if not isinstance(schema, dict):
        return {}

    if "example" in schema and isinstance(schema["example"], dict):
        return dict(schema["example"])

    if "anyOf" in schema and schema["anyOf"] and isinstance(schema["anyOf"][0], dict):
        return build_body_from_schema(schema["anyOf"][0], sandbox, fk_cache, catalog=catalog)
    if "oneOf" in schema and schema["oneOf"] and isinstance(schema["oneOf"][0], dict):
        return build_body_from_schema(schema["oneOf"][0], sandbox, fk_cache, catalog=catalog)

    if schema.get("allOf"):
        merged_props: dict[str, Any] = {}
        merged_req: list[str] = []
        merged_schema: dict[str, Any] = {"type": "object"}
        for sub in schema["allOf"]:
            if isinstance(sub, dict):
                for k, v in sub.items():
                    if k not in ("properties", "required", "allOf"):
                        merged_schema[k] = v
                if "properties" in sub and isinstance(sub["properties"], dict):
                    merged_props.update(sub["properties"])
                if "required" in sub and isinstance(sub["required"], list):
                    merged_req.extend(sub["required"])
        merged_schema["properties"] = merged_props
        if merged_req:
            merged_schema["required"] = list(dict.fromkeys(merged_req))
        if merged_props:
            return build_body_from_schema(merged_schema, sandbox, fk_cache, catalog=catalog)

    properties = schema.get("properties", {})
    required = schema.get("required", [])

    fields = required if required else list(properties.keys())
    body: dict[str, Any] = {}
    for field_name in fields:
        prop_schema = properties.get(field_name, {})
        body[field_name] = generate_sample_value(
            prop_schema, field_name, sandbox, fk_cache, catalog=catalog
        )

    return body


def build_request_body(
    route: Route,
    sandbox: Sandbox | Any = None,
    fk_cache: dict[str, int] | None = None,
    catalog: Any = None,
) -> dict[str, Any] | None:
    """Build the request body using example_body or required schema fields."""
    if route.example_body is not None:
        return dict(route.example_body)

    if route.request_schema:
        return build_body_from_schema(route.request_schema, sandbox, fk_cache, catalog=catalog)

    return None


def build_path_params(
    route: Route,
    sandbox: Sandbox | Any = None,
    fk_cache: dict[str, int | str] | None = None,
    catalog: Any = None,
) -> dict[str, Any]:
    """Resolve path parameters for a route using DB primary-key / FK lookup (#198)."""
    params: dict[str, Any] = {}
    path = route.path
    if "{" not in path:
        return params

    raw_params = re.findall(r"\{([^}]+)\}", path)
    for param in raw_params:
        segments = tuple(s for s in path.split(f"{{{param}}}")[0].split("/") if s)
        if param in route.path_params:
            val = route.path_params[param]
            if isinstance(val, dict):
                found = (
                    resolve_existing_pk(
                        sandbox, param, fk_cache, catalog=catalog, path_segments=segments
                    )
                    if sandbox is not None
                    else None
                )
                if found is not None:
                    val = str(found) if val.get("type") == "string" else found
                else:
                    val = generate_sample_value(val, param, sandbox, fk_cache, catalog=catalog)
            params[param] = val
            continue

        found = resolve_existing_pk(
            sandbox, param, fk_cache, catalog=catalog, path_segments=segments
        )
        params[param] = found if found is not None else 1

    return params


__all__ = [
    "build_body_from_schema",
    "build_path_params",
    "build_request_body",
    "generate_sample_value",
    "resolve_existing_pk",
    "resolve_fk_value",
]
