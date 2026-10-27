"""Public pytest helpers used by generated tests (PRD, "Generated regression test").

    from writeskew.testing import burst, one_at_a_time, same_result

Built by task S3-D-01 (lane D) on top of the lane C engine. Until then, importing works
and calling raises NotImplementedError with the task ID.
"""

from __future__ import annotations

from typing import Any

__all__ = ["burst", "one_at_a_time", "same_result"]


def one_at_a_time(app_client: Any, request: tuple, n: int, db: Any) -> Any:
    raise NotImplementedError("writeskew.testing.one_at_a_time: task S3-D-01")


def burst(app_client: Any, request: tuple, n: int, db: Any, attempts: int = 10) -> Any:
    raise NotImplementedError("writeskew.testing.burst: task S3-D-01")


def same_result(serial: Any, together: Any, compare: list[str]) -> bool:
    raise NotImplementedError("writeskew.testing.same_result: task S3-D-01")
