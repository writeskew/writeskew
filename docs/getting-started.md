# Getting started

!!! note "This page is being written"
    The full walkthrough, with every command tested, comes in task S4-E-02. Until then: you need Docker with Compose v2 and [uv](https://docs.astral.sh/uv/), and the steps are below.

```bash
git clone https://github.com/writeskew/writeskew && cd writeskew
uv sync
uv run writeskew doctor
uv run writeskew scan racebench/apps/bookshop/planted
uv run writeskew report racebench/apps/bookshop/planted --open
```
