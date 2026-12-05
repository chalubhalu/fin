#!/usr/bin/env bash
# =============================================================================
# Fin - Personal Wealth — One-Click Local Setup & Launcher (macOS & Linux)
# Starts the encrypted local-first Fin - Personal Wealth backend + built SPA on 127.0.0.1:8420
# =============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

# Include common Homebrew / uv / local bin locations
for extra_bin in \
  "$HOME/.local/bin" \
  "$HOME/.cargo/bin" \
  "/opt/homebrew/opt/node@22/bin" \
  "/opt/homebrew/opt/python@3.12/libexec/bin" \
  "/opt/homebrew/bin" \
  "/usr/local/bin"; do
  if [ -d "$extra_bin" ] && [[ ":$PATH:" != *":$extra_bin:"* ]]; then
    export PATH="$extra_bin:$PATH"
  fi
done

FORCE_BUILD=0
NO_BROWSER=0
NO_AI=0
CHECK_ONLY=0
CLI_HOST=""
CLI_PORT=""

usage() {
  cat <<'EOF'
Usage: ./start.sh [options]

Options:
  --build        Force backend dependency sync and frontend production rebuild
  --no-browser   Do not automatically open the browser when ready
  --no-ai        Skip automatic local Ollama / Gemma 4 E4B setup
  --host HOST    Override FIN_HOST (default: 127.0.0.1)
  --port PORT    Override FIN_PORT (default: 8420)
  --check        Verify prerequisites and environment without starting the server
  -h, --help     Show this help message
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --build)
      FORCE_BUILD=1
      shift
      ;;
    --no-browser)
      NO_BROWSER=1
      shift
      ;;
    --no-ai)
      NO_AI=1
      shift
      ;;
    --host)
      [ "$#" -ge 2 ] || { echo "Error: --host requires a value" >&2; exit 2; }
      CLI_HOST="$2"
      shift 2
      ;;
    --port)
      [ "$#" -ge 2 ] || { echo "Error: --port requires a value" >&2; exit 2; }
      CLI_PORT="$2"
      shift 2
      ;;
    --check)
      CHECK_ONLY=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

log() {
  printf '[fin] %s\n' "$*"
}

fail() {
  printf '[fin] ERROR: %s\n' "$*" >&2
  exit 1
}

# --- 1. Prerequisite checks: uv & Node.js >= 20 ---
if ! command -v uv >/dev/null 2>&1; then
  echo "[fin] 'uv' is required to run Fin's Python backend." >&2
  if [ "$(uname -s)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
    echo "      Install with: brew install uv   (or: curl -LsSf https://astral.sh/uv/install.sh | sh)" >&2
  else
    echo "      Install with: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
  fi
  exit 1
fi

if ! command -v node >/dev/null 2>&1; then
  echo "[fin] Node.js (>= 20) is required to build Fin's frontend." >&2
  if [ "$(uname -s)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
    echo "      Install with: brew install node@22" >&2
  else
    echo "      Install Node.js 20+ from https://nodejs.org/ (or: curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt-get install -y nodejs)" >&2
  fi
  exit 1
fi

NODE_RAW="$(node -v 2>/dev/null || echo "v0")"
NODE_MAJOR="${NODE_RAW#v}"
NODE_MAJOR="${NODE_MAJOR%%.*}"
if ! [[ "$NODE_MAJOR" =~ ^[0-9]+$ ]] || [ "$NODE_MAJOR" -lt 20 ]; then
  fail "Node.js >= 20 is required (found ${NODE_RAW}). Upgrade Node.js (e.g. brew install node@22 or nvm install 22)."
fi

# --- 2. Environment file (.env.example -> .env) ---
if [ ! -f "$ROOT_DIR/.env" ] && [ -f "$ROOT_DIR/.env.example" ]; then
  cp "$ROOT_DIR/.env.example" "$ROOT_DIR/.env"
  log "Created .env from .env.example"
fi

# Load non-comment KEY=VALUE pairs from .env without overriding exported env vars
if [ -f "$ROOT_DIR/.env" ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line#"${line%%[![:space:]]*}"}"
    [ -z "$line" ] && continue
    [[ "$line" == \#* ]] && continue
    [[ "$line" == *=* ]] || continue
    key="${line%%=*}"
    val="${line#*=}"
    key="${key%"${key##*[![:space:]]}"}"
    [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    if [ -z "${!key+x}" ]; then
      # Strip optional surrounding single/double quotes
      if [[ "$val" =~ ^\"(.*)\"$ ]]; then
        val="${BASH_REMATCH[1]}"
      elif [[ "$val" =~ ^\'(.*)\'$ ]]; then
        val="${BASH_REMATCH[1]}"
      fi
      export "$key=$val"
    fi
  done < "$ROOT_DIR/.env"
fi

[ -n "$CLI_HOST" ] && export FIN_HOST="$CLI_HOST"
[ -n "$CLI_PORT" ] && export FIN_PORT="$CLI_PORT"
export FIN_HOST="${FIN_HOST:-127.0.0.1}"
export FIN_PORT="${FIN_PORT:-8420}"
export FIN_DEPLOYMENT_MODE="${FIN_DEPLOYMENT_MODE:-local}"
export FIN_SKIP_LOCAL_AI="${FIN_SKIP_LOCAL_AI:-0}"

DISPLAY_HOST="$FIN_HOST"
if [ "$DISPLAY_HOST" = "0.0.0.0" ] || [ "$DISPLAY_HOST" = "::" ]; then
  DISPLAY_HOST="127.0.0.1"
fi
APP_URL="http://${DISPLAY_HOST}:${FIN_PORT}"
HEALTH_URL="http://127.0.0.1:${FIN_PORT}/api/v1/health"

if [ "$CHECK_ONLY" -eq 1 ]; then
  log "Checks passed: uv=$(command -v uv), node=${NODE_RAW}, target=${APP_URL}"
  exit 0
fi

# --- 3. Backend & Frontend dependencies + static build ---
if [ "$FORCE_BUILD" -eq 1 ] || [ ! -d "$ROOT_DIR/backend/.venv" ]; then
  log "Syncing Python backend dependencies with uv..."
  (cd "$ROOT_DIR/backend" && uv sync --frozen --no-dev)
fi

choose_pkg_mgr() {
  if command -v pnpm >/dev/null 2>&1; then
    echo "pnpm"
  elif command -v corepack >/dev/null 2>&1 && corepack pnpm --version >/dev/null 2>&1; then
    echo "corepack pnpm"
  elif command -v npm >/dev/null 2>&1; then
    echo "npm"
  else
    return 1
  fi
}

PKG_MGR="$(choose_pkg_mgr)" || fail "Neither pnpm nor npm was found alongside Node.js."

if [ "$FORCE_BUILD" -eq 1 ] || [ ! -d "$ROOT_DIR/frontend/node_modules" ]; then
  log "Installing frontend dependencies (${PKG_MGR})..."
  if [ "$PKG_MGR" = "npm" ]; then
    (cd "$ROOT_DIR/frontend" && npm install --no-audit --no-fund)
  else
    (cd "$ROOT_DIR/frontend" && $PKG_MGR install --frozen-lockfile)
  fi
fi

if [ "$FORCE_BUILD" -eq 1 ] || [ ! -f "$ROOT_DIR/frontend/dist/index.html" ]; then
  log "Building frontend production bundle into frontend/dist..."
  if [ "$PKG_MGR" = "npm" ]; then
    (cd "$ROOT_DIR/frontend" && npm run build)
  else
    (cd "$ROOT_DIR/frontend" && $PKG_MGR build)
  fi
fi

# --- 3b. Zero-setup local AI runtime (Ollama + Google Gemma 4 E4B) ---
ensure_local_gemma4() {
  if [ "$NO_AI" -eq 1 ] || [ "$FIN_SKIP_LOCAL_AI" = "1" ]; then
    log "Skipping local Gemma 4 E4B check (--no-ai / FIN_SKIP_LOCAL_AI=1)."
    return 0
  fi

  if ! command -v ollama >/dev/null 2>&1; then
    if [ "$(uname -s)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
      log "Installing Ollama via Homebrew for zero-setup Local AI (Gemma 4 E4B)..."
      brew install ollama >/dev/null 2>&1 || log "Note: Homebrew Ollama install skipped; Fin will use offline BM25 search."
    fi
  fi

  if ! command -v ollama >/dev/null 2>&1; then
    log "Ollama not found; Fin will use instant offline BM25 search until installed."
    return 0
  fi

  local ollama_ready=0
  if command -v curl >/dev/null 2>&1 && curl -sf "http://127.0.0.1:11434/api/tags" >/dev/null 2>&1; then
    ollama_ready=1
  else
    log "Starting local Ollama server on 127.0.0.1:11434..."
    nohup ollama serve >/dev/null 2>&1 &
    for _ in $(seq 1 15); do
      if command -v curl >/dev/null 2>&1 && curl -sf "http://127.0.0.1:11434/api/tags" >/dev/null 2>&1; then
        ollama_ready=1
        break
      fi
      sleep 0.4
    done
  fi

  if [ "$ollama_ready" -eq 1 ]; then
    if ! ollama list 2>/dev/null | grep -qE '^gemma4:e4b([[:space:]]|$)'; then
      log "Downloading Google Gemma 4 E4B (gemma4:e4b) in background for local document Q&A..."
      nohup ollama pull gemma4:e4b >/dev/null 2>&1 &
    else
      log "Local AI ready: Gemma 4 E4B (gemma4:e4b) on 127.0.0.1:11434"
    fi
  fi
}

ensure_local_gemma4

# --- 4. Start local Fin server & wait for /api/v1/health ---
health_check() {
  if command -v curl >/dev/null 2>&1; then
    curl -sf -H "Host: 127.0.0.1:${FIN_PORT}" "$HEALTH_URL" >/dev/null 2>&1
  else
    (cd "$ROOT_DIR/backend" && uv run --no-dev python -c "import urllib.request; req = urllib.request.Request('${HEALTH_URL}', headers={'Host': '127.0.0.1:${FIN_PORT}'}); urllib.request.urlopen(req, timeout=2)" >/dev/null 2>&1)
  fi
}

open_browser() {
  local url="$1"
  if [ "$NO_BROWSER" -eq 1 ]; then
    return 0
  fi
  case "$(uname -s)" in
    Darwin)
      open "$url" >/dev/null 2>&1 || true
      ;;
    Linux)
      if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$url" >/dev/null 2>&1 &
      fi
      ;;
  esac
}

if health_check; then
  log "Fin is already running at ${APP_URL}"
  open_browser "$APP_URL"
  exit 0
fi

log "Starting Fin server on ${FIN_HOST}:${FIN_PORT}..."
SERVER_PID=""
cleanup() {
  if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" >/dev/null 2>&1; then
    log "Stopping Fin server (PID ${SERVER_PID})..."
    kill -TERM "$SERVER_PID" >/dev/null 2>&1 || true
    wait "$SERVER_PID" >/dev/null 2>&1 || true
  fi
}
trap cleanup INT TERM

(
  cd "$ROOT_DIR/backend"
  exec uv run --no-dev uvicorn app.main:app --host "$FIN_HOST" --port "$FIN_PORT"
) &
SERVER_PID=$!

READY=0
for _ in $(seq 1 60); do
  if ! kill -0 "$SERVER_PID" >/dev/null 2>&1; then
    fail "Fin server exited unexpectedly during startup."
  fi
  if health_check; then
    READY=1
    break
  fi
  sleep 0.5
done

if [ "$READY" -ne 1 ]; then
  cleanup
  fail "Timed out waiting for ${HEALTH_URL}."
fi

log "Fin is ready at ${APP_URL} (Press Ctrl+C to stop)"
open_browser "$APP_URL"

wait "$SERVER_PID"
