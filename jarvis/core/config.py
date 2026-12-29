"""Configuration and environment secret loading for Jarvis."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
import logging
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import yaml

logger = logging.getLogger(__name__)

DEFAULT_CONFIG: dict[str, Any] = {
    "app": {
        "name": "Jarvis",
        "version": "0.1.0",
    },
    "logging": {
        "level": "INFO",
        "file": "logs/jarvis.log",
        "max_bytes": 1048576,
        "backup_count": 3,
    },
    "ui": {
        "window_size": 480,
        "bottom_margin": 12,
        "fps": 60,
        "fade_duration_ms": 300,
        "appear_duration_ms": 400,
        "hide_duration_ms": 300,
        "orb_radius": 100,
        "use_opengl": True,
        "colors": {
            "listening": "#00E5FF",
            "thinking": "#8B5CF6",
            "speaking": "#38BDF8",
            "core": "#E0F7FF",
        },
    },
    "audio": {
        "sample_rate": 16000,
        "channels": 1,
        "frame_samples": 1280,
        "device": None,
    },
    "wake": {
        "model": "hey_jarvis",
        "custom_model_path": "models/hello_jarvis.onnx",
        "inference_framework": "onnx",
        "threshold": 0.5,
        "cooldown_seconds": 2.0,
        "beep_frequency": 880,
        "beep_duration_ms": 140,
        "listening_display_ms": 3000,
    },
}


def deep_merge(base: dict[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge ``overrides`` onto a copy of ``base``."""
    merged = deepcopy(base)
    for key, value in overrides.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def load_env(env_path: str | Path | None = ".env", *, override: bool = False) -> bool:
    """Load environment variables from a ``.env`` file if present.

    Returns ``True`` if variables were loaded, ``False`` otherwise. Errors are
    logged rather than raised so a bad or missing ``.env`` never crashes Jarvis.
    """
    if env_path is None:
        return False

    path = Path(env_path)
    if not path.is_file():
        return False

    try:
        return bool(load_dotenv(dotenv_path=path, override=override, encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        logger.error("Failed to read .env file at %s: %s", path, exc)
        return False


def load_config(
    config_path: str | Path = "config.yaml",
    env_path: str | Path | None = ".env",
    *,
    load_secrets: bool = True,
) -> dict[str, Any]:
    """Load ``config.yaml`` merged with defaults and optionally load ``.env``.

    Never raises on missing or malformed files; logs the error and falls back to
    ``DEFAULT_CONFIG``.
    """
    if load_secrets:
        load_env(env_path)

    config = deepcopy(DEFAULT_CONFIG)
    path = Path(config_path)

    if not path.is_file():
        logger.warning("Config file not found at %s; using default configuration.", path)
        return config

    try:
        with path.open("r", encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        logger.error("Failed to load config file %s: %s. Using defaults.", path, exc)
        return config

    if loaded is None:
        logger.warning("Config file %s is empty; using default configuration.", path)
        return config

    if not isinstance(loaded, Mapping):
        logger.error(
            "Config file %s must contain a YAML mapping at the root; using defaults.",
            path,
        )
        return config

    return deep_merge(config, loaded)
