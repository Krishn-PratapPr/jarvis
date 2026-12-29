"""Tests for Jarvis logging setup and error resilience."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from jarvis.core.logger import setup_logging, shutdown_logging


@pytest.fixture(autouse=True)
def _cleanup_jarvis_logger():
    yield
    shutdown_logging("jarvis")


def test_setup_logging_creates_file_and_writes_records(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "jarvis.log"
    cfg = {
        "logging": {
            "level": "DEBUG",
            "file": str(log_path),
            "max_bytes": 4096,
            "backup_count": 2,
        }
    }

    logger = setup_logging(cfg)
    logger.debug("debug message")
    logger.error("error message")
    shutdown_logging("jarvis")

    assert log_path.is_file()
    contents = log_path.read_text(encoding="utf-8")
    assert "debug message" in contents
    assert "error message" in contents


def test_setup_logging_invalid_level_falls_back_to_info(tmp_path: Path) -> None:
    log_path = tmp_path / "jarvis.log"
    cfg = {
        "logging": {
            "level": "NOT_A_LEVEL",
            "file": str(log_path),
        }
    }

    logger = setup_logging(cfg)
    assert logger.level == logging.INFO
    shutdown_logging("jarvis")

    contents = log_path.read_text(encoding="utf-8")
    assert "Invalid log level" in contents


def test_setup_logging_replaces_handlers_without_duplication(tmp_path: Path) -> None:
    log_path = tmp_path / "jarvis.log"
    cfg = {"logging": {"level": "INFO", "file": str(log_path)}}

    logger = setup_logging(cfg)
    first_count = len(logger.handlers)
    logger = setup_logging(cfg)
    second_count = len(logger.handlers)

    assert first_count == 2
    assert second_count == 2


def test_setup_logging_unwritable_path_does_not_crash(tmp_path: Path, capsys) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("file blocking dir creation", encoding="utf-8")
    bad_log_path = blocker / "jarvis.log"

    logger = setup_logging({"logging": {"level": "INFO", "file": str(bad_log_path)}})
    logger.info("still running")

    captured = capsys.readouterr()
    assert "Could not initialize log file" in captured.out
    assert "still running" in captured.out
