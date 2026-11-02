"""S1-C-01 acceptance: execution/ uses only the standard library (plus writeskew's own contracts).

The burst engine runs in the driver container next to the app; keeping it stdlib-only keeps
that image small and its timing free of third-party layers.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

EXECUTION = Path(__file__).parents[2] / "src" / "writeskew" / "execution"


def imported_top_level_modules(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_execution_imports_only_the_standard_library_and_writeskew() -> None:
    allowed = set(sys.stdlib_module_names) | {"writeskew"}
    files = sorted(EXECUTION.glob("*.py"))
    assert files, f"no modules found in {EXECUTION}"
    bad = {
        f"{f.name}: {name}"
        for f in files
        for name in imported_top_level_modules(f)
        if name not in allowed
    }
    assert not bad, f"non-stdlib imports in execution/: {sorted(bad)}"
