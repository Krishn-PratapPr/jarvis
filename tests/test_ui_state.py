"""Screen-free unit tests for Jarvis UI overlay state, animation, and layout."""

from __future__ import annotations

import numpy as np
import pytest

from jarvis.core.audio import compute_rms_level
from jarvis.core.config import DEFAULT_CONFIG
from jarvis.ui.state import (
    OverlayAnimator,
    OverlayState,
    ScreenRect,
    compute_bottom_center_position,
    hex_to_rgb_float,
    lerp_rgb,
    ui_config_from_dict,
)


def test_overlay_state_parse_accepts_case_insensitive_and_enum() -> None:
    assert OverlayState.parse(OverlayState.LISTENING) is OverlayState.LISTENING
    assert OverlayState.parse("  Thinking ") is OverlayState.THINKING
    assert OverlayState.parse("SPEAKING") is OverlayState.SPEAKING
    assert OverlayState.parse("hidden") is OverlayState.HIDDEN

    with pytest.raises(ValueError):
        OverlayState.parse("sleeping")


def test_ui_config_from_dict_defaults_480_and_sanitizes_invalid_values() -> None:
    default_cfg = ui_config_from_dict(None)
    assert default_cfg.window_size == 480
    assert default_cfg.appear_duration_ms == 400
    assert default_cfg.use_opengl is True

    cfg = ui_config_from_dict(
        {
            "ui": {
                "window_size": 240,
                "bottom_margin": 48,
                "fps": 60,
                "fade_duration_ms": -100,
                "orb_radius": 999,
                "use_opengl": False,
                "colors": {
                    "listening": "#112233",
                    "thinking": "not-a-hex",
                },
            }
        }
    )

    assert cfg.window_size == 240
    assert cfg.bottom_margin == 48
    assert cfg.fps == 60
    assert cfg.frame_interval_ms == 17
    assert cfg.fade_duration_ms == DEFAULT_CONFIG["ui"]["fade_duration_ms"]
    assert cfg.orb_radius == 80  # clamped to window_size // 3
    assert cfg.use_opengl is False
    assert cfg.colors.listening == "#112233"
    assert cfg.colors.thinking == DEFAULT_CONFIG["ui"]["colors"]["thinking"]


def test_compute_bottom_center_position_across_dpi_and_monitors() -> None:
    # Standard 1920x1080 with taskbar reducing available height to 1032
    x, y = compute_bottom_center_position(
        ScreenRect(x=0, y=0, width=1920, height=1032),
        window_size=480,
        bottom_margin=12,
    )
    assert (x, y) == (720, 540)

    # 4K screen at 150% DPI scaling -> logical 2560x1400 on secondary monitor at x=1920
    x_hidpi, y_hidpi = compute_bottom_center_position(
        ScreenRect(x=1920, y=0, width=2560, height=1400),
        window_size=480,
        bottom_margin=12,
    )
    assert (x_hidpi, y_hidpi) == (1920 + (2560 - 480) // 2, 1400 - 480 - 12)

    # Small screen clamp
    x_small, y_small = compute_bottom_center_position(
        ScreenRect(x=10, y=20, width=100, height=100),
        window_size=480,
        bottom_margin=12,
    )
    assert (x_small, y_small) == (10, 20)


def test_animator_fades_in_and_out_smoothly_at_60_fps() -> None:
    animator = OverlayAnimator(fade_duration_ms=250)
    initial = animator.step(1.0 / 60.0)
    assert initial.state is OverlayState.HIDDEN
    assert initial.visible is False
    assert initial.opacity == 0.0

    animator.set_state(OverlayState.LISTENING)
    opacities: list[float] = []
    for _ in range(16):  # ~267ms at 60 FPS
        frame = animator.step(1.0 / 60.0)
        opacities.append(frame.opacity)
        assert frame.visible is True
        assert frame.state is OverlayState.LISTENING

    assert opacities[0] > 0.0
    assert opacities[-1] == pytest.approx(1.0)
    assert all(b >= a for a, b in zip(opacities, opacities[1:]))

    # Transition to hidden should fade out while keeping previous visual state until 0
    animator.set_state(OverlayState.HIDDEN)
    mid_fade = animator.step(0.125)
    assert mid_fade.visible is True
    assert 0.0 < mid_fade.opacity < 1.0
    assert mid_fade.state is OverlayState.LISTENING

    # Complete fade-out
    for _ in range(10):
        end_fade = animator.step(0.05)
    assert end_fade.visible is False
    assert end_fade.opacity == 0.0
    assert end_fade.state is OverlayState.HIDDEN


def test_appear_growth_light_burst_and_hide_collapse() -> None:
    animator = OverlayAnimator(appear_duration_ms=400, hide_duration_ms=300)
    animator.set_state(OverlayState.LISTENING)

    early = animator.step(0.05)  # t = 50 ms
    for _ in range(3):
        mid = animator.step(0.05)  # t = 200 ms
    for _ in range(5):
        settled = animator.step(0.05)  # t = 450 ms (> 400 ms appear)

    assert early.orb_scale < mid.orb_scale < settled.orb_scale
    assert mid.burst > 0.4
    assert settled.burst == pytest.approx(0.0, abs=1e-6)

    animator.set_state(OverlayState.HIDDEN)
    collapsing = animator.step(0.1)
    assert collapsing.orb_scale < settled.orb_scale
    assert collapsing.opacity < 1.0


def test_animator_audio_reactivity_thinking_violet_shift_and_speaking_waves() -> None:
    animator = OverlayAnimator(appear_duration_ms=100, hide_duration_ms=100)
    animator.set_state(OverlayState.LISTENING)
    for _ in range(10):
        quiet = animator.step(0.02)

    animator.set_audio_level(0.95)
    loud = animator.step(0.05)
    assert loud.energy_level > quiet.energy_level
    assert loud.orb_scale > quiet.orb_scale

    # Measure quiet listening ring angular rate over dt=0.1
    animator.set_audio_level(0.0)
    for _ in range(10):
        quiet_settled = animator.step(0.05)
    quiet_next = animator.step(0.1)
    listen_rate = quiet_next.ring_phase - quiet_settled.ring_phase

    # Shift to thinking: color moves toward violet and rings spin faster
    animator.set_state(OverlayState.THINKING)
    for _ in range(12):
        think_prev = animator.step(0.05)
    think_next = animator.step(0.1)
    think_rate = think_next.ring_phase - think_prev.ring_phase

    violet_rgb = hex_to_rgb_float("#8B5CF6")
    assert think_next.thinking_mix > 0.7
    assert think_next.primary_rgb[0] > quiet.primary_rgb[0]
    assert abs(think_next.primary_rgb[0] - violet_rgb[0]) < 0.25
    assert think_rate > listen_rate * 1.5

    # Speaking produces simulated rhythmic wave level
    animator.set_state(OverlayState.SPEAKING)
    speaking_frames = [animator.step(0.05) for _ in range(8)]
    assert any(f.energy_level != speaking_frames[0].energy_level for f in speaking_frames)
    assert len(speaking_frames[-1].wave_rings) == 3


def test_color_helpers_and_compute_rms_level() -> None:
    assert hex_to_rgb_float("#FF0080") == pytest.approx((1.0, 0.0, 128 / 255.0))
    assert lerp_rgb((0.0, 0.0, 0.0), (1.0, 0.5, 0.25), 0.5) == pytest.approx(
        (0.5, 0.25, 0.125)
    )

    assert compute_rms_level(np.array([], dtype=np.int16)) == 0.0
    assert compute_rms_level(np.zeros(1280, dtype=np.int16)) == 0.0
    loud_frame = np.full(1280, 16000, dtype=np.int16)
    quiet_frame = np.full(1280, 500, dtype=np.int16)
    assert 0.0 < compute_rms_level(quiet_frame) < compute_rms_level(loud_frame) <= 1.0
