"""Screen-free overlay state machine, animation math, and placement logic."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
import math
import re
from typing import Any

from jarvis.core.config import DEFAULT_CONFIG

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class OverlayState(str, Enum):
    """Visual states supported by the Jarvis orb overlay."""

    HIDDEN = "hidden"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"

    @classmethod
    def parse(cls, value: str | OverlayState) -> OverlayState:
        """Parse a string or ``OverlayState`` into an ``OverlayState``."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            for member in cls:
                if member.value == normalized:
                    return member
        raise ValueError(f"Unsupported overlay state: {value!r}")


@dataclass(frozen=True, slots=True)
class ScreenRect:
    """Logical screen geometry rectangle in device-independent pixels."""

    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class UIColors:
    """Hex color palette for the orb overlay."""

    listening: str = "#38BDF8"
    thinking: str = "#A855F7"
    speaking: str = "#22D3EE"
    core: str = "#E0F2FE"


@dataclass(frozen=True, slots=True)
class UIConfig:
    """Validated UI overlay settings loaded from ``config.yaml``."""

    window_size: int = 180
    bottom_margin: int = 36
    fps: int = 60
    fade_duration_ms: int = 250
    orb_radius: int = 34
    colors: UIColors = field(default_factory=UIColors)

    @property
    def frame_interval_ms(self) -> int:
        """Millisecond timer interval matching configured FPS."""
        return max(1, round(1000 / self.fps))


def _int_setting(value: Any, default: int, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        return default
    return value


def _color_setting(value: Any, default: str) -> str:
    if isinstance(value, str) and _HEX_COLOR_RE.match(value.strip()):
        return value.strip()
    return default


def ui_config_from_dict(config: Mapping[str, Any] | None) -> UIConfig:
    """Build a validated ``UIConfig`` from a loaded config mapping."""
    defaults = DEFAULT_CONFIG["ui"]
    ui_raw = config.get("ui", {}) if isinstance(config, Mapping) else {}
    if not isinstance(ui_raw, Mapping):
        ui_raw = {}

    colors_raw = ui_raw.get("colors", {})
    if not isinstance(colors_raw, Mapping):
        colors_raw = {}
    default_colors = defaults["colors"]

    colors = UIColors(
        listening=_color_setting(colors_raw.get("listening"), default_colors["listening"]),
        thinking=_color_setting(colors_raw.get("thinking"), default_colors["thinking"]),
        speaking=_color_setting(colors_raw.get("speaking"), default_colors["speaking"]),
        core=_color_setting(colors_raw.get("core"), default_colors["core"]),
    )

    window_size = _int_setting(ui_raw.get("window_size"), defaults["window_size"], minimum=64)
    orb_radius = _int_setting(ui_raw.get("orb_radius"), defaults["orb_radius"], minimum=8)
    orb_radius = min(orb_radius, max(8, window_size // 3))

    return UIConfig(
        window_size=window_size,
        bottom_margin=_int_setting(
            ui_raw.get("bottom_margin"), defaults["bottom_margin"], minimum=0
        ),
        fps=_int_setting(ui_raw.get("fps"), defaults["fps"], minimum=1),
        fade_duration_ms=_int_setting(
            ui_raw.get("fade_duration_ms"), defaults["fade_duration_ms"], minimum=1
        ),
        orb_radius=orb_radius,
        colors=colors,
    )


def compute_bottom_center_position(
    screen_rect: ScreenRect,
    window_size: int,
    bottom_margin: int,
) -> tuple[int, int]:
    """Compute top-left ``(x, y)`` to place a square overlay at bottom-center."""
    x = screen_rect.x + (screen_rect.width - window_size) // 2
    y = screen_rect.y + screen_rect.height - window_size - bottom_margin
    x = max(screen_rect.x, x)
    y = max(screen_rect.y, y)
    return x, y


def smoothstep(t: float) -> float:
    """Smooth cubic Hermite interpolation clamped to ``[0.0, 1.0]``."""
    clamped = max(0.0, min(1.0, t))
    return clamped * clamped * (3.0 - 2.0 * clamped)


@dataclass(frozen=True, slots=True)
class OrbFrame:
    """Computed animation frame parameters for ``QPainter`` rendering."""

    state: OverlayState
    opacity: float
    visible: bool
    orb_scale: float
    glow_strength: float
    rotation_deg: float
    pulse_rings: tuple[tuple[float, float], ...]
    wave_rings: tuple[tuple[float, float, float], ...]


class OverlayAnimator:
    """Drives state transitions, fade-in/out opacity, and 60 FPS orb motion."""

    def __init__(self, fade_duration_ms: int = 250) -> None:
        self._fade_duration_s = max(0.001, fade_duration_ms / 1000.0)
        self._target_state = OverlayState.HIDDEN
        self._visual_state = OverlayState.HIDDEN
        self._fade_progress = 0.0
        self._elapsed_s = 0.0

    @property
    def target_state(self) -> OverlayState:
        """Most recently requested overlay state."""
        return self._target_state

    @property
    def visual_state(self) -> OverlayState:
        """Currently rendered state (retained during fade-out)."""
        return self._visual_state

    @property
    def opacity(self) -> float:
        """Current eased window opacity in ``[0.0, 1.0]``."""
        return smoothstep(self._fade_progress)

    def set_state(self, state: OverlayState | str) -> None:
        """Transition smoothly to ``state``."""
        parsed = OverlayState.parse(state)
        self._target_state = parsed
        if parsed != OverlayState.HIDDEN:
            self._visual_state = parsed

    def step(self, dt_seconds: float) -> OrbFrame:
        """Advance animation clock by ``dt_seconds`` and return frame values."""
        dt = max(0.0, min(0.1, dt_seconds))
        self._elapsed_s += dt

        fade_delta = dt / self._fade_duration_s
        if self._target_state == OverlayState.HIDDEN:
            self._fade_progress = max(0.0, self._fade_progress - fade_delta)
            if self._fade_progress == 0.0:
                self._visual_state = OverlayState.HIDDEN
        else:
            self._fade_progress = min(1.0, self._fade_progress + fade_delta)

        opacity = smoothstep(self._fade_progress)
        visible = opacity > 0.0 or self._target_state != OverlayState.HIDDEN
        state = self._visual_state

        if state == OverlayState.LISTENING:
            return self._listening_frame(opacity, visible)
        if state == OverlayState.THINKING:
            return self._thinking_frame(opacity, visible)
        if state == OverlayState.SPEAKING:
            return self._speaking_frame(opacity, visible)

        return OrbFrame(
            state=OverlayState.HIDDEN,
            opacity=0.0,
            visible=visible,
            orb_scale=1.0,
            glow_strength=0.0,
            rotation_deg=0.0,
            pulse_rings=(),
            wave_rings=(),
        )

    def _listening_frame(self, opacity: float, visible: bool) -> OrbFrame:
        breath = math.sin(self._elapsed_s * 3.2)
        orb_scale = 1.0 + 0.08 * breath
        glow_strength = 0.78 + 0.22 * breath

        rings: list[tuple[float, float]] = []
        for offset in (0.0, 0.5):
            cycle = (self._elapsed_s * 0.65 + offset) % 1.0
            radius_factor = 1.05 + 1.05 * cycle
            ring_alpha = (1.0 - cycle) * 0.65
            rings.append((radius_factor, ring_alpha))

        return OrbFrame(
            state=OverlayState.LISTENING,
            opacity=opacity,
            visible=visible,
            orb_scale=orb_scale,
            glow_strength=glow_strength,
            rotation_deg=0.0,
            pulse_rings=tuple(rings),
            wave_rings=(),
        )

    def _thinking_frame(self, opacity: float, visible: bool) -> OrbFrame:
        shimmer = math.sin(self._elapsed_s * 4.5)
        orb_scale = 0.98 + 0.03 * shimmer
        glow_strength = 0.85 + 0.15 * shimmer
        rotation_deg = (self._elapsed_s * 180.0) % 360.0

        return OrbFrame(
            state=OverlayState.THINKING,
            opacity=opacity,
            visible=visible,
            orb_scale=orb_scale,
            glow_strength=glow_strength,
            rotation_deg=rotation_deg,
            pulse_rings=(),
            wave_rings=(),
        )

    def _speaking_frame(self, opacity: float, visible: bool) -> OrbFrame:
        voice_env = 0.55 + 0.45 * abs(math.sin(self._elapsed_s * 7.5))
        harmonic = 0.5 + 0.5 * math.sin(self._elapsed_s * 13.0)
        energy = 0.6 * voice_env + 0.4 * harmonic
        orb_scale = 0.96 + 0.18 * energy
        glow_strength = 0.75 + 0.35 * energy

        waves: list[tuple[float, float, float]] = []
        for idx in range(3):
            phase = self._elapsed_s * (5.5 + idx * 1.8) + idx * 1.1
            modulation = 0.5 + 0.5 * math.sin(phase)
            radius_factor = 1.18 + idx * 0.28 + 0.14 * modulation
            alpha = max(0.15, (0.72 - idx * 0.18) * (0.55 + 0.45 * modulation))
            waves.append((radius_factor, alpha, modulation))

        return OrbFrame(
            state=OverlayState.SPEAKING,
            opacity=opacity,
            visible=visible,
            orb_scale=orb_scale,
            glow_strength=glow_strength,
            rotation_deg=(self._elapsed_s * 60.0) % 360.0,
            pulse_rings=(),
            wave_rings=tuple(waves),
        )
