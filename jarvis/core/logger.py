"""Logging setup and teardown for Jarvis."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
from typing import Any

from jarvis.core.config import DEFAULT_CONFIG

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


class _StartupBufferHandler(logging.Handler):
    """Temporarily captures startup log records until final handlers are ready."""

    def __init__(self) -> None:
        super().__init__(level=logging.NOTSET)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def capture_startup_logs(logger_name: str = "jarvis") -> list[logging.LogRecord]:
    """Attach a temporary buffer handler to ``logger_name`` and return its list."""
    shutdown_logging(logger_name)
    target = logging.getLogger(logger_name)
    target.setLevel(logging.NOTSET)
    handler = _StartupBufferHandler()
    target.addHandler(handler)
    return handler.records


def _resolve_log_level(raw_level: Any) -> tuple[int, str | None]:
    """Convert a level name or integer to a valid ``logging`` level."""
    if isinstance(raw_level, int) and not isinstance(raw_level, bool):
        return raw_level, None

    if isinstance(raw_level, str):
        candidate = logging.getLevelNamesMapping().get(raw_level.strip().upper())
        if candidate is not None:
            return candidate, None

    return logging.INFO, f"Invalid log level {raw_level!r}; falling back to INFO."


def _positive_int(value: Any, default: int, *, minimum: int = 0) -> int:
    """Return ``value`` as an int >= ``minimum`` or fall back to ``default``."""
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        return default
    return value


def shutdown_logging(logger_name: str = "jarvis") -> None:
    """Flush and close all handlers attached to ``logger_name``."""
    target = logging.getLogger(logger_name)
    for handler in list(target.handlers):
        try:
            handler.flush()
        except Exception:
            pass
        try:
            handler.close()
        except Exception:
            pass
        target.removeHandler(handler)


def setup_logging(
    config: Mapping[str, Any] | None = None,
    *,
    logger_name: str = "jarvis",
    replay_records: list[logging.LogRecord] | None = None,
) -> logging.Logger:
    """Configure console and rotating file logging for Jarvis."""
    defaults = DEFAULT_CONFIG["logging"]
    log_cfg = config.get("logging", {}) if isinstance(config, Mapping) else {}
    if not isinstance(log_cfg, Mapping):
        log_cfg = {}

    level, level_warning = _resolve_log_level(log_cfg.get("level", defaults["level"]))
    raw_file = log_cfg.get("file", defaults["file"])
    log_file = (
        Path(raw_file)
        if isinstance(raw_file, (str, Path)) and str(raw_file).strip()
        else Path(defaults["file"])
    )
    max_bytes = _positive_int(log_cfg.get("max_bytes"), defaults["max_bytes"], minimum=1)
    backup_count = _positive_int(
        log_cfg.get("backup_count"), defaults["backup_count"], minimum=0
    )

    shutdown_logging(logger_name)

    target = logging.getLogger(logger_name)
    target.setLevel(level)

    formatter = logging.Formatter(LOG_FORMAT)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(level)
    stream_handler.setFormatter(formatter)
    target.addHandler(stream_handler)

    file_error: str | None = None
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        target.addHandler(file_handler)
    except OSError as exc:
        file_error = f"Could not initialize log file at {log_file}: {exc}"

    if replay_records:
        for record in replay_records:
            if record.levelno >= level:
                for handler in target.handlers:
                    handler.handle(record)

    if level_warning:
        target.warning(level_warning)
    if file_error:
        target.error(file_error)

    return target
