"""Automatic startup hook for writeskew tracing inside the app container."""

from __future__ import annotations

import os
import sys

_TRACE_DIR = os.environ.get("WRITESKEW_TRACE_DIR")

if _TRACE_DIR:
    try:
        try:
            from writeskew.agent import hook
        except ImportError:
            import hook  # type: ignore

        hook.install()
    except Exception as err:
        sys.stderr.write(f"writeskew agent: failed to install hook: {err}\n")
