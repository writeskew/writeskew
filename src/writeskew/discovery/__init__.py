"""Lane A (Tejas): map the app, trace a dry run, find read-then-write targets. FR-1..6, FR-20."""

from .openapi import fetch_openapi, routes_from_openapi

__all__ = ["fetch_openapi", "routes_from_openapi"]
