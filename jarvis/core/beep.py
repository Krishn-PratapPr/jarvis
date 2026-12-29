"""Short non-blocking notification beep helper for Windows."""

from __future__ import annotations

import logging
import threading

try:
    import winsound
except ImportError:  # pragma: no cover - Windows target platform
    winsound = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)


def _emit_beep(frequency: int, duration_ms: int) -> None:
    if winsound is None:
        logger.debug("winsound is unavailable; skipping wake beep.")
        return

    freq = max(37, min(32767, int(frequency)))
    dur = max(10, int(duration_ms))
    try:
        winsound.Beep(freq, dur)
    except (RuntimeError, OSError, ValueError) as exc:
        logger.warning("Could not play wake beep: %s", exc)


def play_beep(frequency: int = 880, duration_ms: int = 140, *, blocking: bool = False) -> None:
    """Play a short confirmation tone without blocking the caller by default."""
    if blocking:
        _emit_beep(frequency, duration_ms)
        return

    thread = threading.Thread(
        target=_emit_beep,
        args=(frequency, duration_ms),
        name="jarvis-wake-beep",
        daemon=True,
    )
    thread.start()
