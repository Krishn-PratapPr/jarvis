"""Mic-free unit tests for wake-word logic, config, and shared audio stream."""

from __future__ import annotations

import queue
from pathlib import Path
import time

import numpy as np
from PyQt6.QtCore import QCoreApplication
import pytest
import sounddevice as sd

from jarvis.core.audio import AudioConfig, SharedAudioStream, audio_config_from_dict
from jarvis.core.config import DEFAULT_CONFIG
from jarvis.wake.logic import (
    WakeConfig,
    WakeEvaluator,
    ensure_openwakeword_models,
    resolve_wake_models,
    wake_config_from_dict,
)
from jarvis.wake.worker import WakeWordWorker


def test_audio_and_wake_config_parsing_and_sanitization() -> None:
    audio_cfg = audio_config_from_dict(
        {
            "audio": {
                "sample_rate": 16000,
                "channels": 1,
                "frame_samples": 1280,
                "device": "USB Mic",
            }
        }
    )
    assert audio_cfg.sample_rate == 16000
    assert audio_cfg.channels == 1
    assert audio_cfg.frame_samples == 1280
    assert audio_cfg.device == "USB Mic"

    bad_audio = audio_config_from_dict(
        {"audio": {"sample_rate": 100, "device": "   ", "frame_samples": -5}}
    )
    assert bad_audio.sample_rate == DEFAULT_CONFIG["audio"]["sample_rate"]
    assert bad_audio.frame_samples == DEFAULT_CONFIG["audio"]["frame_samples"]
    assert bad_audio.device is None

    wake_cfg = wake_config_from_dict(
        {
            "wake": {
                "threshold": 0.72,
                "cooldown_seconds": 3.5,
                "inference_framework": "ONNX",
                "beep_frequency": 1000,
            }
        }
    )
    assert wake_cfg.threshold == 0.72
    assert wake_cfg.cooldown_seconds == 3.5
    assert wake_cfg.inference_framework == "onnx"
    assert wake_cfg.beep_frequency == 1000

    bad_wake = wake_config_from_dict(
        {"wake": {"threshold": 1.5, "cooldown_seconds": -1, "inference_framework": "bad"}}
    )
    assert bad_wake.threshold == DEFAULT_CONFIG["wake"]["threshold"]
    assert bad_wake.cooldown_seconds == DEFAULT_CONFIG["wake"]["cooldown_seconds"]
    assert bad_wake.inference_framework == "onnx"


def test_resolve_wake_models_includes_custom_onnx_only_when_present(
    tmp_path: Path,
) -> None:
    cfg = WakeConfig(model="hey_jarvis", custom_model_path="models/hello_jarvis.onnx")

    assert resolve_wake_models(cfg, base_dir=tmp_path) == ["hey_jarvis"]

    custom_file = tmp_path / "models" / "hello_jarvis.onnx"
    custom_file.parent.mkdir(parents=True, exist_ok=True)
    custom_file.write_bytes(b"dummy-onnx")

    assert resolve_wake_models(cfg, base_dir=tmp_path) == [
        "hey_jarvis",
        str(custom_file),
    ]


def test_wake_evaluator_threshold_and_cooldown() -> None:
    now = 100.0
    evaluator = WakeEvaluator(threshold=0.5, cooldown_seconds=2.0, clock=lambda: now)

    # Below threshold -> no trigger
    assert evaluator.evaluate({"hey_jarvis": 0.49}) is None

    # Above threshold -> triggers once
    first = evaluator.evaluate({"hey_jarvis": 0.78, "hello_jarvis": 0.62})
    assert first is not None
    assert first.model == "hey_jarvis"
    assert first.score == pytest.approx(0.78)

    # Within cooldown -> suppressed
    now = 101.2
    assert evaluator.evaluate({"hey_jarvis": 0.95}) is None

    # After cooldown expires -> triggers again
    now = 102.1
    second = evaluator.evaluate({"hello_jarvis": 0.81})
    assert second is not None
    assert second.model == "hello_jarvis"


def test_ensure_openwakeword_models_downloads_only_when_missing(
    tmp_path: Path,
) -> None:
    cfg = WakeConfig(model="hey_jarvis")
    calls: list[list[str]] = []

    def fake_download(*, model_names: list[str]) -> None:
        calls.append(model_names)

    # Nothing missing -> no download
    assert ensure_openwakeword_models(
        cfg, download_fn=fake_download, missing_fn=lambda _name: []
    ) is True
    assert calls == []

    # Missing ONNX files -> downloads hey_jarvis
    assert ensure_openwakeword_models(
        cfg,
        download_fn=fake_download,
        missing_fn=lambda _name: [tmp_path / "hey_jarvis_v0.1.onnx"],
    ) is True
    assert calls == [["hey_jarvis"]]

    # Download failure -> returns False without raising
    def failing_download(*, model_names: list[str]) -> None:
        raise RuntimeError("offline")

    assert ensure_openwakeword_models(
        cfg,
        download_fn=failing_download,
        missing_fn=lambda _name: [tmp_path / "hey_jarvis_v0.1.onnx"],
    ) is False


def test_shared_audio_stream_fans_out_1280_sample_frames() -> None:
    class FakeInputStream:
        def __init__(self) -> None:
            self.reads = 0
            self.closed = False

        def start(self) -> None:
            pass

        def read(self, frames: int):
            self.reads += 1
            if self.reads > 3:
                time.sleep(0.02)
            sample = np.full((frames, 1), self.reads, dtype=np.int16)
            return sample, False

        def stop(self) -> None:
            pass

        def close(self) -> None:
            self.closed = True

    fake_stream = FakeInputStream()
    cfg = AudioConfig(sample_rate=16000, channels=1, frame_samples=1280, reconnect_interval_s=0.05)
    stream = SharedAudioStream(
        cfg,
        stream_factory=lambda _c: fake_stream,
        device_resolver=lambda _d: {"name": "Fake Mic"},
    )

    q1 = stream.subscribe()
    q2 = stream.subscribe()
    stream.start()
    try:
        frame1 = q1.get(timeout=1.0)
        frame2 = q2.get(timeout=1.0)
    finally:
        stream.stop()

    assert frame1.shape == (1280,)
    assert frame1.dtype == np.int16
    assert np.array_equal(frame1, frame2)
    assert fake_stream.closed is True


def test_shared_audio_stream_handles_missing_and_unplugged_mic_without_crashing() -> None:
    attempts = 0
    statuses: list[tuple[bool, str]] = []

    class UnpluggingStream:
        def __init__(self) -> None:
            self.calls = 0

        def start(self) -> None:
            pass

        def read(self, frames: int):
            self.calls += 1
            if self.calls == 1:
                return np.zeros((frames, 1), dtype=np.int16), False
            raise sd.PortAudioError("Device unavailable")

        def stop(self) -> None:
            pass

        def close(self) -> None:
            pass

    def flaky_factory(_cfg: AudioConfig):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise sd.PortAudioError("No input device")
        return UnpluggingStream()

    cfg = AudioConfig(reconnect_interval_s=0.05)
    stream = SharedAudioStream(
        cfg,
        stream_factory=flaky_factory,
        device_resolver=lambda _d: {"name": "USB Mic"},
        on_status=lambda avail, msg: statuses.append((avail, msg)),
    )

    q: queue.Queue[np.ndarray] = stream.subscribe()
    stream.start()
    try:
        frame = q.get(timeout=1.5)
        assert frame.shape == (1280,)
        # Wait briefly for the simulated unplug on read #2 to be caught safely.
        time.sleep(0.1)
    finally:
        stream.stop()

    assert attempts >= 2
    assert any(avail is False for avail, _ in statuses)
    assert any(avail is True for avail, _ in statuses)


def test_wake_word_worker_emits_signal_with_cooldown_and_handles_model_error() -> None:
    app = QCoreApplication.instance() or QCoreApplication([])

    class FakeAudioStream:
        def __init__(self) -> None:
            self.q: queue.Queue[np.ndarray] = queue.Queue()

        def subscribe(self) -> queue.Queue[np.ndarray]:
            return self.q

        def unsubscribe(self, _q: queue.Queue[np.ndarray]) -> None:
            pass

    class FakeModel:
        models = {"hey_jarvis": object()}

        def __init__(self) -> None:
            self.reset_calls = 0

        def predict(self, _frame: np.ndarray) -> dict[str, float]:
            return {"hey_jarvis": 0.9}

        def reset(self) -> None:
            self.reset_calls += 1

    fake_audio = FakeAudioStream()
    fake_model = FakeModel()
    worker = WakeWordWorker(
        fake_audio,  # type: ignore[arg-type]
        {"wake": {"threshold": 0.5, "cooldown_seconds": 5.0}},
        model_factory=lambda _models, _fw: fake_model,
        ensure_models_fn=lambda _cfg: True,
    )

    detections: list[tuple[str, float]] = []
    worker.wake_detected.connect(lambda name, score: detections.append((name, score)))

    # Feed two consecutive high-scoring frames; cooldown should limit to 1 signal.
    fake_audio.q.put(np.zeros(1280, dtype=np.int16))
    fake_audio.q.put(np.zeros(1280, dtype=np.int16))

    worker.start()
    deadline = time.monotonic() + 2.0
    while len(detections) < 1 and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    time.sleep(0.05)
    app.processEvents()
    worker.stop()

    assert len(detections) == 1
    assert detections[0][0] == "hey_jarvis"
    assert detections[0][1] == pytest.approx(0.9)
    assert fake_model.reset_calls == 1

    # Model initialization error should emit error_occurred and exit cleanly.
    errors: list[str] = []
    failing_worker = WakeWordWorker(
        fake_audio,  # type: ignore[arg-type]
        model_factory=lambda _models, _fw: (_ for _ in ()).throw(RuntimeError("bad onnx")),
        ensure_models_fn=lambda _cfg: True,
    )
    failing_worker.error_occurred.connect(errors.append)
    failing_worker.start()
    deadline = time.monotonic() + 2.0
    while not errors and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    failing_worker.stop()

    assert errors and "bad onnx" in errors[0]

