"""MkDocs hooks for the writeskew docs site (task S4-E-01).

Three jobs, so the docs never hold a second copy of anything:

1. Brand files. The tokens, fonts and mark live in design/ and site/. They are added to the
   build from there, not copied into docs/.
2. Includes. `<!-- include: CONTRIBUTING.md -->` puts a repository file into a page (its first
   heading is dropped; the page has its own). `<!-- cli-reference -->` writes the CLI reference
   from the real Typer app, so it always matches `writeskew --help`.
   `<!-- explain-fix: limit_overrun column=stock read_line=23 -->` puts the "How to fix" and
   "Fix example" of an explanation template (src/writeskew/output/explain/) into a page, with
   its placeholders filled in, so the docs give the same advice as the report (S4-E-02).
3. Links. A relative link to a file outside docs/ (../src/writeskew/core/models.py) becomes a
   link to that file on GitHub, so the PRD, ADRs and included files can link to code and
   `mkdocs build --strict` still passes. Links between docs pages stay as they are, so
   --strict still catches a broken one.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import Path
from typing import Any

from mkdocs.structure.files import File, Files
from mkdocs.structure.pages import Page

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs"
GITHUB = "https://github.com/writeskew/writeskew"

# Served path in the site -> source file in the repository.
BRAND_FILES = {
    "assets/tokens.css": "design/tokens.css",
    "assets/brand/mark.svg": "design/brand/mark.svg",
    "assets/brand/mark-dark.svg": "design/brand/mark-dark.svg",
    "assets/brand/favicon.svg": "site/favicon.svg",
    "assets/brand/favicon-32.png": "site/favicon-32.png",
    "assets/brand/apple-touch-icon.png": "site/apple-touch-icon.png",
    **{
        f"assets/fonts/{f}": f"site/fonts/{f}"
        for f in (
            "next-400.woff2",
            "next-700.woff2",
            "next-800.woff2",
            "mono-400.woff2",
            "mono-700.woff2",
        )
    },
}

INCLUDE = re.compile(r"^<!-- include: (?P<path>[^ ]+) -->$", re.M)
CLI = "<!-- cli-reference -->"
EXPLAIN_FIX = re.compile(r"^<!-- explain-fix: (?P<cls>\w+)(?P<values>(?: \w+=\S+)*) -->$", re.M)
EXPLAIN = REPO / "src" / "writeskew" / "output" / "explain"
MD_LINK = re.compile(r"(?P<pre>!?\[[^\]]*\]\()(?P<target>[^)\s]+)(?P<post>(?:\s+\"[^\"]*\")?\))")
SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)


def on_files(files: Files, config: Any) -> Files:
    for uri, src in BRAND_FILES.items():
        files.append(File.generated(config, uri, abs_src_path=str(REPO / src)))
    return files


def on_page_markdown(markdown: str, page: Page, config: Any, files: Files) -> str:
    page_dir = (DOCS / page.file.src_uri).parent

    def include(match: re.Match[str]) -> str:
        source = REPO / match["path"]
        text = source.read_text()
        text = re.sub(r"\A# .*\n+", "", text)  # the page has its own title
        return relink(text, source.parent, page_dir)

    markdown = INCLUDE.sub(include, markdown)
    markdown = EXPLAIN_FIX.sub(
        lambda m: explain_fix(m["cls"], dict(v.split("=", 1) for v in m["values"].split())),
        markdown,
    )
    if CLI in markdown:
        markdown = markdown.replace(CLI, cli_reference())
    return relink(markdown, page_dir, page_dir)


def explain_fix(cls: str, values: dict[str, str]) -> str:
    """The fix sections of one explanation template, filled in, as page Markdown."""
    text = (EXPLAIN / f"{cls}.md").read_text()
    sections = dict(re.findall(r"^## (.+?)\n(.*?)(?=^## |\Z)", text, re.M | re.S))
    out = sections["How to fix"].strip() + "\n\n" + sections["Fix example"].strip() + "\n"
    needed = set(re.findall(r"\{(\w+)\}", out))
    if needed - values.keys():
        raise ValueError(f"explain-fix {cls}: give a value for {sorted(needed - values.keys())}")
    return out.format(**values) if needed else out


def relink(text: str, written_in: Path, served_from: Path) -> str:
    """Point each relative link at the right place, as seen from the page that shows it."""

    def fix(m: re.Match[str]) -> str:
        target = m["target"]
        if SCHEME.match(target) or target.startswith(("#", "/")):
            return m[0]
        path, _, fragment = target.partition("#")
        resolved = (written_in / path).resolve()
        if not path or not resolved.exists():
            return m[0]  # leave it alone; --strict reports it if it is a docs link
        anchor = f"#{fragment}" if fragment else ""
        if resolved.is_relative_to(DOCS) and resolved.suffix == ".md":
            rel = posixpath.relpath(resolved.as_posix(), served_from.as_posix())
            return f"{m['pre']}{rel}{anchor}{m['post']}"
        if resolved.is_relative_to(REPO) and not resolved.is_relative_to(DOCS):
            kind = "tree" if resolved.is_dir() else "blob"
            rel = resolved.relative_to(REPO).as_posix()
            return f"{m['pre']}{GITHUB}/{kind}/main/{rel}{anchor}{m['post']}"
        return m[0]

    return MD_LINK.sub(fix, text)


def not_built(cmd: Any) -> str | None:
    """The task ID when the whole command is still `_todo("<command>", "<task>")`.

    Only the first statement counts: `scan` calls _todo for one option, and is built.
    """
    import ast
    import inspect
    import textwrap

    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(cmd.callback)))
    except (OSError, TypeError, SyntaxError):
        return None
    body = tree.body[0].body  # type: ignore[attr-defined]
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]  # the docstring
    first = body[0] if body else None
    if (
        isinstance(first, ast.Expr)
        and isinstance(first.value, ast.Call)
        and getattr(first.value.func, "id", None) == "_todo"
        and len(first.value.args) == 2
        and isinstance(first.value.args[1], ast.Constant)
    ):
        return str(first.value.args[1].value)
    return None


def cli_reference() -> str:
    """Markdown for every public command, read from the Typer app itself."""
    import typer

    from writeskew.cli import app

    root = typer.main.get_command(app)
    ctx = typer.Context(root, info_name="writeskew")
    out: list[str] = []
    for name in root.list_commands(ctx):
        cmd = root.get_command(ctx, name)
        if cmd is None or cmd.hidden or name.startswith("_"):
            continue
        sub = typer.Context(cmd, info_name=name, parent=ctx)
        usage = " ".join(cmd.collect_usage_pieces(sub))
        out += [f"## `writeskew {name}`", "", (cmd.help or "").strip().split("\n\n")[0], ""]
        task = not_built(cmd)
        if task:
            out += [
                '!!! warning "Not built yet"',
                f"    This command is planned for v0.1 and is being built in task {task}. "
                "Today it prints a note and exits.",
                "",
            ]
        out += ["```text", f"writeskew {name} {usage}".rstrip(), "```", ""]
        rows = []
        for p in cmd.params:
            if getattr(p, "hidden", False):
                continue
            # Typer ships its own copy of click, so ask the parameter what it is.
            option = getattr(p, "param_type_name", "") == "option"
            label = ", ".join(f"`{o}`" for o in p.opts) if option else f"`{p.name.upper()}`"
            default = p.default
            if (option and getattr(p, "is_flag", False)) or default in ((), [], None):
                default = None
            text = getattr(p, "help", None) or ""
            shown = f"`{default}`" if default is not None else ""
            rows.append(f"| {label} | {text} | {shown} |")
        if rows:
            out += ["| Option | What it does | Default |", "|---|---|---|", *rows, ""]
    return "\n".join(out)
