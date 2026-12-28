"""Claude Code settings: proxy enable/disable/status and hook installation."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from helpers.proxy_common import (PROJECT_ROOT, PROXY_CERT_FILE, PROXY_TLS, PROXY_URL, ScriptError, claude_dir,
                                  parse_env_file, read_text, request, timestamp, write_text_safely)

REQUIRED_HOOKS = ["pre-bash-pwsh-script.sh", "pre-bash-backslash.sh", "redirect-glob.sh", "check-emdash.ps1"]
PROJECT_HOOKS_DIR = PROJECT_ROOT / ".claude" / "hooks"
SCHEMA_URL = "https://json.schemastore.org/claude-code-settings.json"
CLAUDE_MODEL = "claude-sonnet-5.5"
CLAUDE_SMALL_MODEL = "claude-haiku-5.5"

def _settings_path() -> Path:
    return claude_dir() / "settings.json"


def _dump(settings: dict) -> str:
    return json.dumps(settings, indent=2, ensure_ascii=False) + "\n"


def _load_strict(path: Path) -> dict:
    try:
        settings = json.loads(read_text(path))
    except json.JSONDecodeError as error:
        raise ScriptError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(settings, dict):
        raise ScriptError(f"Claude Code settings must contain a JSON object: {path}")
    return settings


def _save_with_backup(path: Path, settings: dict, backup_kind: str) -> Path | None:
    """Write settings; an existing file is kept as settings.json.<backup_kind>.<timestamp>."""
    backup = path.with_name(f"{path.name}.{backup_kind}.{timestamp()}") if path.exists() else None
    write_text_safely(path, _dump(settings), backup=backup)
    if backup:
        print(f"Backed up existing settings to {backup}")
    return backup


def enable() -> None:
    print("Configuring Claude Code to use local proxy...")
    env_values = parse_env_file()
    master_key = env_values.get("LITELLM_MASTER_KEY", "").strip()
    if not master_key:
        raise ScriptError("LITELLM_MASTER_KEY not found in .env.")

    path = _settings_path()
    settings: dict = {}
    if path.exists():
        try:
            loaded = json.loads(read_text(path))
            settings = loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            settings = {}
    env = {
        "ANTHROPIC_AUTH_TOKEN": master_key,
        "ANTHROPIC_BASE_URL": PROXY_URL,
        "ANTHROPIC_MODEL": CLAUDE_MODEL,
        "ANTHROPIC_SMALL_FAST_MODEL": CLAUDE_SMALL_MODEL,
    }
    if PROXY_TLS:
        # Node (Claude Code) does not read the Windows certificate store, so it needs the certificate explicitly.
        env["NODE_EXTRA_CA_CERTS"] = PROXY_CERT_FILE
    settings["env"] = env
    settings["model"] = CLAUDE_MODEL
    settings.setdefault("$schema", SCHEMA_URL)
    _save_with_backup(path, settings, "backup")
    print("OK Claude Code configured to use local proxy")


def disable() -> None:
    print("Restoring Claude Code to default settings...")
    path = _settings_path()
    if path.exists():
        proxy_backup = path.with_name(f"{path.name}.proxy_backup.{timestamp()}")
        shutil.copyfile(path, proxy_backup)
        print(f"Backed up proxy settings to {proxy_backup}")

    backups = sorted(path.parent.glob("settings.json.backup.*"), key=lambda p: p.stat().st_mtime, reverse=True)
    if backups:
        shutil.copyfile(backups[0], path)
        print(f"OK Restored settings from {backups[0]}")
        return
    if not path.exists():
        print("OK No settings file found - using Claude Code defaults")
        return

    settings = _load_strict(path)
    settings.pop("env", None)
    if settings.get("model") == CLAUDE_MODEL:
        settings["model"] = "opusplan"
    write_text_safely(path, _dump(settings))
    print("OK Removed proxy configuration while preserving other settings")


def status() -> None:
    print("Current Claude Code configuration:")
    print("==================================")
    path = _settings_path()
    if not path.exists():
        print("No settings file found - using Claude Code defaults")
        print("Status: Using default Anthropic servers")
        return

    print(f"Settings file: {path}\n")
    raw = read_text(path)
    try:
        print(json.dumps(json.loads(raw), indent=2, ensure_ascii=False))
    except json.JSONDecodeError:
        print(raw)
    print()
    if PROXY_URL in raw:
        print("Status: Using local proxy")
        try:
            request(f"{PROXY_URL}/health/liveness", timeout=5, local=True)
            print("Proxy server: Running")
        except ScriptError:
            print("Proxy server: Not running (run make start)")
    else:
        print("Status: Using default Anthropic servers")


def _hook_config(bash_dir: str, emdash_command: str) -> dict:
    def entry(command: str) -> dict:
        return {"type": "command", "command": command, "timeout": 10}

    return {
        "PreToolUse": [
            {"matcher": "Bash", "hooks": [entry(f"{bash_dir}/pre-bash-pwsh-script.sh"),
                                          entry(f"{bash_dir}/pre-bash-backslash.sh")]},
            {"matcher": "Glob", "hooks": [entry(f"{bash_dir}/redirect-glob.sh")]},
        ],
        "PostToolUse": [
            {"matcher": "Edit", "hooks": [entry(emdash_command)]},
            {"matcher": "Write", "hooks": [entry(emdash_command)]},
        ],
    }


def _check_hook_files(directory: Path) -> None:
    if not directory.exists():
        raise ScriptError("Hooks directory not found. Expected .claude/hooks/ in project root.")
    for hook in REQUIRED_HOOKS:
        if not (directory / hook).exists():
            raise ScriptError(f"Hook file not found: {directory / hook}")


def _print_hook_summary() -> None:
    print("The hooks will:")
    print("  - Block powershell.exe and pwsh -Command usage")
    print("  - Block Windows backslash paths")
    print("  - Redirect Glob tool to fd command")
    print("  - Check for em-dash characters in PowerShell files\n")


def install_hooks(global_install: bool) -> None:
    print("Installing PowerShell hooks globally for all projects..." if global_install
          else "Installing PowerShell hooks for Claude Code...")
    _check_hook_files(PROJECT_HOOKS_DIR)
    print("All hook files found" + (" in project" if global_install else ""))

    target_dir = claude_dir() / "hooks"
    if global_install:
        target_dir.mkdir(parents=True, exist_ok=True)
        print(f"Copying hook files to {target_dir}...")
        for hook in REQUIRED_HOOKS:
            shutil.copyfile(PROJECT_HOOKS_DIR / hook, target_dir / hook)
            print(f"  Copied: {hook}")
        config = _hook_config("~/.claude/hooks", "pwsh -NoProfile -File ~/.claude/hooks/check-emdash.ps1")
    else:
        config = _hook_config('"$CLAUDE_PROJECT_DIR"/.claude/hooks',
                              'pwsh -NoProfile -File "$CLAUDE_PROJECT_DIR/.claude/hooks/check-emdash.ps1"')

    path = _settings_path()
    settings = _load_strict(path) if path.exists() else {}
    settings["hooks"] = config
    _save_with_backup(path, settings, "backup")

    print("OK Hooks installed globally" if global_install else "OK Hooks installed successfully")
    print(f"\nHooks configured in {path}")
    if global_install:
        print("These hooks will work across ALL projects!")
    _print_hook_summary()
    print("To update hooks in the future, run this command again." if global_install
          else "Run make verify-hooks to verify the installation")


def _verify_matchers(hooks: dict, event: str, matchers: list[str]) -> None:
    entries = hooks.get(event)
    if not entries:
        print(f"WARN: No {event} hooks configured")
        return
    for matcher in matchers:
        found = [e for e in entries if e.get("matcher") == matcher]
        if found:
            print(f"OK {event} {matcher} hooks: {len(found[0].get('hooks', []))} configured")
        else:
            print(f"WARN: No {event} {matcher} hooks configured")


def _report_hook_files(hooks_dir: Path) -> bool:
    missing = [hook for hook in REQUIRED_HOOKS if not (hooks_dir / hook).exists()]
    for hook in REQUIRED_HOOKS:
        print(f"ERROR: Hook file missing: {hook}" if hook in missing else f"OK Hook file exists: {hook}")
    if missing:
        print("\nSome hook files are missing. Please check your installation.")
    return not missing


def _report_global_paths(hooks: dict) -> None:
    serialized = json.dumps(hooks)
    if "~/.claude/hooks" in serialized or "$HOME/.claude/hooks" in serialized:
        print("OK Hooks are configured to use global directory (~/.claude/hooks/)")
    else:
        print("WARN: Hooks might not be using global directory")
        print("      Expected paths containing ~/.claude/hooks/ or $HOME/.claude/hooks/")


def verify_hooks(global_install: bool) -> None:
    title = "Verifying global hooks installation..." if global_install else "Verifying hooks installation..."
    print(title)
    print("=" * len(title) + "\n")
    hooks_dir = claude_dir() / "hooks" if global_install else PROJECT_HOOKS_DIR
    install_cmd = "make install-hooks-global" if global_install else "make install-hooks"
    label = "Global hooks" if global_install else "Hooks"

    if not hooks_dir.exists():
        print(f"ERROR: {label} directory not found: {hooks_dir}")
        print(f"Run {install_cmd} to install hooks")
        return
    print(f"OK {label} directory exists: {hooks_dir}")

    if not _report_hook_files(hooks_dir):
        return

    path = _settings_path()
    if not path.exists():
        print(f"\nERROR: Settings file not found: {path}")
        print(f"Run {install_cmd} to configure hooks")
        return
    print(f"OK Settings file exists: {path}")

    hooks = _load_strict(path).get("hooks")
    if not hooks:
        print("ERROR: No hooks configuration found in settings.json")
        print(f"Run {install_cmd} to configure hooks")
        return
    print("OK Hooks configuration found in settings.json")
    if global_install:
        _report_global_paths(hooks)
    _verify_matchers(hooks, "PreToolUse", ["Bash", "Glob"])
    _verify_matchers(hooks, "PostToolUse", ["Edit", "Write"])
    print("\n" + ("Global hooks verification complete" if global_install else "Verification complete"))
