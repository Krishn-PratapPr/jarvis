"""Tests for configuration and .env loading."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from jarvis.core.config import DEFAULT_CONFIG, load_config, load_env


def test_load_config_missing_file_returns_defaults(tmp_path: Path, caplog) -> None:
    missing_cfg = tmp_path / "missing.yaml"

    with caplog.at_level(logging.WARNING, logger="jarvis.core.config"):
        cfg = load_config(config_path=missing_cfg, load_secrets=False)

    assert cfg == DEFAULT_CONFIG
    assert "Config file not found" in caplog.text


def test_load_config_merges_partial_overrides(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "app:\n  name: JarvisTest\nlogging:\n  level: DEBUG\n",
        encoding="utf-8",
    )

    cfg = load_config(config_path=cfg_file, load_secrets=False)

    assert cfg["app"]["name"] == "JarvisTest"
    assert cfg["app"]["version"] == DEFAULT_CONFIG["app"]["version"]
    assert cfg["logging"]["level"] == "DEBUG"
    assert cfg["logging"]["file"] == DEFAULT_CONFIG["logging"]["file"]
    assert cfg["logging"]["max_bytes"] == DEFAULT_CONFIG["logging"]["max_bytes"]


def test_load_config_empty_file_returns_defaults(tmp_path: Path, caplog) -> None:
    cfg_file = tmp_path / "empty.yaml"
    cfg_file.write_text("", encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger="jarvis.core.config"):
        cfg = load_config(config_path=cfg_file, load_secrets=False)

    assert cfg == DEFAULT_CONFIG
    assert "empty" in caplog.text


def test_load_config_invalid_yaml_logs_error_and_returns_defaults(
    tmp_path: Path, caplog
) -> None:
    cfg_file = tmp_path / "broken.yaml"
    cfg_file.write_text("app:\n  name: [unclosed\n", encoding="utf-8")

    with caplog.at_level(logging.ERROR, logger="jarvis.core.config"):
        cfg = load_config(config_path=cfg_file, load_secrets=False)

    assert cfg == DEFAULT_CONFIG
    assert "Failed to load config file" in caplog.text


def test_load_config_non_mapping_root_logs_error_and_returns_defaults(
    tmp_path: Path, caplog
) -> None:
    cfg_file = tmp_path / "list.yaml"
    cfg_file.write_text("- item1\n- item2\n", encoding="utf-8")

    with caplog.at_level(logging.ERROR, logger="jarvis.core.config"):
        cfg = load_config(config_path=cfg_file, load_secrets=False)

    assert cfg == DEFAULT_CONFIG
    assert "YAML mapping" in caplog.text


def test_load_env_loads_values_and_handles_missing(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.delenv("JARVIS_TEST_SECRET", raising=False)
    missing_env = tmp_path / ".env"
    assert load_env(missing_env) is False

    missing_env.write_text("JARVIS_TEST_SECRET=top-secret-value\n", encoding="utf-8")
    assert load_env(missing_env) is True
    assert os.environ.get("JARVIS_TEST_SECRET") == "top-secret-value"


def test_load_config_loads_env_when_enabled(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("JARVIS_PHASE0_TOKEN", raising=False)
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("app:\n  name: Jarvis\n", encoding="utf-8")
    env_file = tmp_path / ".env"
    env_file.write_text("JARVIS_PHASE0_TOKEN=abc123\n", encoding="utf-8")

    load_config(config_path=cfg_file, env_path=env_file, load_secrets=True)

    assert os.environ.get("JARVIS_PHASE0_TOKEN") == "abc123"
