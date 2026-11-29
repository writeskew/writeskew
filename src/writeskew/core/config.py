"""writeskew.toml: overrides only (PRD, Config). A missing file means all defaults.

Defaults follow the PRD. Burst defaults follow docs/adr/0003-burst-defaults.md (Accepted).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .models import IdentityMode

CONFIG_FILE = "writeskew.toml"


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppSection(_Section):
    compose: str = "docker-compose.yml"
    service: str = "api"
    workers: int = Field(4, ge=1)


class ScanSection(_Section):
    """ADR-0003: detect with small bursts, then show the impact with one large burst.

    Public RaceBench stability confirmed at 100.0% across 3 repeat scans on bookshop,
    couponshop, and ledger with these defaults (S5-C-01).
    """

    burst_size: int = Field(2, ge=2, description="Copies per detection burst (`--n`)")
    bursts: int = Field(
        10,
        ge=1,
        description="Most detection bursts per identity mode. Unless set, detection stops "
        "at the 2nd violation (enough for Reproduced).",
    )
    impact_size: int = Field(20, ge=2, description="Copies in the one burst for the headline")
    settle_ms: int = Field(
        100,
        ge=0,
        description="Milliseconds to park pre-opened connections before releasing the last byte",
    )
    identities: list[IdentityMode] = Field(
        default_factory=lambda: [IdentityMode.SAME_USER, IdentityMode.MANY_USERS]
    )


class AuthSection(_Section):
    """How each copy of a request proves who it is (FR-11).

    v0.1 has no general way to log in to an unknown app. Until auto-detection lands
    (task S2-B-02), a header template is the one config line a scan may need:

        [auth]
        header = "Authorization: Bearer user-{id}"
        users = "SELECT id FROM users ORDER BY id"

    `{id}` is filled from each row of the `users` query, run in the sandbox database.
    """

    header: str | None = None
    users: str | None = None


class BoundaryOverride(_Section):
    route: str
    set: dict[str, int | float | str | bool]


class Rule(_Section):
    name: str
    sql: str


class Config(_Section):
    app: AppSection = Field(default_factory=AppSection)
    scan: ScanSection = Field(default_factory=ScanSection)
    auth: AuthSection = Field(default_factory=AuthSection)
    boundary: list[BoundaryOverride] = Field(default_factory=list)
    rule: list[Rule] = Field(default_factory=list)


def load(root: Path) -> Config:
    path = root / CONFIG_FILE
    if not path.exists():
        return Config()
    with path.open("rb") as f:
        return Config.model_validate(tomllib.load(f))
