"""Lane B (Pawan): Docker sandbox, snapshot/restore, seeding, identities, stubs, doctor.

FR-7..11.
"""

from .compose import DockerSandbox
from .guard import OutsideSandboxError, assert_inside_sandbox, connect
from .snapshot import filter_user_tables, is_snapshot_table

__all__ = [
    "DockerSandbox",
    "OutsideSandboxError",
    "assert_inside_sandbox",
    "connect",
    "filter_user_tables",
    "is_snapshot_table",
]
