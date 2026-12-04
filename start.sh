#!/usr/bin/env bash
# Start the entire local application with Docker Compose; compatible with macOS Bash 3.2.
set -Eeuo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$PROJECT_DIR/.env"
ACTION="${1:-start}"
PROJECT_NAME="interviewops"
START_COMMAND="start"
COMMAND_PREFIX=""
WEB_ORIGIN="http://localhost:3000"
API_ORIGIN="http://localhost:8000"
MINIO_CONSOLE="http://localhost:9001"

usage() {
  cat <<'USAGE'
Usage: ./start.sh COMMAND

  start   Build and start PostgreSQL, MinIO, API, worker, and frontend (default).
          Run database migrations and initialize storage before starting the app.
  demo         Start an isolated, credential-free demo on http://127.0.0.1:3100.
  demo-status  Show demo container status.
  demo-logs    Follow demo logs.
  demo-stop    Stop demo containers and keep the demo data.
  stop    Stop this project's containers; keep database and uploaded files.
  status  Show this project's container status.
  logs    Follow API, worker, and frontend logs (Ctrl+C exits the log viewer).
  restart-backend   Restart the existing API and worker containers.
  restart-frontend  Restart the existing frontend container.
  restart-worker    Restart only the existing background worker.
  rebuild-backend   Build backend images, migrate, and recreate API + worker.
  rebuild-frontend  Build and recreate only the frontend.

Requires Docker with the Compose plugin and a running Docker engine.
The standard stack uses root .env; demo commands use bundled demo settings.
Services run in the background. Use ./start.sh stop to stop them.
Run ./start.sh once before using targeted restart/rebuild commands.
Restart uses existing images/environment. Rebuild loads code and .env changes.
USAGE
}

if [[ $# -gt 1 ]]; then
  usage >&2
  exit 2
fi
case "$ACTION" in
  help|-h|--help) usage; exit 0 ;;
  demo|demo-status|demo-logs|demo-stop)
    ENV_FILE="$PROJECT_DIR/infra/demo.env"
    PROJECT_NAME="interviewops-demo"
    START_COMMAND="demo"
    COMMAND_PREFIX="demo-"
    WEB_ORIGIN="http://127.0.0.1:3100"
    API_ORIGIN="http://127.0.0.1:8100"
    MINIO_CONSOLE="http://127.0.0.1:9101"
    # Let the demo file supply the Compose variables even from a live development shell.
    unset NEXT_PUBLIC_API_URL POSTGRES_PORT WEB_HOST_PORT API_HOST_PORT \
      MINIO_HOST_PORT MINIO_CONSOLE_HOST_PORT POSTGRES_PASSWORD S3_ACCESS_KEY S3_SECRET_KEY
    ACTION="${ACTION#demo-}"
    if [[ "$ACTION" == demo ]]; then ACTION=start; fi
    ;;
  start|stop|status|logs|restart-backend|restart-frontend|restart-worker|rebuild-backend|rebuild-frontend) ;;
  *) printf 'Unknown command: %s\n' "$ACTION" >&2; usage >&2; exit 2 ;;
esac

if ! command -v docker >/dev/null 2>&1; then
  printf 'Docker is required. Install Docker Desktop, open it, then run this script again.\n' >&2
  exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
  printf 'Docker Compose is required. Enable/update the Compose plugin in Docker Desktop.\n' >&2
  exit 1
fi
if [[ ! -f "$ENV_FILE" ]]; then
  printf 'Missing %s. Copy .env.example to .env and configure it first.\n' "$ENV_FILE" >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  printf 'Cannot reach Docker. Open Docker Desktop and wait until its engine is running.\n' >&2
  exit 1
fi

# Compose parses dotenv syntax itself; never execute the credentials as shell code.
export INTERVIEWOPS_ENV_FILE="$ENV_FILE"
COMPOSE=(docker compose --project-name "$PROJECT_NAME" --env-file "$ENV_FILE" --file "$PROJECT_DIR/infra/compose.yaml")
compose() { "${COMPOSE[@]}" "$@"; }
require_running() {
  local running service
  running="$(compose ps --status running --services)"
  for service in "$@"; do
    if ! printf '%s\n' "$running" | command grep -Fxq "$service"; then
      printf 'Required service %s is not running. Run ./start.sh first.\n' "$service" >&2
      exit 1
    fi
  done
}
require_created() {
  local service
  for service in "$@"; do
    if [[ -z "$(compose ps --all --quiet "$service")" ]]; then
      printf 'Service %s has not been created. Run ./start.sh first.\n' "$service" >&2
      exit 1
    fi
  done
}
cd "$PROJECT_DIR"

case "$ACTION" in
  restart-backend)
    require_running postgres minio
    require_created api worker
    compose restart api worker
    compose ps api worker
    printf '\nBackend and worker restarted with their existing code and environment.\n'
    ;;
  restart-frontend)
    require_running api
    require_created web
    compose restart web
    compose ps web
    printf '\nFrontend restarted with its existing build.\n'
    ;;
  restart-worker)
    require_running postgres minio
    require_created worker
    compose restart worker
    compose ps worker
    ;;
  rebuild-backend)
    require_running postgres minio
    printf '\nBuilding the backend and loading current configuration...\n'
    compose build api worker migrate
    compose stop api worker
    compose run --rm --no-deps migrate
    compose up --detach --no-deps --no-build --force-recreate --wait --wait-timeout 180 api worker
    compose ps api worker
    printf '\nBackend and worker updated. PostgreSQL and MinIO were left running.\n'
    ;;
  rebuild-frontend)
    require_running api
    printf '\nBuilding the frontend and loading current build-time configuration...\n'
    compose build web
    compose up --detach --no-deps --no-build --force-recreate --wait --wait-timeout 180 web
    compose ps web
    printf '\nFrontend updated: http://localhost:3000\n'
    ;;
  stop)
    compose stop
    printf '\nInterviewOps stopped. Database and object-storage volumes are preserved.\n'
    ;;
  status)
    compose ps --all
    ;;
  logs)
    compose logs --follow --tail=100 api worker web
    ;;
  start)
    PHASE="validating Compose configuration"
    startup_failed() {
      local result=$?
      trap - ERR
      printf '\nStartup failed while %s. Review the error above.\n' "$PHASE" >&2
      printf 'Inspect containers: ./start.sh %sstatus\nInspect logs: ./start.sh %slogs\n' "$COMMAND_PREFIX" "$COMMAND_PREFIX" >&2
      printf 'If a port is occupied, check for another stack using the same port.\n' >&2
      exit "$result"
    }
    trap startup_failed ERR
    compose config --quiet

    PHASE="building application images"
    printf '\nBuilding InterviewOps (the first build may take several minutes)...\n'
    compose build

    PHASE="stopping previous app processes before migrations"
    compose stop api worker web

    PHASE="starting PostgreSQL and MinIO"
    compose up --detach --no-build --wait --wait-timeout 180 postgres minio

    PHASE="running migrations and initializing checkpoints/storage"
    compose run --rm --no-deps migrate

    PHASE="starting the API, worker, and frontend"
    # Dependencies were explicitly initialized above. Avoid running migrations twice.
    compose up --detach --no-deps --no-build --wait --wait-timeout 180 api worker web
    trap - ERR

    compose ps
    cat <<READY

InterviewOps is ready:
  Frontend:      $WEB_ORIGIN
  API docs:      $API_ORIGIN/docs
  MinIO console: $MINIO_CONSOLE

Services are running in the background.
  View logs: ./start.sh ${COMMAND_PREFIX}logs
  Stop:      ./start.sh ${COMMAND_PREFIX}stop

Rerun ./start.sh $START_COMMAND after changes to rebuild and restart.
READY
    ;;
esac
