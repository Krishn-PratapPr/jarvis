"""Entry point for running Jarvis via ``python -m jarvis``."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import logging
from pathlib import Path
import queue
import signal
import sys
import threading

from PyQt6.QtCore import QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication

from jarvis.core import (
    DEFAULT_CONFIG,
    SharedAudioStream,
    capture_startup_logs,
    compute_rms_level,
    load_config,
    play_beep,
    setup_logging,
    shutdown_logging,
)
from jarvis.ui import OrbOverlay, OverlayState, configure_opengl_surface_format
from jarvis.wake import WakeWordWorker, wake_config_from_dict


class AudioLevelWorker(QThread):
    """Subscribes to the shared audio stream and emits normalized mic levels."""

    level_changed = pyqtSignal(float)

    def __init__(self, audio_stream: SharedAudioStream, parent=None) -> None:
        super().__init__(parent)
        self._audio_stream = audio_stream
        self._stop_event = threading.Event()

    def stop(self, timeout_ms: int = 2000) -> None:
        """Stop monitoring audio levels cleanly."""
        self._stop_event.set()
        if self.isRunning():
            self.wait(timeout_ms)

    def run(self) -> None:
        self._stop_event.clear()
        frame_queue = self._audio_stream.subscribe()
        try:
            while not self._stop_event.is_set():
                try:
                    frame = frame_queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                self.level_changed.emit(compute_rms_level(frame))
        finally:
            self._audio_stream.unsubscribe(frame_queue)


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Jarvis Windows voice assistant.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate configuration and logging, then exit cleanly.",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main(
    argv: Sequence[str] | None = None,
    *,
    config_path: str | Path = "config.yaml",
    env_path: str | Path | None = ".env",
) -> int:
    """Initialize Jarvis, start background wake-word listening, and run the UI loop."""
    args = _parse_args(argv)
    startup_records = capture_startup_logs()
    configured = False
    audio_stream: SharedAudioStream | None = None
    wake_worker: WakeWordWorker | None = None
    level_worker: AudioLevelWorker | None = None

    try:
        config = load_config(config_path=config_path, env_path=env_path)
        logger = setup_logging(config, replay_records=startup_records)
        configured = True

        app_cfg = config.get("app")
        if not isinstance(app_cfg, Mapping):
            app_cfg = DEFAULT_CONFIG["app"]
        app_name = app_cfg.get("name", DEFAULT_CONFIG["app"]["name"])
        app_version = app_cfg.get("version", DEFAULT_CONFIG["app"]["version"])

        logger.info("%s v%s initialized.", app_name, app_version)

        if args.check:
            logger.info("%s check completed; exiting cleanly.", app_name)
            return 0

        wake_cfg = wake_config_from_dict(config)
        configure_opengl_surface_format()
        app = QApplication(sys.argv)
        overlay = OrbOverlay(config)

        hide_timer = QTimer(overlay)
        hide_timer.setSingleShot(True)
        hide_timer.timeout.connect(lambda: overlay.set_state(OverlayState.HIDDEN))

        audio_stream = SharedAudioStream(config)
        wake_worker = WakeWordWorker(audio_stream, config)
        level_worker = AudioLevelWorker(audio_stream)

        def on_wake_detected(model_name: str, score: float) -> None:
            logger.info(
                "Activating listening overlay for '%s' (score=%.3f).",
                model_name,
                score,
            )
            play_beep(
                frequency=wake_cfg.beep_frequency,
                duration_ms=wake_cfg.beep_duration_ms,
            )
            overlay.set_state(OverlayState.LISTENING)
            hide_timer.start(wake_cfg.listening_display_ms)

        def on_wake_error(message: str) -> None:
            logger.error("Wake worker reported error: %s", message)

        # Communicate with UI strictly through Qt signals.
        wake_worker.wake_detected.connect(on_wake_detected)
        wake_worker.error_occurred.connect(on_wake_error)
        level_worker.level_changed.connect(overlay.set_audio_level)

        def shutdown_workers() -> None:
            hide_timer.stop()
            if level_worker is not None:
                level_worker.stop()
            if wake_worker is not None:
                wake_worker.stop()
            if audio_stream is not None:
                audio_stream.stop()
            overlay.close()

        app.aboutToQuit.connect(shutdown_workers)

        signal.signal(signal.SIGINT, lambda *_args: app.quit())
        sigint_pump = QTimer(app)
        sigint_pump.setInterval(200)
        sigint_pump.timeout.connect(lambda: None)
        sigint_pump.start()

        audio_stream.start()
        wake_worker.start()
        level_worker.start()

        exit_code = app.exec()
        logger.info("%s exiting cleanly.", app_name)
        return exit_code
    except Exception:
        if not configured:
            setup_logging(DEFAULT_CONFIG, replay_records=startup_records)
        logging.getLogger("jarvis").exception("Unhandled error during Jarvis execution.")
        return 1
    finally:
        if level_worker is not None:
            level_worker.stop()
        if wake_worker is not None:
            wake_worker.stop()
        if audio_stream is not None:
            audio_stream.stop()
        shutdown_logging()


if __name__ == "__main__":
    raise SystemExit(main())
