"""Lane A (Tejas): map the app, trace a dry run, find read-then-write targets. FR-1..6, FR-20."""

from __future__ import annotations

import contextlib

from writeskew.core.interfaces import Discovery, Sandbox
from writeskew.core.models import RequestTrace, Route, SeedPlan, Target

from .catalog import (
    Catalog,
    CheckConstraint,
    ColumnInfo,
    ForeignKey,
    TableCatalog,
    UniqueIndex,
    read_catalog,
)
from .dryrun import dry_run
from .openapi import fetch_openapi, routes_from_openapi
from .targets import find_targets


class SqlDiscovery:
    """Lane A discovery implementation satisfying core.interfaces.Discovery."""

    def __init__(self, catalog: Catalog | None = None) -> None:
        self._catalog = catalog

    def routes(self, sandbox: Sandbox) -> list[Route]:
        spec = fetch_openapi(sandbox.base_url)
        return routes_from_openapi(spec)

    def dry_run(self, sandbox: Sandbox, routes: list[Route]) -> list[RequestTrace]:
        if self._catalog is None and hasattr(sandbox, "connect"):
            with contextlib.suppress(Exception):
                self._catalog = read_catalog(sandbox)
        return dry_run(sandbox, routes)

    def targets(
        self,
        traces: list[RequestTrace],
        routes: list[Route],
        catalog: Catalog | None = None,
    ) -> list[Target]:
        cat = catalog if catalog is not None else self._catalog
        return find_targets(traces, routes, catalog=cat)

    def boundary_plan(self, target: Target, trace: RequestTrace) -> SeedPlan:
        """Returns an empty SeedPlan for now; Lane B completes seeding in S1-B-04."""
        return SeedPlan()


__all__ = [
    "Catalog",
    "CheckConstraint",
    "ColumnInfo",
    "Discovery",
    "ForeignKey",
    "SqlDiscovery",
    "TableCatalog",
    "UniqueIndex",
    "dry_run",
    "fetch_openapi",
    "find_targets",
    "read_catalog",
    "routes_from_openapi",
]
