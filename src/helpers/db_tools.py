"""Prisma client generation and the proxy's database readiness check."""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import tempfile
import uuid
from pathlib import Path

from helpers.proxy_common import (PROJECT_ROOT, PROXY_URL, ScriptError, load_env_file, request_status, set_env_value,
                                  venv_python)


def ensure_database_credentials() -> None:
    """Add the PostgreSQL and Redis credentials of the containerized proxy to .env, where they are missing.

    Existing values are kept, so the proxy's data volumes stay usable.
    """
    load_env_file()
    for name, default in (("POSTGRES_USER", "litellm"), ("POSTGRES_DB", "litellm"),
                          ("POSTGRES_PASSWORD", None), ("REDIS_PASSWORD", None)):
        if not os.environ.get(name):
            set_env_value(name, default or secrets.token_hex(24))
            print(f"✅ Added {name} to .env")
    load_env_file()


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
