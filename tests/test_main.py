"""Tests for the ``python -m jarvis`` entry point."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

from jarvis.__main__ import main


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_main_check_starts_and_exits_cleanly_with_valid_config(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "jarvis.log"
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        f"app:\n  name: Jarvis\n  version: '0.1.0'\nlogging:\n  level: INFO\n  file: '{log_path.as_posix()}'\n",
        encoding="utf-8",
    )

    exit_code = main(["--check"], config_path=cfg_path, env_path=tmp_path / ".env")

    assert exit_code == 0
    contents = log_path.read_text(encoding="utf-8")
    assert "Jarvis v0.1.0 initialized." in contents
    assert "Jarvis check completed; exiting cleanly." in contents


def test_main_check_logs_invalid_config_and_still_exits_cleanly(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text("app: [bad\n", encoding="utf-8")

    exit_code = main(["--check"], config_path=cfg_path, env_path=tmp_path / ".env")

    assert exit_code == 0
    log_path = tmp_path / "logs" / "jarvis.log"
    assert log_path.is_file()
    contents = log_path.read_text(encoding="utf-8")
    assert "Failed to load config file" in contents
    assert "exiting cleanly" in contents


def test_python_dash_m_jarvis_check_subprocess_exits_zero(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    log_path = tmp_path / "logs" / "jarvis.log"
    cfg_path.write_text(
        f"app:\n  name: Jarvis\n  version: '0.1.0'\nlogging:\n  level: INFO\n  file: '{log_path.as_posix()}'\n",
        encoding="utf-8",
    )

    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    result = subprocess.run(
        [sys.executable, "-m", "jarvis", "--check"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "Jarvis v0.1.0 initialized." in result.stdout
    assert "Jarvis check completed; exiting cleanly." in result.stdout
    assert log_path.is_file()
