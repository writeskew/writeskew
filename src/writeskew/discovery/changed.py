"""Git diff route filtering for `writeskew scan --changed` (FR-6, S4-A-90)."""

from __future__ import annotations

import ast
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from writeskew.core.models import CallSite, RequestTrace, Target

_RE_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_BASE_CANDIDATES = ("origin/main", "main", "HEAD~1")


def _run_git(repo_dir: Path, args: list[str]) -> str | None:
    """Run a git subcommand in repo_dir, returning stdout or None on failure."""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def resolve_merge_base(repo_dir: Path, base_ref: str | None = None) -> str | None:
    """Resolve the merge base commit against origin/main (or fallback base refs)."""
    candidates = (base_ref,) if base_ref else _BASE_CANDIDATES
    for ref in candidates:
        out = _run_git(repo_dir, ["merge-base", "HEAD", ref])
        if out and out.strip():
            return out.strip()
    return None


def parse_unified_diff_ranges(diff_text: str) -> dict[str, list[tuple[int, int]]]:
    """Parse `git diff -U0` output into {posix_path: [(start_line, end_line), ...]}."""
    ranges: dict[str, list[tuple[int, int]]] = {}
    current_file: str | None = None

    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            path_part = line[4:].strip()
            if path_part == "/dev/null":
                current_file = None
                continue
            if path_part.startswith("b/"):
                path_part = path_part[2:]
            current_file = path_part.replace("\\", "/")
            ranges.setdefault(current_file, [])
        elif line.startswith("@@ ") and current_file is not None:
            match = _RE_HUNK.match(line)
            if match:
                start = int(match.group(1))
                count = int(match.group(2)) if match.group(2) is not None else 1
                if count == 0:
                    # Deletion at line `start`: include surrounding context line
                    ranges[current_file].append((max(1, start), max(1, start)))
                else:
                    ranges[current_file].append((start, start + count - 1))

    return ranges


def changed_line_ranges(
    repo_dir: Path,
    base_ref: str | None = None,
) -> dict[str, list[tuple[int, int]]]:
    """Return changed file paths and 1-based line ranges against merge-base (`--diff-filter=AM`).

    Includes committed branch differences as well as staged/untracked/modified working-tree files
    when comparing against merge-base.
    """
    base = resolve_merge_base(repo_dir, base_ref=base_ref)
    if base is None:
        return {}

    name_out = _run_git(repo_dir, ["diff", "--name-only", "--diff-filter=AM", base])
    if name_out is None:
        return {}

    changed_files = {
        line.strip().replace("\\", "/") for line in name_out.splitlines() if line.strip()
    }
    if not changed_files:
        return {}

    diff_out = _run_git(repo_dir, ["diff", "-U0", "--diff-filter=AM", base])
    if diff_out is None:
        return {f: [] for f in sorted(changed_files)}

    parsed = parse_unified_diff_ranges(diff_out)
    return {f: parsed.get(f, []) for f in sorted(changed_files)}


def _enclosing_func_span(file_path: Path, line: int) -> tuple[int, int] | None:
    """Return (start_lineno, end_lineno) of the innermost def/async def enclosing `line`."""
    try:
        source = file_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        return None

    best: tuple[int, int] | None = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = node.lineno
            end = getattr(node, "end_lineno", None) or start
            if start <= line <= end and (best is None or (end - start) < (best[1] - best[0])):
                best = (start, end)
    return best


def _call_site_changed(
    site: CallSite,
    changed: dict[str, list[tuple[int, int]]],
    app_dir: Path | None = None,
) -> bool:
    """True if a CallSite lies inside a changed file's diff lines or changed enclosing function."""
    norm_file = site.file.replace("\\", "/").lstrip("./")
    matched_ranges: list[tuple[int, int]] | None = None

    if norm_file in changed:
        matched_ranges = changed[norm_file]
    else:
        for ch_path, ch_ranges in changed.items():
            if ch_path.endswith(f"/{norm_file}") or norm_file.endswith(f"/{ch_path}"):
                matched_ranges = ch_ranges
                norm_file = ch_path
                break

    if matched_ranges is None:
        return False
    if not matched_ranges:
        return True

    # Check if the call site line itself falls in a changed hunk
    for start, end in matched_ranges:
        if start <= site.line <= end:
            return True

    # Check if any changed hunk intersects the enclosing handler/service function
    if app_dir is not None:
        candidate_file = app_dir / site.file
        if not candidate_file.is_file():
            candidate_file = app_dir / norm_file
        span = _enclosing_func_span(candidate_file, site.line)
        if span is not None:
            fn_start, fn_end = span
            for start, end in matched_ranges:
                if start <= fn_end and end >= fn_start:
                    return True

    return False


def filter_targets_by_changed(
    targets: Sequence[Target],
    traces: Sequence[RequestTrace],
    changed: dict[str, list[tuple[int, int]]],
    *,
    app_dir: Path | None = None,
) -> list[Target]:
    """Keep only Targets whose trace call sites touch a changed file or function (FR-6)."""
    if not changed:
        return []

    trace_map = {t.route: t for t in traces}
    kept: list[Target] = []

    for target in targets:
        sites: list[CallSite] = []
        if target.read_site is not None:
            sites.append(target.read_site)
        if target.write_site is not None:
            sites.append(target.write_site)
        tr = trace_map.get(target.route.key)
        if tr is not None:
            for ev in tr.events:
                if ev.call_site is not None:
                    sites.append(ev.call_site)

        if any(_call_site_changed(site, changed, app_dir=app_dir) for site in sites):
            kept.append(target)

    return kept


__all__ = [
    "changed_line_ranges",
    "filter_targets_by_changed",
    "parse_unified_diff_ranges",
    "resolve_merge_base",
]
