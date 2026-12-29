"""Demo script that cycles the Jarvis overlay through all visual states."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import signal
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from jarvis.core import (
    DEFAULT_CONFIG,
    capture_startup_logs,
    load_config,
    setup_logging,
    shutdown_logging,
)
from jarvis.ui import OrbOverlay, OverlayState

DEMO_SEQUENCE: tuple[tuple[OverlayState, int], ...] = (
    (OverlayState.LISTENING, 3000),
    (OverlayState.THINKING, 3000),
    (OverlayState.SPEAKING, 3000),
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

        app = QApplication(sys.argv)
        overlay = OrbOverlay(config)

        step_index = 0
        completed_cycles = 0

        def advance_state() -> None:
            nonlocal step_index, completed_cycles
            if cycles > 0 and completed_cycles >= cycles:
                logger.info("Overlay demo finished %d cycle(s); exiting.", cycles)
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

        # Allow Ctrl+C in terminal to quit Qt's event loop cleanly on Windows.
        signal.signal(signal.SIGINT, lambda *_args: app.quit())
        sigint_pump = QTimer()
        sigint_pump.setInterval(200)
        sigint_pump.timeout.connect(lambda: None)
        sigint_pump.start()

        logger.info("Starting Jarvis overlay demo (cycles=%s).", cycles or "infinite")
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
    parser = argparse.ArgumentParser(description="Jarvis Phase 1 overlay demo.")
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
