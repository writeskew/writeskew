"""Lane A (Tejas): map the app, trace a dry run, find read-then-write targets. FR-1..6, FR-20."""

from __future__ import annotations

import contextlib
from typing import Any

from writeskew.core.interfaces import Discovery, Sandbox
from writeskew.core.models import BugClass, RequestTrace, Route, SeedPlan, Target
from writeskew.sandbox.seed import plan_limit_boundary

from .catalog import (
    Catalog,
    CheckConstraint,
    ColumnInfo,
    ForeignKey,
    TableCatalog,
    UniqueIndex,
    clear_catalog_cache,
    read_catalog,
)
from .changed import (
    changed_line_ranges,
    filter_targets_by_changed,
    parse_unified_diff_ranges,
    resolve_merge_base,
)
from .dryrun import dry_run, extract_before_values, skip_reason_for_status
from .inputs import (
    build_body_from_schema,
    build_path_params,
    build_request_body,
    generate_sample_value,
    resolve_fk_value,
)
from .openapi import fetch_openapi, routes_from_openapi
from .targets import find_targets, generate_target_reason, score_target_risk


class SqlDiscovery:
    """Lane A discovery implementation satisfying core.interfaces.Discovery."""

    def __init__(self, catalog: Catalog | None = None) -> None:
        self._catalog = catalog
        self._before_values: dict[str, Any] = {}

    def routes(self, sandbox: Sandbox) -> list[Route]:
        spec = fetch_openapi(sandbox.base_url)
        return routes_from_openapi(spec)

    def dry_run(self, sandbox: Sandbox, routes: list[Route]) -> list[RequestTrace]:
        if self._catalog is None and hasattr(sandbox, "connect"):
            with contextlib.suppress(Exception):
                self._catalog = read_catalog(sandbox)

        # One snapshot for all dry runs (S4-A-03):
        # If caller already snapshotted the sandbox (e.g. pipeline.py:133), do not duplicate
        already_snapshotted = getattr(sandbox, "_snapshot_state", None) is not None or getattr(
            sandbox, "_has_snapshot", False
        )
        has_snap = False
        if not already_snapshotted and hasattr(sandbox, "snapshot"):
            with contextlib.suppress(Exception):
                sandbox.snapshot()
                has_snap = True

        traces = dry_run(sandbox, routes, catalog=self._catalog)

        # Two-pass before values extraction from snapshot
        self._before_values = extract_before_values(sandbox, traces, catalog=self._catalog)

        # Restore after reading before-values ONLY if we took the snapshot ourselves
        if has_snap and hasattr(sandbox, "restore"):
            with contextlib.suppress(Exception):
                sandbox.restore()

        return traces

    def targets(
        self,
        traces: list[RequestTrace],
        routes: list[Route],
        catalog: Catalog | None = None,
    ) -> list[Target]:
        cat = catalog if catalog is not None else self._catalog
        return find_targets(traces, routes, catalog=cat)

    def boundary_plan(
        self,
        target: Target,
        trace: RequestTrace,
        before_values: dict[str, Any] | None = None,
    ) -> SeedPlan:
        bv = before_values if before_values is not None else self._before_values
        if target.likely_class == BugClass.LIMIT_OVERRUN:
            return plan_limit_boundary(target, trace, bv)

        # Dynamic dispatch to Lane B planners if available (pair with Pawan for S2-B-03)
        import writeskew.sandbox.seed as seed_mod

        if target.likely_class == BugClass.DUPLICATE_CREATION:
            planner = getattr(seed_mod, "plan_duplicate_boundary", None) or getattr(
                seed_mod, "plan_duplicate_creation", None
            )
            if planner is not None:
                return planner(target, trace, bv)
            return SeedPlan()

        if target.likely_class == BugClass.LOST_UPDATE:
            planner = getattr(seed_mod, "plan_lost_update_boundary", None) or getattr(
                seed_mod, "plan_lost_update", None
            )
            if planner is not None:
                return planner(target, trace, bv)
            return SeedPlan()

        return plan_limit_boundary(target, trace, bv)


__all__ = [
    "Catalog",
    "CheckConstraint",
    "ColumnInfo",
    "Discovery",
    "ForeignKey",
    "SqlDiscovery",
    "TableCatalog",
    "UniqueIndex",
    "build_body_from_schema",
    "build_path_params",
    "build_request_body",
    "changed_line_ranges",
    "clear_catalog_cache",
    "dry_run",
    "extract_before_values",
    "fetch_openapi",
    "filter_targets_by_changed",
    "find_targets",
    "generate_sample_value",
    "generate_target_reason",
    "parse_unified_diff_ranges",
    "read_catalog",
    "resolve_fk_value",
    "resolve_merge_base",
    "routes_from_openapi",
    "score_target_risk",
    "skip_reason_for_status",
]
