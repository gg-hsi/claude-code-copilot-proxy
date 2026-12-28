"""PostgreSQL and Redis containers for the LiteLLM Admin UI (Podman)."""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from helpers.proxy_common import (ENV_FILE, PROJECT_ROOT, PROXY_URL, ScriptError, disable_env_value, load_env_file,
                                  request_status, run_checked, set_env_value, venv_python)

DB_CONTAINER = "litellm-postgres"
REDIS_CONTAINER = "litellm-redis"
COMPOSE_DIR = PROJECT_ROOT / "services" / "docker-compose"
BACKUP_DIR = PROJECT_ROOT / "services" / "backups"


def _podman(*args: str, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(["podman", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", **kwargs)


def assert_podman() -> None:
    if not shutil.which("podman"):
        raise ScriptError("podman not found. Install Podman (https://podman.io) to use the database.")


def assert_database_env() -> None:
    for name in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "REDIS_PASSWORD"):
        if not os.environ.get(name):
            raise ScriptError(f"{name} is not set in .env. Run 'make db-enable' first.")


def container_running(name: str) -> bool:
    result = _podman("ps", "--filter", f"name=^{name}$", "--format", "{{.Names}}")
    if result.returncode != 0:
        raise ScriptError(f"podman ps failed: {(result.stdout + result.stderr).strip()}")
    return name in result.stdout.split()


def database_ready() -> bool:
    return _podman("exec", DB_CONTAINER, "pg_isready", "-U", os.environ.get("POSTGRES_USER", "litellm"),
                   "-d", os.environ.get("POSTGRES_DB", "litellm")).returncode == 0


def redis_ready() -> bool:
    # The password is read from the container's environment so it never appears on a command line.
    result = _podman("exec", REDIS_CONTAINER, "sh", "-c", 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli ping')
    return result.returncode == 0 and result.stdout.strip() == "PONG"


def wait_ready(timeout: int = 60) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if database_ready() and redis_ready():
            return True
        time.sleep(2)
    return False


def compose(*args: str) -> None:
    result = subprocess.run(["podman", "compose", *args], cwd=COMPOSE_DIR)
    if result.returncode != 0:
        raise ScriptError(f"podman compose {' '.join(args)} failed with exit code {result.returncode}")


def start_database(timeout: int = 60) -> None:
    assert_podman()
    assert_database_env()
    if not (container_running(DB_CONTAINER) and container_running(REDIS_CONTAINER)):
        print("Starting PostgreSQL and Redis containers...")
        compose("up", "-d")
    print("Waiting for PostgreSQL and Redis to accept connections...")
    if not wait_ready(timeout):
        raise ScriptError(f"PostgreSQL or Redis did not become ready within {timeout} seconds. "
                          f"Check 'make db-logs' and 'podman logs {REDIS_CONTAINER}'.")
    print("PostgreSQL and Redis are ready.")


def initialize_database_if_enabled() -> None:
    """Used by every startup path: only touches the database when DATABASE_URL is enabled in .env."""
    load_env_file()
    if not os.environ.get("DATABASE_URL"):
        print("Database disabled (no DATABASE_URL in .env); starting without it.")
        return
    start_database()


def prisma_generate() -> None:
    """Generate the Prisma client for LiteLLM's schema.

    Runs as 'python -m prisma' instead of the prisma-client-py.exe launcher, which application-control
    policies may block.
    """
    python = venv_python()
    schema = PROJECT_ROOT / "venv" / "Lib" / "site-packages" / "litellm" / "proxy" / "schema.prisma"
    if not schema.exists():
        raise ScriptError(f"LiteLLM schema not found at: {schema}. Is LiteLLM installed?")
    patched = re.sub(r'provider\s*=\s*"prisma-client-py"', 'provider = "python -m prisma"',
                     schema.read_text(encoding="utf-8"))
    temp_schema = Path(tempfile.gettempdir()) / f"litellm-schema-{uuid.uuid4()}.prisma"
    # 'python' in the provider must resolve to the venv interpreter.
    env = {**os.environ, "PATH": f"{python.parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    try:
        temp_schema.write_text(patched, encoding="utf-8")
        result = subprocess.run([str(python), "-m", "prisma", "generate", "--schema", str(temp_schema)], env=env)
        if result.returncode != 0:
            raise ScriptError(f"Prisma client generation failed with exit code {result.returncode}")
    finally:
        temp_schema.unlink(missing_ok=True)


def proxy_database_state() -> str:
    """How the running proxy sees its database, from /health/readiness (needs no API key).

    Returns connected, disconnected, stalled, not-configured (database disabled), shutting-down,
    unknown (unrecognized reply), or unreachable (the proxy does not answer).
    """
    try:
        _, body = request_status(f"{PROXY_URL}/health/readiness", timeout=5, local=True)
        payload = json.loads(body)
    except ScriptError:
        return "unreachable"
    except ValueError:
        return "unknown"
    if not isinstance(payload, dict):
        return "unknown"
    if payload.get("status") == "shutting_down":
        return "shutting-down"
    states = {"connected": "connected", "disconnected": "disconnected", "stalled": "stalled",
              "not connected": "not-configured"}
    return states.get(str(payload.get("db", "")).strip().lower(), "unknown")


def show_status() -> bool:
    """Print status; returns True only when the database and Redis accept connections."""
    print("📊 Database Status\n==================")
    if not container_running(DB_CONTAINER):
        print("❌ Container: Not running\n\nStart with: make db-start")
        return False
    print("✅ Container: Running")
    health = _podman("inspect", DB_CONTAINER, "--format", "{{.State.Health.Status}}").stdout.strip()
    print({"healthy": "✅ Health: Healthy", "starting": "⏳ Health: Starting..."}.get(health, f"⚠️  Health: {health}"))

    ready = database_ready()
    print("✅ Database: Accepting connections" if ready else "❌ Database: Not ready")
    if redis_ready():
        print("✅ Redis: Accepting connections")
    else:
        print(f"❌ Redis: Not ready (container {REDIS_CONTAINER})")
        ready = False

    enabled = lambda name, hint: "yes (%s set in .env)" % name if os.environ.get(name) else f"no ({hint})"  # noqa: E731
    print("\n📋 Database Information:")
    print("   Host: 127.0.0.1:5432")
    print(f"   Database: {os.environ.get('POSTGRES_DB')}")
    print(f"   User: {os.environ.get('POSTGRES_USER')}")
    print("   Redis: 127.0.0.1:6379")
    print(f"   Proxy enabled: {enabled('DATABASE_URL', 'run make db-enable')}")
    print(f"   Proxy Redis: {enabled('REDIS_HOST', 'run make db-enable')}")
    return ready


def _exec(*args: str) -> None:
    result = subprocess.run(["podman", "exec", DB_CONTAINER, *args])
    if result.returncode != 0:
        raise ScriptError(f"'{' '.join(args[:2])}' failed in container with exit code {result.returncode}")


def _assert_database_running() -> None:
    if not container_running(DB_CONTAINER):
        raise ScriptError("Database container is not running. Start it with: make db-start")


def _confirm(prompt: str) -> bool:
    return input(prompt).strip() == "yes"


def _backup() -> None:
    _assert_database_running()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    backup_file = BACKUP_DIR / f"litellm_backup_{stamp}.sql"
    container_file = f"/tmp/litellm_backup_{stamp}.sql"
    print("💾 Creating database backup...")
    # Dump inside the container and copy the file out so the bytes are not re-encoded.
    _exec("pg_dump", "-U", os.environ["POSTGRES_USER"], "-d", os.environ["POSTGRES_DB"],
          "--clean", "--if-exists", "-f", container_file)
    try:
        run_checked(["podman", "cp", f"{DB_CONTAINER}:{container_file}", backup_file])
    finally:
        _podman("exec", DB_CONTAINER, "rm", "-f", container_file)
    print(f"✅ Backup created: {backup_file}")
    print(f"   Size: {round(backup_file.stat().st_size / 1024, 2)} KB")


def _restore() -> None:
    _assert_database_running()
    backups = sorted(BACKUP_DIR.glob("litellm_backup_*.sql"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not backups:
        raise ScriptError(f"No backups found in: {BACKUP_DIR}")
    print("📋 Available backups:")
    for index, backup in enumerate(backups):
        print(f"   [{index}] {backup.name} - {datetime.fromtimestamp(backup.stat().st_mtime)}")
    choice = input("\nEnter backup number to restore (or 'q' to quit) ").strip()
    if choice == "q":
        return
    if not choice.isdigit() or int(choice) >= len(backups):
        raise ScriptError(f"Invalid selection: {choice}")
    backup = backups[int(choice)]

    print("\n⚠️  WARNING: This will overwrite the current database!")
    print("   Stop the proxy first (make stop / make task-stop).")
    if not _confirm("Type 'yes' to continue "):
        print("Restore cancelled")
        return
    print(f"📥 Restoring database from: {backup.name}")
    container_file = f"/tmp/{backup.name}"
    run_checked(["podman", "cp", backup, f"{DB_CONTAINER}:{container_file}"])
    try:
        # One transaction + stop on first error: a failed restore leaves the database unchanged.
        _exec("psql", "-U", os.environ["POSTGRES_USER"], "-d", os.environ["POSTGRES_DB"],
              "-v", "ON_ERROR_STOP=1", "--single-transaction", "-q", "-f", container_file)
    finally:
        _podman("exec", DB_CONTAINER, "rm", "-f", container_file)
    print("✅ Database restored successfully")


def run_action(action: str) -> int:
    assert_podman()
    load_env_file()
    assert_database_env()

    if action == "start":
        print("🚀 Starting PostgreSQL database...")
        start_database()
        print("✅ Database started successfully\n")
        show_status()
    elif action == "stop":
        print("🛑 Stopping PostgreSQL database...")
        compose("down")
        print("✅ Database stopped successfully")
    elif action == "restart":
        print("🔄 Restarting PostgreSQL database...")
        compose("restart")
        if not wait_ready():
            raise ScriptError("Database did not become ready after restart.")
        print("✅ Database restarted successfully\n")
        show_status()
    elif action == "status":
        return 0 if show_status() else 1
    elif action == "logs":
        print("📜 Showing PostgreSQL and Redis logs (Ctrl+C to exit)...")
        compose("logs", "-f")
    elif action == "backup":
        _backup()
    elif action == "restore":
        _restore()
    elif action == "reset":
        print("⚠️  WARNING: This will delete all database data!")
        if not _confirm("Type 'yes' to continue "):
            print("Reset cancelled")
            return 0
        print("🗑️  Stopping and removing database...")
        compose("down", "-v")
        print("✅ Database reset complete\n\nRun: make db-start")
    elif action == "shell":
        _assert_database_running()
        print("🐘 Opening PostgreSQL shell...\n   Use '\\q' to exit")
        subprocess.run(["podman", "exec", "-it", DB_CONTAINER, "psql", "-U", os.environ["POSTGRES_USER"],
                        "-d", os.environ["POSTGRES_DB"]])
    return 0


def enable_database() -> None:
    """Ensure credentials, start the containers, generate the Prisma client, then enable DATABASE_URL/REDIS_*.

    The schema is applied by LiteLLM at startup with `prisma migrate deploy` (non-destructive).
    """
    print("🔧 Enabling database support for LiteLLM...")
    python = venv_python()
    if subprocess.run([str(python), "-c", "import prisma"], capture_output=True).returncode != 0:
        raise ScriptError("Prisma not installed in virtual environment. Run 'make setup' first.")

    load_env_file()
    # Generate credentials only once; existing values are kept so the data volume stays usable.
    for name, default in (("POSTGRES_USER", "litellm"), ("POSTGRES_DB", "litellm"),
                          ("POSTGRES_PASSWORD", None), ("REDIS_PASSWORD", None)):
        if not os.environ.get(name):
            set_env_value(name, default or secrets.token_hex(24))
            print(f"✅ Added {name} to .env")
    load_env_file()

    start_database()
    print("✅ Database and Redis containers ready")
    print("Generating Prisma client...")
    prisma_generate()
    print("✅ Prisma client generated")

    # Enabled last so a failed step never leaves the proxy pointing at an unusable database.
    password = quote(os.environ["POSTGRES_PASSWORD"], safe="")
    set_env_value("DATABASE_URL", f"postgresql://{os.environ['POSTGRES_USER']}:{password}"
                                  f"@127.0.0.1:5432/{os.environ['POSTGRES_DB']}")
    print("✅ DATABASE_URL enabled in .env")
    set_env_value("REDIS_HOST", "127.0.0.1")
    set_env_value("REDIS_PORT", "6379")
    print("✅ REDIS_HOST/REDIS_PORT enabled in .env")

    print("\n✅ Database support enabled successfully!\n\nNext steps:")
    print("  1. Restart LiteLLM proxy (make start, or make task-restart)")
    print("     LiteLLM applies schema migrations on startup.")
    print("     Run 'make db-backup' before upgrading LiteLLM to keep a restore point.")
    print(f"  2. Access Admin UI: {PROXY_URL}/ui/login")
    print("     Username: admin")
    print("     Password: Your LITELLM_MASTER_KEY from .env")


def disable_database() -> None:
    print("🔧 Disabling database support for LiteLLM...")
    if not ENV_FILE.exists():
        raise ScriptError(f".env file not found at: {ENV_FILE}")
    if disable_env_value("DATABASE_URL"):
        print("✅ DATABASE_URL disabled in .env")
    else:
        print("✅ DATABASE_URL already disabled in .env")
    # REDIS_PASSWORD stays: docker compose needs it to start the Redis container.
    for name in ("REDIS_HOST", "REDIS_PORT"):
        if disable_env_value(name):
            print(f"✅ {name} disabled in .env")
    print("\n✅ Database support disabled successfully!\n\nNext steps:")
    print("  1. Restart LiteLLM proxy (make start, or make task-restart)")
    print("  2. Admin UI will not be available")
    print("\nNote: Database and Redis containers are still running")
    print("  Stop it with: make db-stop")
