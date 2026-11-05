"""Lane A (Tejas): map the app, trace a dry run, find read-then-write targets. FR-1..6, FR-20."""

from typing import TYPE_CHECKING, Any

from .openapi import fetch_openapi, routes_from_openapi

if TYPE_CHECKING:
    from .dryrun import dry_run as dry_run
else:

    def dry_run(*args: Any, **kwargs: Any) -> Any:
        from .dryrun import dry_run as _dry_run

        return _dry_run(*args, **kwargs)


__all__ = ["dry_run", "fetch_openapi", "routes_from_openapi"]
