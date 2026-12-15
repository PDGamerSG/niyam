#!/usr/bin/env bash
# Run every check CI runs, from a clean checkout, in one command:
#
#   scripts/verify.sh
#   SKIP_DOCKER=1 scripts/verify.sh
#
# Needs Python 3.12 with uv, Node 22 with pnpm 10, and Docker. No API key is
# needed: the unit tests use fakes, and the image starts with .env.example.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

step() { printf '\n==> %s\n' "$*"; }
pass() { printf 'PASS  %s\n' "$*"; }

step "Install the Python package with the dev extras"
[ -d .venv ] || uv venv --python 3.12
uv pip install -q -e ".[dev]"
pass "install"

step "Lint"
uv run ruff check src tests
pass "lint"

step "Tests"
uv run pytest -q
pass "tests"

step "Web app: lint, typecheck and build"
(cd web && pnpm install --frozen-lockfile && pnpm lint && pnpm build)
pass "web"

if [ "${SKIP_DOCKER:-0}" != "1" ]; then
  step "Docker image builds and serves /health"
  docker build -q -t niyam:verify .
  docker rm -f niyam-verify >/dev/null 2>&1 || true
  docker run -d --name niyam-verify --env-file .env.example -p 18080:8080 niyam:verify >/dev/null
  trap 'docker rm -f niyam-verify >/dev/null 2>&1 || true' EXIT
  ok=0
  for _ in $(seq 1 90); do
    if curl -sf http://localhost:18080/health; then ok=1; break; fi
    sleep 2
  done
  [ "$ok" = 1 ] || { docker logs niyam-verify; exit 1; }
  echo
  pass "docker /health"
fi

printf '\nAll checks passed.\n'
