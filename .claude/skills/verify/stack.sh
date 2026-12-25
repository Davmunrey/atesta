#!/usr/bin/env bash
# The whole console on synthetic data, for the verify skill: throwaway Postgres, fake Cognito,
# API, static web export and the demo organization. Local only; it never touches port 5432.
# ATESTA_VERIFY_POSTGRES_IMAGE names another Postgres image, for where Docker Hub is not reachable.
# Usage: stack.sh up [--chat] | down | status
#   It always starts a stand-in for the provider of AI drafts (http://localhost:9200): no model.
#   --chat also starts the worker and the simulator of Slack and Teams (http://localhost:9100)
#   COMPANY_SIGN_IN=1 before it adds a stand-in for Microsoft and Google sign-in on port 9002.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
STATE="$ROOT/.atesta-dev/verify"
CONTAINER=atesta-verify-postgres
PG_PORT=55432
ADMIN="postgresql+psycopg://postgres@127.0.0.1:$PG_PORT"
IMAGE=${ATESTA_VERIFY_POSTGRES_IMAGE:-$(sed -n 's/^ *image: \(postgres:.*\)$/\1/p' "$ROOT/compose.yaml")}

down() {
  for name in worker chat web api ai company cognito; do
    [ -f "$STATE/$name.pid" ] || continue
    # set -m made each service a process group, so its children stop with it.
    kill -- "-$(cat "$STATE/$name.pid")" 2>/dev/null || true
    rm -f "$STATE/$name.pid"
  done
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
}

start() { # name, url to wait for, command...
  local name=$1 url=$2
  shift 2
  set -m # its own process group; macOS has no setsid
  "$@" >"$STATE/$name.log" 2>&1 </dev/null &
  echo $! >"$STATE/$name.pid"
  set +m
  for _ in $(seq 60); do
    curl -fs -o /dev/null "$url" && return
    kill -0 "$(cat "$STATE/$name.pid")" 2>/dev/null || break
    sleep 0.5
  done
  echo "$name did not start:" >&2
  tail -20 "$STATE/$name.log" >&2
  return 1
}

up() {
  docker info >/dev/null 2>&1 || { echo "Docker is not running" >&2; exit 1; }
  [ -f "$ROOT/apps/web/out/index.html" ] || { echo "run pnpm --dir apps/web build first" >&2; exit 1; }
  down
  for port in 3000 8000 9000 9002 9100 9200; do
    if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
      echo "port $port is in use by something this script did not start" >&2
      exit 1
    fi
  done
  mkdir -p "$STATE/evidence"
  trap 'down' ERR
  cd "$ROOT"

  docker run -d --name "$CONTAINER" -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=atesta_dev \
    -p "127.0.0.1:$PG_PORT:5432" "$IMAGE" >/dev/null
  for _ in $(seq 60); do
    docker exec "$CONTAINER" pg_isready -q -h 127.0.0.1 -U postgres && break
    sleep 0.5
  done
  export ATESTA_ENV=local ATESTA_DB_SSLMODE=disable ATESTA_CATALOG_INCLUDE_DRAFTS=true
  export ATESTA_MIGRATION_DATABASE_URL="$ADMIN/atesta_dev" ATESTA_MIGRATION_ROLE=atesta_owner
  docker exec -i "$CONTAINER" psql -q -v ON_ERROR_STOP=1 -U postgres atesta_dev \
    <apps/api/migrations/bootstrap.sql
  docker exec "$CONTAINER" psql -q -U postgres atesta_dev \
    -c "ALTER ROLE atesta_app LOGIN PASSWORD 'local-only'"
  uv run alembic -c apps/api/alembic.ini upgrade head >"$STATE/migrate.log" 2>&1
  uv run python -m apps.api.devtools.preview_catalog --import >"$STATE/catalog.log"
  unset ATESTA_MIGRATION_DATABASE_URL ATESTA_MIGRATION_ROLE

  start cognito http://localhost:9000/.well-known/jwks.json \
    uv run python apps/api/devtools/fake_cognito.py
  set -a
  # shellcheck source=/dev/null
  . apps/api/.env.example
  set +a
  export ATESTA_DATABASE_URL="postgresql+psycopg://atesta_app:local-only@127.0.0.1:$PG_PORT/atesta_dev"
  export ATESTA_EVIDENCE_STORE=local ATESTA_EVIDENCE_STORE_DIR="$STATE/evidence"
  # The keys of connected applications: outside the repository, as the store requires.
  export ATESTA_CREDENTIAL_STORE=local ATESTA_SCAN_CREDENTIALS_DIR="${TMPDIR:-/tmp}/atesta-verify-keys"
  ATESTA_SESSION_KEY=$(head -c 32 /dev/urandom | base64)
  ATESTA_WEBHOOK_KEY=$(head -c 32 /dev/urandom | base64)
  ATESTA_DOSSIER_KEY=$(head -c 32 /dev/urandom | base64)
  ATESTA_NOTIFICATIONS_KEY=$(head -c 32 /dev/urandom | base64)
  export ATESTA_SESSION_KEY ATESTA_WEBHOOK_KEY ATESTA_DOSSIER_KEY ATESTA_NOTIFICATIONS_KEY
  if [ "${COMPANY_SIGN_IN:-}" = 1 ]; then
    start company http://localhost:9002/oauth2/v3/certs \
      uv run python apps/api/devtools/fake_company_idp.py
    set -a
    eval "$(uv run python apps/api/devtools/fake_company_idp.py --env)"
    set +a
  fi
  start ai http://localhost:9200/ uv run python apps/api/devtools/fake_ai.py
  eval "$(uv run python apps/api/devtools/fake_ai.py --env)"
  if [ "$CHAT" = --chat ]; then
    uv run python apps/api/devtools/fake_chat.py --env >"$STATE/chat.env"
    # shellcheck source=/dev/null
    . "$STATE/chat.env"
    rm "$STATE/chat.env"
    start chat http://localhost:9100/ uv run python apps/api/devtools/fake_chat.py
    # The worker has no address to wait for: the simulator's stands in, and its log says more.
    start worker http://localhost:9100/ uv run python -m atesta_worker
  fi
  start api http://localhost:8000/health \
    uv run uvicorn atesta_api.main:app --port 8000 --no-access-log
  cd apps/web
  NO_REFERRER=/invite,/training,/report,/unsubscribe,/supplier-questionnaire,/evidence start web http://localhost:3000/ \
    node node_modules/@atesta/ui/scripts/serve.mjs
  node scripts/demo-seed.ts
}

status() {
  for name in cognito company ai api web chat worker; do
    if [ -f "$STATE/$name.pid" ] && kill -0 "$(cat "$STATE/$name.pid")" 2>/dev/null; then
      echo "$name running"
    else
      echo "$name stopped"
    fi
  done
  docker ps --filter "name=$CONTAINER" --format 'postgres {{.Status}}'
}

CHAT=${2:-}
case "${1:-}" in
  up) up ;;
  down) down ;;
  status) status ;;
  *) echo "usage: stack.sh up [--chat] | down | status" >&2; exit 2 ;;
esac
