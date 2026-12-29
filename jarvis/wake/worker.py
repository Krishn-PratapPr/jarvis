"""Background Qt worker thread for openWakeWord detection."""

from __future__ import annotations

from collections.abc import Callable, Mapping
import logging
import queue
import threading
from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from jarvis.core.audio import SharedAudioStream
from jarvis.wake.logic import (
    WakeConfig,
    WakeEvaluator,
    ensure_openwakeword_models,
    resolve_wake_models,
    wake_config_from_dict,
)

logger = logging.getLogger(__name__)


def _default_model_factory(
    wakeword_models: list[str],
    inference_framework: str,
) -> Any:
    from openwakeword.model import Model

    return Model(
        wakeword_models=wakeword_models,
        inference_framework=inference_framework,
    )


class WakeWordWorker(QThread):
    """Consumes shared microphone frames and emits Qt signals on wake detection."""

    wake_detected = pyqtSignal(str, float)
    error_occurred = pyqtSignal(str)
    ready = pyqtSignal(list)

    def __init__(
        self,
        audio_stream: SharedAudioStream,
        config: Mapping[str, Any] | None = None,
        *,
        model_factory: Callable[[list[str], str], Any] | None = None,
        ensure_models_fn: Callable[[WakeConfig], bool] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._audio_stream = audio_stream
        self._wake_config = wake_config_from_dict(config)
        self._model_factory = model_factory or _default_model_factory
        self._ensure_models_fn = ensure_models_fn or ensure_openwakeword_models
        self._evaluator = WakeEvaluator(
            threshold=self._wake_config.threshold,
            cooldown_seconds=self._wake_config.cooldown_seconds,
        )
        self._stop_event = threading.Event()

    @property
    def wake_config(self) -> WakeConfig:
        """Active wake-word configuration."""
        return self._wake_config

    def stop(self, timeout_ms: int = 3000) -> None:
        """Signal the worker thread to stop and wait for exit."""
        self._stop_event.set()
        if self.isRunning():
            self.wait(timeout_ms)

    def run(self) -> None:
        self._stop_event.clear()
        if not self._ensure_models_fn(self._wake_config):
            msg = "Wake-word models are unavailable; wake detection is disabled."
            self.error_occurred.emit(msg)
            return

        models_to_load = resolve_wake_models(self._wake_config)
        try:
            oww_model = self._model_factory(
                models_to_load,
                self._wake_config.inference_framework,
            )
        except Exception as exc:
            msg = f"Failed to initialize openWakeWord model(s) {models_to_load}: {exc}"
            logger.exception(msg)
            self.error_occurred.emit(msg)
            return

        loaded_names = list(getattr(oww_model, "models", {}).keys()) or models_to_load
        logger.info(
            "Wake-word listener ready (framework=%s, threshold=%.2f, models=%s).",
            self._wake_config.inference_framework,
            self._wake_config.threshold,
            loaded_names,
        )
        self.ready.emit(loaded_names)

        frame_queue = self._audio_stream.subscribe()
        try:
            while not self._stop_event.is_set():
                try:
                    frame = frame_queue.get(timeout=0.2)
                except queue.Empty:
                    continue

                try:
                    scores = oww_model.predict(frame)
                except Exception as exc:
                    logger.error("Wake-word inference failed on audio frame: %s", exc)
                    continue

                detection = self._evaluator.evaluate(scores)
                if detection is not None:
                    logger.info(
                        "Wake word detected: %s (score=%.3f).",
                        detection.model,
                        detection.score,
                    )
                    reset_fn = getattr(oww_model, "reset", None)
                    if callable(reset_fn):
                        try:
                            reset_fn()
                        except Exception:
                            pass
                    self.wake_detected.emit(detection.model, detection.score)
        finally:
            self._audio_stream.unsubscribe(frame_queue)
            logger.info("Wake-word worker stopped.")
