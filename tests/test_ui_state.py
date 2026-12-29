"""Screen-free unit tests for Jarvis UI overlay state, animation, and layout."""

from __future__ import annotations

import pytest

from jarvis.core.config import DEFAULT_CONFIG
from jarvis.ui.state import (
    OverlayAnimator,
    OverlayState,
    ScreenRect,
    compute_bottom_center_position,
    ui_config_from_dict,
)


def test_overlay_state_parse_accepts_case_insensitive_and_enum() -> None:
    assert OverlayState.parse(OverlayState.LISTENING) is OverlayState.LISTENING
    assert OverlayState.parse("  Thinking ") is OverlayState.THINKING
    assert OverlayState.parse("SPEAKING") is OverlayState.SPEAKING
    assert OverlayState.parse("hidden") is OverlayState.HIDDEN

    with pytest.raises(ValueError):
        OverlayState.parse("sleeping")


def test_ui_config_from_dict_merges_and_sanitizes_invalid_values() -> None:
    cfg = ui_config_from_dict(
        {
            "ui": {
                "window_size": 240,
                "bottom_margin": 48,
                "fps": 60,
                "fade_duration_ms": -100,
                "orb_radius": 999,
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
    assert cfg.colors.listening == "#112233"
    assert cfg.colors.thinking == DEFAULT_CONFIG["ui"]["colors"]["thinking"]


def test_compute_bottom_center_position_across_dpi_and_monitors() -> None:
    # Standard 1920x1080 with taskbar reducing available height to 1032
    x, y = compute_bottom_center_position(
        ScreenRect(x=0, y=0, width=1920, height=1032),
        window_size=180,
        bottom_margin=36,
    )
    assert (x, y) == (870, 816)

    # 4K screen at 150% DPI scaling -> logical 2560x1400 on secondary monitor at x=1920
    x_hidpi, y_hidpi = compute_bottom_center_position(
        ScreenRect(x=1920, y=0, width=2560, height=1400),
        window_size=180,
        bottom_margin=36,
    )
    assert (x_hidpi, y_hidpi) == (1920 + (2560 - 180) // 2, 1400 - 180 - 36)

    # Small screen clamp
    x_small, y_small = compute_bottom_center_position(
        ScreenRect(x=10, y=20, width=100, height=100),
        window_size=180,
        bottom_margin=36,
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


def test_animator_state_specific_motion_parameters() -> None:
    animator = OverlayAnimator(fade_duration_ms=100)

    animator.set_state(OverlayState.LISTENING)
    listening_frame = animator.step(0.1)
    assert len(listening_frame.pulse_rings) == 2
    assert listening_frame.wave_rings == ()

    animator.set_state(OverlayState.THINKING)
    t1 = animator.step(0.1)
    t2 = animator.step(0.1)
    assert t1.rotation_deg != t2.rotation_deg
    assert t2.pulse_rings == ()
    assert t2.wave_rings == ()

    animator.set_state(OverlayState.SPEAKING)
    speaking_frame = animator.step(0.1)
    assert len(speaking_frame.wave_rings) == 3
    assert speaking_frame.pulse_rings == ()
