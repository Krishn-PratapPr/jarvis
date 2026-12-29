"""Demo script that cycles the Jarvis 3D orb overlay through all visual states."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import math
import signal
import sys
import time

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from jarvis.core import (
    DEFAULT_CONFIG,
    capture_startup_logs,
    load_config,
    setup_logging,
    shutdown_logging,
)
from jarvis.ui import OrbOverlay, OverlayState, configure_opengl_surface_format

DEMO_SEQUENCE: tuple[tuple[OverlayState, int], ...] = (
    (OverlayState.LISTENING, 3500),
    (OverlayState.THINKING, 3500),
    (OverlayState.SPEAKING, 3500),
    (OverlayState.HIDDEN, 1500),
)


def run_demo(cycles: int = 0) -> int:
    """Run the overlay state-cycling demo.

    Args:
        cycles: Number of full state cycles to run before exiting. ``0`` runs
            continuously until interrupted (Ctrl+C).
    """
    startup_records = capture_startup_logs()
    configured = False
    try:
        config = load_config()
        logger = setup_logging(config, replay_records=startup_records)
        configured = True

        configure_opengl_surface_format()
        app = QApplication(sys.argv)
        overlay = OrbOverlay(config)

        step_index = 0
        completed_cycles = 0
        demo_start = time.monotonic()

        # Feed simulated microphone level bursts during the listening phase
        audio_sim_timer = QTimer(overlay)
        audio_sim_timer.setInterval(40)

        def update_simulated_mic() -> None:
            if overlay.state == OverlayState.LISTENING:
                t = time.monotonic() - demo_start
                burst = max(0.0, math.sin(t * 5.2)) * (0.45 + 0.55 * abs(math.sin(t * 11.7)))
                overlay.set_audio_level(burst)
            else:
                overlay.set_audio_level(0.0)

        audio_sim_timer.timeout.connect(update_simulated_mic)
        audio_sim_timer.start()

        def advance_state() -> None:
            nonlocal step_index, completed_cycles
            if cycles > 0 and completed_cycles >= cycles:
                logger.info("Overlay demo finished %d cycle(s); exiting.", cycles)
                audio_sim_timer.stop()
                overlay.close()
                app.quit()
                return

            state, duration_ms = DEMO_SEQUENCE[step_index]
            logger.info("Demo state -> %s (%d ms)", state.value, duration_ms)
            overlay.set_state(state)

            step_index += 1
            if step_index >= len(DEMO_SEQUENCE):
                step_index = 0
                completed_cycles += 1

            QTimer.singleShot(duration_ms, advance_state)

        signal.signal(signal.SIGINT, lambda *_args: app.quit())
        sigint_pump = QTimer()
        sigint_pump.setInterval(200)
        sigint_pump.timeout.connect(lambda: None)
        sigint_pump.start()

        logger.info("Starting Jarvis 3D overlay demo (cycles=%s).", cycles or "infinite")
        QTimer.singleShot(0, advance_state)
        return app.exec()
    except Exception:
        if not configured:
            setup_logging(DEFAULT_CONFIG, replay_records=startup_records)
        import logging

        logging.getLogger("jarvis").exception("Error running overlay demo.")
        return 1
    finally:
        shutdown_logging()


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Jarvis Phase 2.5 3D overlay demo.")
    parser.add_argument(
        "--cycles",
        type=int,
        default=0,
        help="Number of full state cycles to run before exiting (0 = loop forever).",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    raise SystemExit(run_demo(cycles=max(0, args.cycles)))
