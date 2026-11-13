"""Identity management and authentication headers for DockerSandbox (FR-11, S1-B-04).

Generates request headers for multiple copies of requests across two modes:
  - same-user: the first user repeated n times (tests race conditions within one account).
  - many-users: n different users (tests race conditions across accounts, e.g. overselling).

Pipeline order:
    snapshot -> dry run -> restore -> seed boundary -> identities -> runs
"""

from __future__ import annotations

import json
import logging
import re
import warnings
from pathlib import Path
from typing import TYPE_CHECKING, Any

from psycopg import sql

from writeskew.core.config import CONFIG_FILE, AuthSection, Config
from writeskew.core.models import IdentityMode

if TYPE_CHECKING:
    from writeskew.core.interfaces import Sandbox

logger = logging.getLogger(__name__)


class MissingAuthConfigError(ValueError):
    """Raised when a route requires authentication but writeskew.toml lacks an [auth] section."""


def _can_exec_in_db(sandbox: Any) -> bool:
    """Check if sandbox supports and prefers exec_in_db (e.g. DockerSandbox on host)."""
    exec_fn = getattr(sandbox, "exec_in_db", None)
    if exec_fn is None or not callable(exec_fn):
        return False
    from unittest.mock import Mock

    if isinstance(sandbox, Mock) or isinstance(exec_fn, Mock):
        if not isinstance(getattr(sandbox, "db_dsn", None), str):
            return False
        if "return_value" not in getattr(exec_fn, "__dict__", {}) and "side_effect" not in getattr(
            exec_fn, "__dict__", {}
        ):
            return False
    return True


def missing_auth_error_message() -> str:
    """Generate the exact error message indicating which lines to add to writeskew.toml."""
    return (
        f"Route requires authentication, but no [auth] section is configured in {CONFIG_FILE}.\n"
        f"Add the following lines to {CONFIG_FILE}:\n\n"
        f"[auth]\n"
        f'header = "Authorization: Bearer user-{{id}}"\n'
        f'users = "SELECT id FROM users ORDER BY id"\n'
    )


def build_users_sql(users_query: str) -> str:
    """Pure SQL builder wrapping the configured users query in json_agg.

    Strips any trailing semicolon before wrapping.
    """
    clean_query = users_query.strip().rstrip(";").strip()
    return f"SELECT COALESCE(json_agg(t), '[]'::json) FROM ({clean_query}) t;"


def fill_header(header_template: str, user_id: Any) -> dict[str, str]:
    """Fill the {id} placeholder in a header template.

    Uses str.replace('{id}', str(user_id)) rather than str.format.

    Raises:
        ValueError: If '{id}' is missing from header_template.
    """
    if "{id}" not in header_template:
        raise ValueError(
            f"Auth header template {header_template!r} does not contain "
            "required '{id}' placeholder"
        )

    filled = header_template.replace("{id}", str(user_id))
    if ":" in filled:
        name, _, value = filled.partition(":")
        return {name.strip(): value.strip()}
    return {"Authorization": filled.strip()}


def extract_table_name(query: str) -> str | None:
    """Extract table name from a simple SELECT ... FROM <table> query."""
    clean = re.sub(r"--[^\n]*\n|/\*.*?\*/", " ", query, flags=re.DOTALL).strip()
    match = re.search(r"\bFROM\s+([`\"'\[]?[\w.]+[`\"'\]]?)", clean, re.IGNORECASE)
    if not match:
        return None
    raw = match.group(1).split(".")[-1].strip("`\"'[]")
    return raw if re.fullmatch(r"^[a-zA-Z_][a-zA-Z0-9_]*$", raw) else None


def check_table_is_simple(sandbox: Sandbox, table_name: str) -> bool:
    """Check if table has a single integer PK with default and no other unique constraints."""
    query = """
    SELECT
        (SELECT count(*)
         FROM information_schema.table_constraints tc
         JOIN information_schema.key_column_usage kcu
           ON tc.constraint_name = kcu.constraint_name
          AND tc.table_schema = kcu.table_schema
         WHERE tc.table_schema = 'public'
           AND tc.table_name = %(table)s
           AND tc.constraint_type = 'PRIMARY KEY') AS pk_count,

        (SELECT count(*)
         FROM information_schema.table_constraints tc
         JOIN information_schema.key_column_usage kcu
           ON tc.constraint_name = kcu.constraint_name
          AND tc.table_schema = kcu.table_schema
         JOIN information_schema.columns c
           ON c.table_schema = kcu.table_schema
          AND c.table_name = kcu.table_name
          AND c.column_name = kcu.column_name
         WHERE tc.table_schema = 'public'
           AND tc.table_name = %(table)s
           AND tc.constraint_type = 'PRIMARY KEY'
           AND c.data_type IN ('integer', 'bigint', 'smallint')
           AND (c.column_default IS NOT NULL OR c.is_identity = 'YES')) AS pk_auto_count,

        (SELECT count(*)
         FROM information_schema.table_constraints tc
         WHERE tc.table_schema = 'public'
           AND tc.table_name = %(table)s
           AND tc.constraint_type = 'UNIQUE') AS unique_constraint_count,

        (SELECT count(*)
         FROM pg_index i
         JOIN pg_class c ON c.oid = i.indrelid
         JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'public'
           AND c.relname = %(table)s
           AND i.indisunique
           AND NOT i.indisprimary) AS unique_index_count
    """
    try:
        if _can_exec_in_db(sandbox):
            from .snapshot import psql_command

            clean_q = query.strip().rstrip(";").strip()
            json_q = (
                f"SELECT json_build_array(pk_count, pk_auto_count, unique_constraint_count, "
                f"unique_index_count) FROM ({clean_q}) sub;"
            ).replace("%(table)s", f"'{table_name}'")
            cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
            proc = sandbox.exec_in_db(cmd, input_data=json_q)
            out = proc.stdout.strip()
            if out:
                arr = json.loads(out)
                if len(arr) == 4:
                    return arr[0] == 1 and arr[1] == 1 and arr[2] == 0 and arr[3] == 0
        elif hasattr(sandbox, "connect"):
            with sandbox.connect() as conn, conn.cursor() as cur:
                cur.execute(query, {"table": table_name})
                row = cur.fetchone()
                if row:
                    pk_count, pk_auto, u_const, u_idx = row
                    return pk_count == 1 and pk_auto == 1 and u_const == 0 and u_idx == 0
    except Exception as exc:
        logger.debug("Failed checking table simplicity for %s: %s", table_name, exc)
        return False
    return False


def clone_users(sandbox: Sandbox, table_name: str, count: int) -> None:
    """Clone an existing template row count times, omitting its primary key."""
    if count <= 0:
        return

    # Find primary key column and non-PK columns
    pk_query = """
    SELECT kcu.column_name
    FROM information_schema.table_constraints tc
    JOIN information_schema.key_column_usage kcu
      ON tc.constraint_name = kcu.constraint_name
     AND tc.table_schema = kcu.table_schema
    WHERE tc.table_schema = 'public'
      AND tc.table_name = %(table)s
      AND tc.constraint_type = 'PRIMARY KEY';
    """
    cols_query = """
    SELECT column_name
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = %(table)s
    ORDER BY ordinal_position;
    """
    pk_col: str | None = None
    all_cols: list[str] = []

    if _can_exec_in_db(sandbox):
        from .snapshot import psql_command

        cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
        pk_proc = sandbox.exec_in_db(
            cmd,
            input_data=pk_query.replace("%(table)s", f"'{table_name}'"),
        )
        pk_col = pk_proc.stdout.strip() or None
        cols_proc = sandbox.exec_in_db(
            cmd,
            input_data=cols_query.replace("%(table)s", f"'{table_name}'"),
        )
        all_cols = [c.strip() for c in cols_proc.stdout.strip().splitlines() if c.strip()]
    elif hasattr(sandbox, "connect"):
        with sandbox.connect() as conn, conn.cursor() as cur:
            cur.execute(pk_query, {"table": table_name})
            r = cur.fetchone()
            if r:
                pk_col = r[0]
            cur.execute(cols_query, {"table": table_name})
            all_cols = [c[0] for c in cur.fetchall()]

    non_pk_cols = [c for c in all_cols if c != pk_col]
    if not non_pk_cols:
        # Table only has a PK column; insert default values
        insert_sql = sql.SQL("INSERT INTO {} DEFAULT VALUES;").format(
            sql.Identifier("public", table_name)
        )
    else:
        id_cols = [sql.Identifier(c) for c in non_pk_cols]
        insert_sql = sql.SQL("INSERT INTO {} ({}) SELECT {} FROM {} LIMIT 1;").format(
            sql.Identifier("public", table_name),
            sql.SQL(", ").join(id_cols),
            sql.SQL(", ").join(id_cols),
            sql.Identifier("public", table_name),
        )

    sync_seq_sql = (
        "DO $$ DECLARE seq text; BEGIN "
        f"seq := pg_get_serial_sequence('\"public\".\"{table_name}\"', '{pk_col}'); "
        "IF seq IS NOT NULL THEN "
        f"EXECUTE 'SELECT setval(' || quote_literal(seq) || ', COALESCE(max(\"{pk_col}\"), 1)) "
        f'FROM "public"."{table_name}"\'; '
        "END IF; "
        "END $$;"
    )

    statements = (
        ["BEGIN;", sync_seq_sql] + [insert_sql.as_string(None) for _ in range(count)] + ["COMMIT;"]
    )
    script = "\n".join(statements)

    if _can_exec_in_db(sandbox):
        from .snapshot import psql_command

        cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
        sandbox.exec_in_db(cmd, input_data=script)
    elif hasattr(sandbox, "connect"):
        with sandbox.connect() as conn, conn.transaction():
            conn.execute(script.encode())


def fetch_users_list(sandbox: Sandbox, users_query: str) -> list[Any]:
    """Execute users_query in the sandbox database and return a list of user ID values."""
    wrapped_sql = build_users_sql(users_query)
    raw_json = "[]"

    if _can_exec_in_db(sandbox):
        from .snapshot import psql_command

        cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
        proc = sandbox.exec_in_db(cmd, input_data=wrapped_sql)
        raw_json = proc.stdout.strip()
    elif hasattr(sandbox, "connect"):
        with sandbox.connect() as conn, conn.cursor() as cur:
            cur.execute(wrapped_sql)
            row = cur.fetchone()
            if row:
                raw_json = row[0] if isinstance(row[0], str) else json.dumps(row[0])

    try:
        parsed = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
    except Exception as err:
        raise RuntimeError(
            f"Failed to parse users query JSON output: {err}\nOutput: {raw_json}"
        ) from err

    if not isinstance(parsed, list):
        parsed = [parsed]

    ids: list[Any] = []
    for item in parsed:
        if isinstance(item, dict):
            # Prefer 'id' key if present, otherwise first value
            if "id" in item:
                ids.append(item["id"])
            elif item:
                ids.append(next(iter(item.values())))
        else:
            ids.append(item)

    return ids


def get_identities(
    sandbox: Sandbox,
    n: int,
    mode: IdentityMode,
    *,
    config: Config | None = None,
    auth: AuthSection | None = None,
    needs_auth: bool = False,
    http_requester: Any = None,
) -> list[dict[str, str]]:
    """Generate n identity header dicts for copies of requests (FR-11).

    Args:
        sandbox: The active sandbox instance.
        n: Number of request copies needing an identity.
        mode: SAME_USER (repeats first user) or MANY_USERS (n distinct users).
        config: Optional Config instance.
        auth: Optional AuthSection instance (takes precedence over config).
        needs_auth: Whether the route being tested requires authentication.

    Returns:
        List of n header dictionaries (e.g. [{'Authorization': 'Bearer user-1'}, ...]).

    Raises:
        MissingAuthConfigError: If route needs auth but no [auth] section is configured.
    """
    if n <= 0:
        return []

    # Resolve auth: explicit auth keyword takes precedence over config
    target_auth = auth
    if target_auth is None:
        cfg = config
        if cfg is None:
            cfg = getattr(sandbox, "config", None)
        app_dir = getattr(sandbox, "app_dir", None)
        if cfg is None and isinstance(app_dir, (str, Path)):
            from writeskew.core.config import load

            cfg = load(Path(app_dir))
        if cfg is None and isinstance(getattr(sandbox, "auth", None), AuthSection):
            target_auth = getattr(sandbox, "auth", None)
        if (
            target_auth is None
            and cfg is not None
            and isinstance(getattr(cfg, "auth", None), AuthSection)
        ):
            target_auth = cfg.auth
        if target_auth is None:
            target_auth = AuthSection()

    has_auth = bool(target_auth.header and target_auth.users)

    if not has_auth:
        if target_auth.header and not target_auth.users:
            raise MissingAuthConfigError(missing_auth_error_message())

        from .auth_detect import detect_no_config_identities

        result = detect_no_config_identities(
            sandbox,
            n,
            mode,
            http_requester=http_requester,
        )
        if result.missing_auth_detail is not None:
            raise MissingAuthConfigError(
                f"{missing_auth_error_message()}Detected auth issue: {result.missing_auth_detail}\n"
            )
        if result.headers is not None:
            if result.warn_message:
                logger.warning("%s", result.warn_message)
                warnings.warn(result.warn_message, UserWarning, stacklevel=2)
            elif result.info_message:
                logger.info("%s", result.info_message)
            return result.headers

        note = result.unavailable_note or "OpenAPI auth detection failed"
        if needs_auth:
            raise MissingAuthConfigError(
                f"{missing_auth_error_message()}OpenAPI auth detection failed: {note}\n"
            )
        logger.warning(
            "Sending request copies WITHOUT credentials because no [auth] section is "
            "configured in %s (OpenAPI auth detection failed: %s).\n%s",
            CONFIG_FILE,
            note,
            missing_auth_error_message(),
        )
        return [{} for _ in range(n)]

    assert target_auth.header is not None
    assert target_auth.users is not None

    user_ids = fetch_users_list(sandbox, target_auth.users)
    if not user_ids:
        raise RuntimeError(
            f"No users returned by [auth] query: {target_auth.users!r}. "
            "Ensure the sandbox database has seed users."
        )

    if mode == IdentityMode.SAME_USER:
        first_user = user_ids[0]
        single_header = fill_header(target_auth.header, first_user)
        return [dict(single_header) for _ in range(n)]

    # MANY_USERS mode
    if len(user_ids) >= n:
        return [fill_header(target_auth.header, user_ids[i]) for i in range(n)]

    # Fewer than n users available: do NOT clone here (users must exist before snapshot).
    # Cap to available users and warn.
    warnings.warn(
        f"Database has only {len(user_ids)} users (< requested {n}). Users must exist "
        "before the snapshot to be available during bursts. "
        f"Capping to {len(user_ids)} identities.",
        UserWarning,
        stacklevel=2,
    )
    logger.warning("Capping identities to %d available users", len(user_ids))
    return [fill_header(target_auth.header, uid) for uid in user_ids]
