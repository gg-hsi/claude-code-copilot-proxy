"""Task runner for the Claude Code over GitHub Copilot proxy. Run through the Makefile (make <target>)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from helpers import claude_settings, cleanup_logs, copilot_models, db_tools  # noqa: E402
from helpers.proxy_common import (ENV_FILE, PROJECT_ROOT, PROXY_URL, ScriptError,  # noqa: E402
                                  parse_env_file, proxy_server_args, request, run_checked, venv_python)


def create_venv() -> Path:
    """Create the local venv (idempotent) and install the project with its dependencies."""
    print("Creating virtual environment...")
    run_checked([sys.executable, "-m", "venv", "venv"], cwd=PROJECT_ROOT)
    python = venv_python()
    print("Installing dependencies (pip install -e .)...")
    run_checked([python, "-m", "pip", "install", "-e", "."], cwd=PROJECT_ROOT)
    return python


def venv(_args) -> int:
    create_venv()
    print("OK Virtual environment ready")
    print("Activate it with: .\\venv\\Scripts\\Activate.ps1")
    return 0


def setup(_args) -> int:
    print("Setting up environment...")
    python = create_venv()
    print("Generating Prisma client...")
    db_tools.prisma_generate()
    if not ENV_FILE.exists():
        print("Generating .env file...")
        run_checked([python, "generate_env.py"], cwd=PROJECT_ROOT)
    else:
        print("OK .env file already exists, skipping generation")
    print("OK Setup complete")
    return 0


def install_claude(_args) -> int:
    print("Installing Claude Code desktop application...")
    npm = shutil.which("npm")
    if not npm:
        raise ScriptError("npm not found. Install Node.js from https://nodejs.org/ first.")
    run_checked([npm, "install", "-g", "@anthropic-ai/claude-code"])
    print("OK Claude Code installed successfully")
    print("You can now run 'make claude-enable' to configure it.")
    return 0


def start(_args) -> int:
    print(f"Starting LiteLLM proxy on {PROXY_URL} ...")
    python = venv_python()
    db_tools.initialize_database_if_enabled()
    env = {**os.environ, "PYTHONUTF8": "1"}
    result = subprocess.run([str(python), str(PROJECT_ROOT / "scripts" / "litellm_launcher.py"), *proxy_server_args()],
                            cwd=PROJECT_ROOT, env=env)
    if result.returncode != 0:
        raise ScriptError(f"LiteLLM proxy exited with code {result.returncode}.")
    return 0


def test(_args) -> int:
    print("Testing proxy connection...")
    master_key = parse_env_file().get("LITELLM_MASTER_KEY", "").strip()
    if not master_key:
        raise ScriptError("LITELLM_MASTER_KEY not found in .env. Run 'make setup' first.")
    payload = json.dumps({"model": "gpt-4", "messages": [{"role": "user", "content": "Hello"}]}).encode("utf-8")
    body = request(f"{PROXY_URL}/chat/completions", method="POST", data=payload, local=True, timeout=120,
                   headers={"Content-Type": "application/json", "Authorization": f"Bearer {master_key}"})
    print(json.dumps(json.loads(body), indent=2, ensure_ascii=False))
    print("OK Test completed successfully")
    return 0


def health(args) -> int:
    if args.target == "proxy":
        try:
            request(f"{PROXY_URL}/health/liveness", timeout=5, local=True)
            return 0
        except ScriptError:
            return 1
    if args.target == "proxy-database":
        state = db_tools.proxy_database_state()
        print(state)
        return 0 if state == "connected" else 1
    try:
        db_tools.load_env_file()
        return 0 if db_tools.container_running(db_tools.DB_CONTAINER) and db_tools.database_ready() else 1
    except ScriptError:
        return 1


def _list_models(enabled_only: bool):
    def run(_args) -> int:
        print(copilot_models.format_listing(copilot_models.fetch_models(enabled_only), enabled_only), end="")
        return 0
    return run


def _warn_stale(stale: list[str]) -> None:
    print(f"WARNING: {len(stale)} configured model(s) are not in the current list: {', '.join(stale)}. "
          "Run 'make update-config-models PRUNE=1' to remove them.", file=sys.stderr)


def update_config_models(args) -> int:
    ids = copilot_models.model_ids(copilot_models.fetch_models(args.enabled_only))
    result = copilot_models.update_config(ids, prune=args.prune)
    if not result.changed:
        if result.stale:
            _warn_stale(result.stale)
        print(f"copilot-config.yaml already contains all {len(ids)} listed GitHub Copilot model(s).")
        return 0
    if result.stale and not args.prune:
        _warn_stale(result.stale)
    print(f"Backed up previous config to {result.backup}.")
    print(f"Updated copilot-config.yaml: added {len(result.added)} model(s), removed {len(result.removed)}.")
    print("Restart the proxy to load the changes.")
    return 0


def update_model_picker(_args) -> int:
    ids = copilot_models.model_ids(copilot_models.fetch_models())
    result = copilot_models.update_picker(ids)
    if not result.changed:
        print(f"Model picker already matches {len(ids)} GitHub Copilot model(s).")
        return 0
    if result.removed:
        print(f"WARNING: Removed {len(result.removed)} existing picker model(s) not returned by the model list.",
              file=sys.stderr)
    if result.backup:
        print(f"Backed up previous settings to {result.backup}.")
    print(f"Updated {result.path} with {len(ids)} GitHub Copilot model(s).")
    print("Models must also be enabled and configured in copilot-config.yaml for the proxy to serve them.")
    return 0


def _simple(function, *fixed):
    def run(_args) -> int:
        function(*fixed)
        return 0
    return run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name, handler, help_text):
        sub = commands.add_parser(name, help=help_text)
        sub.set_defaults(handler=handler)
        return sub

    add("venv", venv, "Create the local Python venv and install the dependencies")
    add("setup", setup, "Create the venv, install dependencies, generate the Prisma client and .env")
    add("install-claude", install_claude, "Install Claude Code via npm")
    add("start", start, "Start the LiteLLM proxy")
    add("test", test, "Test the proxy connection")
    add("claude-enable", _simple(claude_settings.enable), "Configure Claude Code to use the local proxy")
    add("claude-disable", _simple(claude_settings.disable), "Restore Claude Code settings")
    add("claude-status", _simple(claude_settings.status), "Show the Claude Code configuration")
    add("list-models", _list_models(False), "List all GitHub Copilot chat models")
    add("list-models-enabled", _list_models(True), "List enabled GitHub Copilot chat models")
    config = add("update-config-models", update_config_models, "Add listed models to copilot-config.yaml")
    config.add_argument("--prune", action="store_true", help="Also remove models that are not in the list")
    config.add_argument("--enabled-only", action="store_true", help="Only consider enabled models")
    add("update-model-picker", update_model_picker, "Update Claude Code's model picker")
    add("install-hooks", _simple(claude_settings.install_hooks, False), "Install hooks for this project")
    add("install-hooks-global", _simple(claude_settings.install_hooks, True), "Install hooks globally")
    add("verify-hooks", _simple(claude_settings.verify_hooks, False), "Verify project hooks")
    add("verify-hooks-global", _simple(claude_settings.verify_hooks, True), "Verify global hooks")
    add("cleanup-logs", _simple(cleanup_logs.cleanup_logs), "Remove proxy logs older than 7 days")
    add("health", health, "Exit code 0 when the proxy, its database connection, or the database container is healthy"
        ).add_argument("target", choices=["proxy", "proxy-database", "database"])

    db = add("db", lambda args: db_tools.run_action(args.action), "Manage the PostgreSQL and Redis containers")
    db.add_argument("action", choices=["start", "stop", "restart", "status", "logs", "backup", "restore",
                                       "reset", "shell"])
    add("db-enable", _simple(db_tools.enable_database), "Enable database support")
    add("db-disable", _simple(db_tools.disable_database), "Disable database support")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except ScriptError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
