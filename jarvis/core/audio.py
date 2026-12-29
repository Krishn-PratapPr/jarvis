"""Shared 16 kHz mono microphone input stream with subscriber fan-out."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import logging
import queue
import threading
from typing import Any

import numpy as np
import sounddevice as sd

from jarvis.core.config import DEFAULT_CONFIG

logger = logging.getLogger(__name__)


def compute_rms_level(frame: np.ndarray) -> float:
    """Return a perceptual normalized microphone level in ``[0.0, 1.0]``."""
    arr = np.asarray(frame, dtype=np.float32)
    if arr.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(np.square(arr / 32768.0))))
    return float(min(1.0, max(0.0, (rms * 6.5) ** 0.75)))


@dataclass(frozen=True, slots=True)
class AudioConfig:
    """Validated microphone capture settings."""

    sample_rate: int = 16000
    channels: int = 1
    frame_samples: int = 1280
    device: int | str | None = None
    reconnect_interval_s: float = 2.0


def _int_setting(value: Any, default: int, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        return default
    return value


def _device_setting(value: Any) -> int | str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    return None


def audio_config_from_dict(config: Mapping[str, Any] | None) -> AudioConfig:
    """Build an ``AudioConfig`` from a loaded config mapping."""
    defaults = DEFAULT_CONFIG["audio"]
    raw = config.get("audio", {}) if isinstance(config, Mapping) else {}
    if not isinstance(raw, Mapping):
        raw = {}

    return AudioConfig(
        sample_rate=_int_setting(raw.get("sample_rate"), defaults["sample_rate"], minimum=8000),
        channels=_int_setting(raw.get("channels"), defaults["channels"], minimum=1),
        frame_samples=_int_setting(raw.get("frame_samples"), defaults["frame_samples"], minimum=160),
        device=_device_setting(raw.get("device", defaults["device"])),
    )


def _default_stream_factory(cfg: AudioConfig) -> Any:
    return sd.InputStream(
        samplerate=cfg.sample_rate,
        blocksize=cfg.frame_samples,
        device=cfg.device,
        channels=cfg.channels,
        dtype="int16",
    )


def _default_device_resolver(device: int | str | None) -> Any:
    return sd.query_devices(device, kind="input")


class SharedAudioStream:
    """Captures one shared microphone stream in a worker thread and fans out frames."""

    def __init__(
        self,
        config: AudioConfig | Mapping[str, Any] | None = None,
        *,
        stream_factory: Callable[[AudioConfig], Any] | None = None,
        device_resolver: Callable[[int | str | None], Any] | None = None,
        on_status: Callable[[bool, str], None] | None = None,
    ) -> None:
        if isinstance(config, AudioConfig):
            self._config = config
        else:
            self._config = audio_config_from_dict(config)

        self._stream_factory = stream_factory or _default_stream_factory
        self._device_resolver = device_resolver or _default_device_resolver
        self._on_status = on_status

        self._subscribers: set[queue.Queue[np.ndarray]] = set()
        self._sub_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._mic_available = False

    @property
    def config(self) -> AudioConfig:
        """Active audio capture configuration."""
        return self._config

    @property
    def is_running(self) -> bool:
        """Whether the capture worker thread is active."""
        return self._thread is not None and self._thread.is_alive()

    @property
    def mic_available(self) -> bool:
        """Whether the microphone stream is currently open and reading."""
        return self._mic_available

    def subscribe(self, maxsize: int = 64) -> queue.Queue[np.ndarray]:
        """Register a consumer queue receiving 1D ``int16`` audio frames."""
        q: queue.Queue[np.ndarray] = queue.Queue(maxsize=max(1, maxsize))
        with self._sub_lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, subscriber_queue: queue.Queue[np.ndarray]) -> None:
        """Remove a consumer queue."""
        with self._sub_lock:
            self._subscribers.discard(subscriber_queue)

    def start(self) -> None:
        """Start the background microphone reader thread."""
        if self.is_running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="jarvis-shared-audio",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Stop the background microphone reader thread cleanly."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None
        self._set_status(False, "Audio stream stopped.")

    def _set_status(self, available: bool, message: str) -> None:
        changed = self._mic_available != available
        self._mic_available = available
        if changed and self._on_status is not None:
            try:
                self._on_status(available, message)
            except Exception:
                logger.exception("Error in SharedAudioStream status callback.")

    def _publish(self, frame: np.ndarray) -> None:
        with self._sub_lock:
            subscribers = list(self._subscribers)

        for q in subscribers:
            if q.full():
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
            try:
                q.put_nowait(frame)
            except queue.Full:
                pass

    def _open_stream(self) -> Any:
        device_info = self._device_resolver(self._config.device)
        stream = self._stream_factory(self._config)
        stream.start()
        device_name = (
            device_info.get("name", "default")
            if isinstance(device_info, Mapping)
            else str(self._config.device or "default")
        )
        logger.info(
            "Shared microphone stream started (%s, %d Hz, %d ch, %d samples/frame).",
            device_name,
            self._config.sample_rate,
            self._config.channels,
            self._config.frame_samples,
        )
        self._set_status(True, f"Microphone connected: {device_name}")
        return stream

    @staticmethod
    def _close_stream(stream: Any) -> None:
        if stream is None:
            return
        for method_name in ("stop", "close"):
            method = getattr(stream, method_name, None)
            if callable(method):
                try:
                    method()
                except Exception:
                    pass

    def _run_loop(self) -> None:
        last_error_msg: str | None = None
        while not self._stop_event.is_set():
            stream = None
            try:
                stream = self._open_stream()
                last_error_msg = None
                while not self._stop_event.is_set():
                    data, overflowed = stream.read(self._config.frame_samples)
                    if overflowed:
                        logger.debug("Audio input buffer overflow detected.")
                    arr = np.asarray(data, dtype=np.int16)
                    if arr.ndim > 1:
                        arr = arr[:, 0]
                    frame = np.ascontiguousarray(arr.reshape(-1), dtype=np.int16)
                    if frame.size > 0:
                        self._publish(frame)
            except (sd.PortAudioError, ValueError, OSError, RuntimeError) as exc:
                msg = f"Microphone unavailable or disconnected: {exc}"
                if msg != last_error_msg:
                    logger.error(msg)
                    last_error_msg = msg
                self._set_status(False, msg)
            except Exception as exc:
                msg = f"Unexpected microphone stream error: {exc}"
                if msg != last_error_msg:
                    logger.exception(msg)
                    last_error_msg = msg
                self._set_status(False, msg)
            finally:
                self._close_stream(stream)

            if not self._stop_event.is_set():
                self._stop_event.wait(self._config.reconnect_interval_s)
