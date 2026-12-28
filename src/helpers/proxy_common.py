"""Shared helpers for the project scripts (Windows 11)."""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

import truststore

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"
CONFIG_FILE = PROJECT_ROOT / "copilot-config.yaml"
VENV_PYTHON = PROJECT_ROOT / "venv" / "Scripts" / "python.exe"
PROXY_PORT = 4444


class ScriptError(Exception):
    """An expected failure that is reported without a traceback."""


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def unique_suffix() -> str:
    return f"{datetime.now():%Y%m%d_%H%M%S_%f}"[:-3] + "." + uuid.uuid4().hex


def claude_dir() -> Path:
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(configured) if configured else Path.home() / ".claude"


def venv_python() -> Path:
    if not VENV_PYTHON.exists():
        raise ScriptError("Virtual environment not found. Run 'make setup' first.")
    return VENV_PYTHON


def read_text(path: Path) -> str:
    """Read a UTF-8 file without translating line endings."""
    return path.read_bytes().decode("utf-8")


def line_ending(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def run_checked(args: list[str], **kwargs) -> subprocess.CompletedProcess:
    result = subprocess.run([str(arg) for arg in args], **kwargs)
    if result.returncode != 0:
        raise ScriptError(f"'{' '.join(str(a) for a in args[:3])}' failed with exit code {result.returncode}.")
    return result


def request_status(url: str, *, method: str = "GET", headers: dict | None = None, data: bytes | None = None,
                   timeout: float = 30, local: bool = False) -> tuple[int, bytes]:
    """HTTP request returning (status, body) for any HTTP response; ScriptError only when unreachable.

    local=True bypasses system proxy settings for requests to this machine.
    """
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    # HTTPS is verified against the Windows certificate store, so the proxy certificate only has to be trusted there.
    handlers = [urllib.request.HTTPSHandler(context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT))]
    if local:
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        reason = getattr(error, "reason", error)
        raise ScriptError(f"Request to {url} failed: {reason}") from error


def request(url: str, **kwargs) -> bytes:
    """Like request_status, but raises ScriptError for non-2xx responses."""
    status, body = request_status(url, **kwargs)
    if not 200 <= status < 300:
        raise ScriptError(f"HTTP {status} from {url}: {body.decode('utf-8', 'replace')[:500]}")
    return body


_ENV_LINE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")


def parse_env_file(path: Path = ENV_FILE) -> dict[str, str]:
    if not path.exists():
        raise ScriptError(f".env file not found at: {path}. Run 'make setup' first.")
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = _ENV_LINE.match(line)
        if match:
            value = match.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[match.group(1)] = value
    return values


def load_env_file(path: Path = ENV_FILE) -> dict[str, str]:
    values = parse_env_file(path)
    os.environ.update(values)
    return values


def _optional_env() -> dict[str, str]:
    try:
        return parse_env_file()
    except ScriptError:
        return {}


# Proxy address. TLS is enabled when both certificate paths are set in .env.
_ENV = _optional_env()
PROXY_HOST = _ENV.get("PROXY_HOST", "").strip() or "localhost"
PROXY_CERT_FILE = _ENV.get("PROXY_SSL_CERTFILE", "").strip()
PROXY_KEY_FILE = _ENV.get("PROXY_SSL_KEYFILE", "").strip()
PROXY_TLS = bool(PROXY_CERT_FILE and PROXY_KEY_FILE)
PROXY_URL = f"{'https' if PROXY_TLS else 'http'}://{PROXY_HOST}:{PROXY_PORT}"


def proxy_server_args() -> list[str]:
    """LiteLLM options that start the proxy on this machine; shared by 'make start' and the scheduled task."""
    args = ["--config", "copilot-config.yaml", "--host", "127.0.0.1", "--port", str(PROXY_PORT)]
    if PROXY_TLS:
        args += ["--ssl_keyfile_path", PROXY_KEY_FILE, "--ssl_certfile_path", PROXY_CERT_FILE]
    return args


def _write_lines(path: Path, lines: list[str], eol: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(eol.join(lines) + eol)


def set_env_value(name: str, value: str, path: Path = ENV_FILE) -> None:
    """Replace an active or commented NAME= line, or append one."""
    text = read_text(path).removeprefix("\ufeff")
    lines = text.splitlines()
    pattern = re.compile(rf"^\s*#?\s*{re.escape(name)}\s*=")
    for index, line in enumerate(lines):
        if pattern.match(line):
            lines[index] = f"{name}={value}"
            break
    else:
        lines.append(f"{name}={value}")
    _write_lines(path, lines, line_ending(text))


def disable_env_value(name: str, path: Path = ENV_FILE) -> bool:
    text = read_text(path).removeprefix("\ufeff")
    lines = text.splitlines()
    pattern = re.compile(rf"^\s*{re.escape(name)}\s*=")
    changed = False
    for index, line in enumerate(lines):
        if pattern.match(line):
            lines[index] = f"# {line}"
            changed = True
    if changed:
        _write_lines(path, lines, line_ending(text))
    return changed


def _replace_file(replacement: Path, replaced: Path, backup: Path | None) -> None:
    if sys.platform == "win32":
        # ReplaceFileW keeps the replaced file's ACL and attributes, unlike os.replace.
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.ReplaceFileW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                          wintypes.DWORD, wintypes.LPVOID, wintypes.LPVOID]
        kernel32.ReplaceFileW.restype = wintypes.BOOL
        if not kernel32.ReplaceFileW(str(replaced), str(replacement), str(backup) if backup else None, 0, None, None):
            raise ctypes.WinError(ctypes.get_last_error())
        return
    if backup:
        shutil.copy2(replaced, backup)
    os.replace(replacement, replaced)


def write_text_safely(path: Path, text: str, *, backup: Path | None = None,
                      expected_original: str | None = None) -> None:
    """Write via a temp file in the same directory; the previous file moves to backup."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        with open(temp, "x", encoding="utf-8", newline="") as handle:
            handle.write(text)
        if path.exists():
            if expected_original is not None and read_text(path) != expected_original:
                raise ScriptError(f"{path.name} changed during the update; retry the command.")
            _replace_file(temp, path, backup)
        else:
            os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
