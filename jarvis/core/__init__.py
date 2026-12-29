"""Core configuration, logging, shared audio, and feedback utilities."""

from jarvis.core.audio import (
    AudioConfig,
    SharedAudioStream,
    audio_config_from_dict,
    compute_rms_level,
)
from jarvis.core.beep import play_beep
from jarvis.core.config import DEFAULT_CONFIG, load_config, load_env
from jarvis.core.logger import capture_startup_logs, setup_logging, shutdown_logging

__all__ = [
    "AudioConfig",
    "DEFAULT_CONFIG",
    "SharedAudioStream",
    "audio_config_from_dict",
    "capture_startup_logs",
    "compute_rms_level",
    "load_config",
    "load_env",
    "play_beep",
    "setup_logging",
    "shutdown_logging",
]
