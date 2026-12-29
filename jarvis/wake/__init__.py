"""Wake-word detection module for Jarvis."""

from jarvis.wake.logic import (
    WakeConfig,
    WakeDetection,
    WakeEvaluator,
    ensure_openwakeword_models,
    missing_onnx_model_files,
    resolve_wake_models,
    wake_config_from_dict,
)
from jarvis.wake.worker import WakeWordWorker

__all__ = [
    "WakeConfig",
    "WakeDetection",
    "WakeEvaluator",
    "WakeWordWorker",
    "ensure_openwakeword_models",
    "missing_onnx_model_files",
    "resolve_wake_models",
    "wake_config_from_dict",
]
