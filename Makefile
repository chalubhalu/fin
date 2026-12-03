# Fin — Local-First Development & Verification Runner
SHELL := /bin/sh
ifneq ($(wildcard /opt/homebrew/bin),)
export PATH := /opt/homebrew/opt/node@22/bin:/opt/homebrew/opt/python@3.12/libexec/bin:/opt/homebrew/bin:/usr/local/bin:$(PATH)
endif

HOST ?= 127.0.0.1
PORT ?= 8420

.PHONY: help check-tools setup dev-backend dev-frontend build-frontend run test test-backend test-frontend test-qa test-invariants security-scan

help:
	@echo "Fin Local-First Targets:"
	@echo "  make check-tools     Verify python3.12, sqlcipher, uv, node, pnpm, gitleaks"
	@echo "  make setup           Install backend (uv sync) and frontend (pnpm install) dependencies"
	@echo "  make dev-backend     Run FastAPI backend on $(HOST):$(PORT) with reload"
	@echo "  make dev-frontend    Run Vite frontend dev server on $(HOST) (proxies /api to 127.0.0.1:$(PORT))"
	@echo "  make build-frontend  Build static SPA into frontend/dist"
	@echo "  make run             Build frontend and serve full app on http://$(HOST):$(PORT)"
	@echo "  make test            Run backend, frontend, and QA verification suites"
	@echo "  make test-invariants Run cross-surface financial & math invariant suite"
	@echo "  make security-scan   Run gitleaks + gitignore hygiene checks"

check-tools:
	@for cmd in python3.12 sqlcipher uv node pnpm gitleaks; do \
		which $$cmd >/dev/null 2>&1 || { echo "MISSING: $$cmd"; exit 1; }; \
		echo "OK: $$cmd -> $$(which $$cmd)"; \
	done

setup:
	cd backend && uv sync --frozen
	cd frontend && pnpm install --frozen-lockfile

dev-backend:
	@pids=$$(lsof -t -iTCP:$(PORT) -sTCP:LISTEN 2>/dev/null); [ -n "$$pids" ] && kill -9 $$pids || true
	cd backend && FIN_HOST=$(HOST) FIN_PORT=$(PORT) uv run uvicorn app.main:app --host $(HOST) --port $(PORT) --reload

dev-frontend:
	cd frontend && pnpm dev --host $(HOST)

build-frontend:
	cd frontend && pnpm install --frozen-lockfile && pnpm build

run: build-frontend
	@pids=$$(lsof -t -iTCP:$(PORT) -sTCP:LISTEN 2>/dev/null); [ -n "$$pids" ] && kill -9 $$pids || true
	cd backend && FIN_HOST=$(HOST) FIN_PORT=$(PORT) uv run uvicorn app.main:app --host $(HOST) --port $(PORT)

test-backend:
	cd backend && uv run pytest

test-frontend:
	cd frontend && pnpm test

test-qa:
	cd backend && uv run pytest ../tests

test-invariants:
	cd backend && uv run pytest ../tests/invariants/

test: test-backend test-frontend test-qa

security-scan:
	gitleaks detect --source . --verbose
	@for f in .env fin.db vault.sqlcipher vault.key.json chase.csv key.pem logs/app.log; do \
		git check-ignore -q "$$f" || { echo "NOT IGNORED: $$f"; exit 1; }; \
	done
	@echo "OK: all sensitive sample paths ignored"
