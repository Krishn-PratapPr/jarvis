"""Mic-free wake-word configuration, model discovery, and cooldown logic."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import logging
from pathlib import Path
import time
from typing import Any

from jarvis.core.config import DEFAULT_CONFIG

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WakeConfig:
    """Validated wake-word detection settings."""

    model: str = "hey_jarvis"
    custom_model_path: str = "models/hello_jarvis.onnx"
    inference_framework: str = "onnx"
    threshold: float = 0.5
    cooldown_seconds: float = 2.0
    beep_frequency: int = 880
    beep_duration_ms: int = 140
    listening_display_ms: int = 3000


@dataclass(frozen=True, slots=True)
class WakeDetection:
    """Represents a confirmed wake-word trigger."""

    model: str
    score: float
    timestamp: float


def _float_setting(
    value: Any,
    default: float,
    *,
    minimum: float,
    maximum: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    num = float(value)
    if num < minimum:
        return default
    if maximum is not None and num > maximum:
        return default
    return num


def _int_setting(value: Any, default: int, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        return default
    return value


def _str_setting(value: Any, default: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


def wake_config_from_dict(config: Mapping[str, Any] | None) -> WakeConfig:
    """Build a validated ``WakeConfig`` from a loaded config mapping."""
    defaults = DEFAULT_CONFIG["wake"]
    raw = config.get("wake", {}) if isinstance(config, Mapping) else {}
    if not isinstance(raw, Mapping):
        raw = {}

    framework = _str_setting(
        raw.get("inference_framework"), defaults["inference_framework"]
    ).lower()
    if framework not in {"onnx", "tflite"}:
        framework = defaults["inference_framework"]

    return WakeConfig(
        model=_str_setting(raw.get("model"), defaults["model"]),
        custom_model_path=_str_setting(
            raw.get("custom_model_path"), defaults["custom_model_path"]
        ),
        inference_framework=framework,
        threshold=_float_setting(
            raw.get("threshold"), defaults["threshold"], minimum=0.0, maximum=1.0
        ),
        cooldown_seconds=_float_setting(
            raw.get("cooldown_seconds"), defaults["cooldown_seconds"], minimum=0.0
        ),
        beep_frequency=_int_setting(
            raw.get("beep_frequency"), defaults["beep_frequency"], minimum=37
        ),
        beep_duration_ms=_int_setting(
            raw.get("beep_duration_ms"), defaults["beep_duration_ms"], minimum=10
        ),
        listening_display_ms=_int_setting(
            raw.get("listening_display_ms"), defaults["listening_display_ms"], minimum=250
        ),
    )


def resolve_wake_models(
    wake_config: WakeConfig,
    *,
    base_dir: str | Path | None = None,
) -> list[str]:
    """Return wake-word model list, including custom ``hello_jarvis.onnx`` if present."""
    models = [wake_config.model]
    custom_path = Path(wake_config.custom_model_path)
    if not custom_path.is_absolute() and base_dir is not None:
        custom_path = Path(base_dir) / custom_path

    if custom_path.is_file():
        models.append(str(custom_path))
        logger.info("Found custom wake-word model: %s", custom_path)
    else:
        logger.debug("Optional custom wake-word model not present: %s", custom_path)

    return models


def missing_onnx_model_files(model_name: str = "hey_jarvis") -> list[Path]:
    """Return expected openWakeWord ONNX model files that are not yet downloaded."""
    import openwakeword

    missing: list[Path] = []
    for feature_info in openwakeword.FEATURE_MODELS.values():
        onnx_path = Path(feature_info["model_path"].replace(".tflite", ".onnx"))
        if not onnx_path.is_file():
            missing.append(onnx_path)

    if model_name in openwakeword.MODELS:
        model_onnx = Path(openwakeword.MODELS[model_name]["model_path"].replace(".tflite", ".onnx"))
        if not model_onnx.is_file():
            missing.append(model_onnx)

    return missing


def ensure_openwakeword_models(
    wake_config: WakeConfig,
    *,
    download_fn: Callable[..., Any] | None = None,
    missing_fn: Callable[[str], list[Path]] | None = None,
) -> bool:
    """Download required openWakeWord ONNX models on first run if missing.

    Returns ``True`` if models are ready, ``False`` if download failed.
    """
    check_missing = missing_fn or missing_onnx_model_files
    missing = check_missing(wake_config.model)
    if not missing:
        return True

    logger.info(
        "Downloading openWakeWord models for '%s' (first run)...",
        wake_config.model,
    )
    try:
        if download_fn is None:
            from openwakeword.utils import download_models

            download_fn = download_models
        download_fn(model_names=[wake_config.model])
        return True
    except Exception as exc:
        logger.error("Failed to download openWakeWord models: %s", exc)
        return False


class WakeEvaluator:
    """Applies score thresholding and cooldown suppression to model predictions."""

    def __init__(
        self,
        threshold: float = 0.5,
        cooldown_seconds: float = 2.0,
        *,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._threshold = threshold
        self._cooldown_seconds = max(0.0, cooldown_seconds)
        self._clock = clock or time.monotonic
        self._last_trigger_at: float | None = None

    @property
    def threshold(self) -> float:
        return self._threshold

    @property
    def cooldown_seconds(self) -> float:
        return self._cooldown_seconds

    def reset(self) -> None:
        """Reset cooldown state."""
        self._last_trigger_at = None

    def evaluate(self, scores: Mapping[str, float]) -> WakeDetection | None:
        """Evaluate model scores and return a ``WakeDetection`` if triggered."""
        if not scores:
            return None

        best_model: str | None = None
        best_score = -1.0
        for model_name, raw_score in scores.items():
            try:
                score = float(raw_score)
            except (TypeError, ValueError):
                continue
            if score >= self._threshold and score > best_score:
                best_model = str(model_name)
                best_score = score

        if best_model is None:
            return None

        now = self._clock()
        if (
            self._last_trigger_at is not None
            and (now - self._last_trigger_at) < self._cooldown_seconds
        ):
            return None

        self._last_trigger_at = now
        return WakeDetection(model=best_model, score=best_score, timestamp=now)
