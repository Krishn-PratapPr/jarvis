"""Entry point for running Jarvis via ``python -m jarvis``."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import logging
from pathlib import Path

from jarvis.core import (
    DEFAULT_CONFIG,
    capture_startup_logs,
    load_config,
    setup_logging,
    shutdown_logging,
)


def main(
    argv: Sequence[str] | None = None,
    *,
    config_path: str | Path = "config.yaml",
    env_path: str | Path | None = ".env",
) -> int:
    """Initialize configuration and logging, then exit cleanly."""
    _ = argv
    startup_records = capture_startup_logs()
    configured = False
    try:
        config = load_config(config_path=config_path, env_path=env_path)
        logger = setup_logging(config, replay_records=startup_records)
        configured = True

        app_cfg = config.get("app")
        if not isinstance(app_cfg, Mapping):
            app_cfg = DEFAULT_CONFIG["app"]
        app_name = app_cfg.get("name", DEFAULT_CONFIG["app"]["name"])
        app_version = app_cfg.get("version", DEFAULT_CONFIG["app"]["version"])

        logger.info("%s v%s initialized (Phase 0).", app_name, app_version)
        logger.info("%s exiting cleanly.", app_name)
        return 0
    except Exception:
        if not configured:
            setup_logging(DEFAULT_CONFIG, replay_records=startup_records)
        logging.getLogger("jarvis").exception("Unhandled error during Jarvis startup.")
        return 1
    finally:
        shutdown_logging()


if __name__ == "__main__":
    raise SystemExit(main())
