"""Unit tests for identity management and authentication headers (FR-11, S1-B-04).

Runs without Docker daemon (-m "not docker").
"""

from __future__ import annotations

import re
import warnings
from typing import Any
from unittest.mock import MagicMock

import pytest

from writeskew.core.config import AuthSection, Config
from writeskew.core.models import IdentityMode
from writeskew.sandbox.identity import (
    MissingAuthConfigError,
    build_users_sql,
    extract_table_name,
    fill_header,
    get_identities,
    missing_auth_error_message,
)


def test_fill_header_valid_template() -> None:
    """fill_header replaces {id} placeholder without str.format."""
    # Bearer token format
    res = fill_header("Authorization: Bearer user-{id}", 42)
    assert res == {"Authorization": "Bearer user-42"}

    # Custom header format
    res_api = fill_header("X-User-ID: {id}", "usr-abc")
    assert res_api == {"X-User-ID": "usr-abc"}

    # No colon defaults to Authorization header
    res_raw = fill_header("token-{id}", 99)
    assert res_raw == {"Authorization": "token-99"}


def test_fill_header_missing_id_raises_value_error() -> None:
    """A template without {id} raises a clear ValueError."""
    with pytest.raises(ValueError, match=re.escape("does not contain required '{id}'")):
        fill_header("Authorization: Bearer static-token", 1)


def test_build_users_sql_pure_and_strips_trailing_semicolon() -> None:
    """build_users_sql is pure, strips trailing semicolons, and wraps in json_agg."""
    q1 = "SELECT id FROM users ORDER BY id;"
    res1 = build_users_sql(q1)
    expected1 = (
        "SELECT COALESCE(json_agg(t), '[]'::json) FROM (SELECT id FROM users ORDER BY id) t;"
    )
    assert res1 == expected1

    q2 = "  SELECT id, name FROM users WHERE active = true ;;;  "
    res2 = build_users_sql(q2)
    assert res2 == (
        "SELECT COALESCE(json_agg(t), '[]'::json) FROM ("
        "SELECT id, name FROM users WHERE active = true) t;"
    )


def test_extract_table_name() -> None:
    """extract_table_name parses the table name from simple SELECT queries."""
    assert extract_table_name("SELECT id FROM users ORDER BY id") == "users"
    assert extract_table_name("SELECT id FROM public.accounts WHERE id > 0") == "accounts"
    assert extract_table_name("SELECT id FROM `customers`") == "customers"
    assert extract_table_name("SELECT 1") is None


def test_missing_auth_error_message_contains_exact_lines() -> None:
    """The missing-auth error message contains each exact [auth] line to add to writeskew.toml."""
    msg = missing_auth_error_message()

    assert "writeskew.toml" in msg
    assert "[auth]" in msg
    assert 'header = "Authorization: Bearer user-{id}"' in msg
    assert 'users = "SELECT id FROM users ORDER BY id"' in msg

    # Triggering MissingAuthConfigError when route needs auth
    sandbox = MagicMock()
    sandbox.config = Config(auth=AuthSection())

    with pytest.raises(MissingAuthConfigError) as exc_info:
        get_identities(sandbox, 2, IdentityMode.SAME_USER, needs_auth=True)

    err_str = str(exc_info.value)
    assert "writeskew.toml" in err_str
    assert "[auth]" in err_str
    assert 'header = "Authorization: Bearer user-{id}"' in err_str
    assert 'users = "SELECT id FROM users ORDER BY id"' in err_str


def test_identities_same_user_mode() -> None:
    """same-user mode returns the first user repeated n times."""
    sandbox = MagicMock()
    sandbox.config = Config(
        auth=AuthSection(
            header="Authorization: Bearer user-{id}",
            users="SELECT id FROM users ORDER BY id;",
        )
    )

    # Mock database returning 3 users: 10, 20, 30
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = ['[{"id": 10}, {"id": 20}, {"id": 30}]']
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    sandbox.connect.return_value.__enter__.return_value = mock_conn

    identities = get_identities(sandbox, 4, IdentityMode.SAME_USER)
    assert len(identities) == 4
    # All 4 identities target user 10
    assert identities == [
        {"Authorization": "Bearer user-10"},
        {"Authorization": "Bearer user-10"},
        {"Authorization": "Bearer user-10"},
        {"Authorization": "Bearer user-10"},
    ]


def test_identities_many_users_mode() -> None:
    """many-users mode returns n distinct users from the database query."""
    sandbox = MagicMock()
    sandbox.config = Config(
        auth=AuthSection(
            header="Authorization: Bearer user-{id}",
            users="SELECT id FROM users ORDER BY id",
        )
    )

    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = ['[{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}]']
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    sandbox.connect.return_value.__enter__.return_value = mock_conn

    identities = get_identities(sandbox, 3, IdentityMode.MANY_USERS)
    assert len(identities) == 3
    assert identities == [
        {"Authorization": "Bearer user-1"},
        {"Authorization": "Bearer user-2"},
        {"Authorization": "Bearer user-3"},
    ]


def test_many_users_fewer_users_not_simple_caps_and_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    """When table has fewer users than n and is NOT simple, n is capped to user count and warned."""
    sandbox = MagicMock()
    sandbox.config = Config(
        auth=AuthSection(
            header="Authorization: Bearer user-{id}",
            users="SELECT id FROM complex_users ORDER BY id",
        )
    )

    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    # Only 2 users exist
    mock_cursor.fetchone.return_value = ['[{"id": 1}, {"id": 2}]']
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    sandbox.connect.return_value.__enter__.return_value = mock_conn

    # Table is NOT simple (e.g. has unique email column or composite key)
    monkeypatch.setattr("writeskew.sandbox.identity.check_table_is_simple", lambda sb, tbl: False)

    with pytest.warns(UserWarning, match=r"Database has only 2 users.*Capping to 2 identities"):
        identities = get_identities(sandbox, 5, IdentityMode.MANY_USERS)

    assert len(identities) == 2
    assert identities == [
        {"Authorization": "Bearer user-1"},
        {"Authorization": "Bearer user-2"},
    ]


def test_many_users_fewer_users_simple_clones_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """When table has fewer users than n and IS simple, clones rows to satisfy n requested users."""
    sandbox = MagicMock()
    sandbox.config = Config(
        auth=AuthSection(
            header="Authorization: Bearer user-{id}",
            users="SELECT id FROM users ORDER BY id",
        )
    )

    # Initial query has 2 users: [1, 2]. After cloning, query returns [1, 2, 3, 4]
    call_count = 0

    def mock_fetch_users(sb: Any, q: str) -> list[Any]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return [1, 2]
        return [1, 2, 3, 4]

    cloned_records: list[tuple[str, int]] = []

    def mock_clone(sb: Any, tbl: str, count: int) -> None:
        cloned_records.append((tbl, count))

    monkeypatch.setattr("writeskew.sandbox.identity.fetch_users_list", mock_fetch_users)
    monkeypatch.setattr("writeskew.sandbox.identity.check_table_is_simple", lambda sb, tbl: True)
    monkeypatch.setattr("writeskew.sandbox.identity.clone_users", mock_clone)

    with warnings.catch_warnings():
        warnings.simplefilter("error")  # No warnings should be issued for simple insert
        identities = get_identities(sandbox, 4, IdentityMode.MANY_USERS)

    assert len(identities) == 4
    assert cloned_records == [("users", 2)]
    assert identities == [
        {"Authorization": "Bearer user-1"},
        {"Authorization": "Bearer user-2"},
        {"Authorization": "Bearer user-3"},
        {"Authorization": "Bearer user-4"},
    ]
