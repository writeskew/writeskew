# One entry point for people and agents. Every target works on Linux and macOS.
# Windows: use WSL2.
.DEFAULT_GOAL := help
UV ?= uv

.PHONY: help setup check lint fmt test test-docker scrum-check calendar today spike-up spike-gate spike-doctor spike-down

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

setup: ## Create .venv and install writeskew + dev tools (needs uv)
	$(UV) sync

check: lint test scrum-check ## Everything CI runs. Must pass before every PR.

lint: ## Ruff lint and format check
	$(UV) run ruff check .
	$(UV) run ruff format --check .

fmt: ## Auto-fix lint and format
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

test: ## Unit tests (no Docker needed)
	$(UV) run pytest -m "not docker"

test-docker: ## Tests that need Docker (sandbox, e2e)
	$(UV) run pytest -m docker

scrum-check: ## Validate team, sprints and tasks
	$(UV) run python scripts/scrum.py check

calendar: ## Regenerate scrum/CALENDAR.md and scrum/members/*.md
	$(UV) run python scripts/scrum.py calendar

today: ## Show today's task. Usage: make today WHO=tejas
	$(UV) run python scripts/scrum.py today --member $(WHO)

APP ?= racebench/apps/bookshop/planted
spike-up: ## Week 1 spike: start APP in the sandbox
	spike/ws up $(APP)
spike-gate: ## Week 1 spike: run the burst gate (pass ARGS="--n 2")
	spike/ws gate $(APP) $(ARGS)
spike-doctor: ## Week 1 spike: egress + worker check
	spike/ws doctor $(APP)
spike-down: ## Week 1 spike: stop and remove
	spike/ws down $(APP)
