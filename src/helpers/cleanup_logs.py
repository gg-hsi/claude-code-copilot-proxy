"""Remove old proxy log files."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from helpers.proxy_common import PROJECT_ROOT

LOG_DIR = PROJECT_ROOT / "services" / "logs"


def _log(message: str, level: str = "INFO") -> None:
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] [{level}] {message}")


def cleanup_logs(log_dir: Path = LOG_DIR, days: int = 7, now: datetime | None = None) -> list[Path]:
    """Delete ClaudeCodeProxy_*.log files last written before midnight `days` days ago."""
    now = now or datetime.now()
    if not log_dir.exists():
        _log(f"Log directory not found: {log_dir}", "WARN")
        return []

    _log(f"Starting log cleanup in: {log_dir}")
    cutoff = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    _log(f"Cutoff date: {cutoff} (removing files older than this)")
    old_logs = [p for p in log_dir.glob("ClaudeCodeProxy_*.log")
                if p.is_file() and datetime.fromtimestamp(p.stat().st_mtime) < cutoff]
    if not old_logs:
        _log(f"No old logs to clean up (keeping last {days} days)")
        return []

    _log(f"Found {len(old_logs)} log file(s) older than {days} days")
    removed = []
    for log in old_logs:
        try:
            age = round((now - datetime.fromtimestamp(log.stat().st_mtime)).total_seconds() / 86400, 1)
            log.unlink()
            _log(f"Removed: {log.name} (age: {age} days)")
            removed.append(log)
        except OSError as error:
            _log(f"Failed to remove {log.name}: {error}", "ERROR")
    _log(f"Cleanup complete: removed {len(removed)} log file(s)")
    return removed
