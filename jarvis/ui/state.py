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

    listening: str = "#00E5FF"
    thinking: str = "#8B5CF6"
    speaking: str = "#38BDF8"
    core: str = "#E0F7FF"


@dataclass(frozen=True, slots=True)
class UIConfig:
    """Validated UI overlay settings loaded from ``config.yaml``."""

    window_size: int = 480
    bottom_margin: int = 12
    fps: int = 60
    fade_duration_ms: int = 300
    appear_duration_ms: int = 400
    hide_duration_ms: int = 300
    orb_radius: int = 100
    use_opengl: bool = True
    colors: UIColors = field(default_factory=UIColors)

    @property
    def frame_interval_ms(self) -> int:
        """Millisecond timer interval matching configured FPS."""
        return max(1, round(1000 / self.fps))


def _int_setting(value: Any, default: int, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        return default
    return value


def _bool_setting(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _color_setting(value: Any, default: str) -> str:
    if isinstance(value, str) and _HEX_COLOR_RE.match(value.strip()):
        return value.strip()
    return default


def hex_to_rgb_float(hex_color: str) -> tuple[float, float, float]:
    """Convert ``#RRGGBB`` to normalized ``(r, g, b)`` floats in ``[0.0, 1.0]``."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        return (0.0, 0.9, 1.0)
    r = int(cleaned[0:2], 16) / 255.0
    g = int(cleaned[2:4], 16) / 255.0
    b = int(cleaned[4:6], 16) / 255.0
    return (r, g, b)


def lerp_rgb(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    """Linearly interpolate between two RGB tuples."""
    k = max(0.0, min(1.0, t))
    return (
        a[0] + (b[0] - a[0]) * k,
        a[1] + (b[1] - a[1]) * k,
        a[2] + (b[2] - a[2]) * k,
    )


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

    fade_ms = _int_setting(
        ui_raw.get("fade_duration_ms"), defaults["fade_duration_ms"], minimum=1
    )
    appear_ms = _int_setting(
        ui_raw.get("appear_duration_ms"), defaults["appear_duration_ms"], minimum=1
    )
    hide_ms = _int_setting(
        ui_raw.get("hide_duration_ms"), defaults["hide_duration_ms"], minimum=1
    )

    return UIConfig(
        window_size=window_size,
        bottom_margin=_int_setting(
            ui_raw.get("bottom_margin"), defaults["bottom_margin"], minimum=0
        ),
        fps=_int_setting(ui_raw.get("fps"), defaults["fps"], minimum=1),
        fade_duration_ms=fade_ms,
        appear_duration_ms=appear_ms,
        hide_duration_ms=hide_ms,
        orb_radius=orb_radius,
        use_opengl=_bool_setting(ui_raw.get("use_opengl"), defaults["use_opengl"]),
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


def ease_out_cubic(t: float) -> float:
    """Decelerating cubic ease clamped to ``[0.0, 1.0]``."""
    clamped = max(0.0, min(1.0, t))
    inv = 1.0 - clamped
    return 1.0 - inv * inv * inv


@dataclass(frozen=True, slots=True)
class OrbFrame:
    """Computed animation frame parameters for OpenGL and fallback rendering."""

    state: OverlayState
    opacity: float
    visible: bool
    orb_scale: float
    glow_strength: float
    rotation_deg: float
    pulse_rings: tuple[tuple[float, float], ...]
    wave_rings: tuple[tuple[float, float, float], ...]
    elapsed_s: float = 0.0
    ring_phase: float = 0.0
    burst: float = 0.0
    energy_level: float = 0.0
    primary_rgb: tuple[float, float, float] = (0.0, 0.9, 1.0)
    secondary_rgb: tuple[float, float, float] = (0.14, 0.48, 0.98)
    core_rgb: tuple[float, float, float] = (0.88, 0.97, 1.0)
    thinking_mix: float = 0.0
    speaking_mix: float = 0.0


class OverlayAnimator:
    """Drives state transitions, appear burst, audio reactivity, and 60 FPS motion."""

    def __init__(
        self,
        fade_duration_ms: int = 300,
        *,
        appear_duration_ms: int | None = None,
        hide_duration_ms: int | None = None,
        colors: UIColors | None = None,
    ) -> None:
        appear_ms = fade_duration_ms if appear_duration_ms is None else appear_duration_ms
        hide_ms = fade_duration_ms if hide_duration_ms is None else hide_duration_ms
        self._appear_duration_s = max(0.001, appear_ms / 1000.0)
        self._hide_duration_s = max(0.001, hide_ms / 1000.0)
        self._colors = colors or UIColors()

        self._target_state = OverlayState.HIDDEN
        self._visual_state = OverlayState.HIDDEN
        self._fade_progress = 0.0
        self._elapsed_s = 0.0
        self._ring_phase = 0.0
        self._appearing = False

        self._target_audio_level = 0.0
        self._smoothed_audio_level = 0.0
        self._ring_speed = 1.0
        self._thinking_mix = 0.0
        self._speaking_mix = 0.0

        self._listening_rgb = hex_to_rgb_float(self._colors.listening)
        self._thinking_rgb = hex_to_rgb_float(self._colors.thinking)
        self._speaking_rgb = hex_to_rgb_float(self._colors.speaking)
        self._core_rgb = hex_to_rgb_float(self._colors.core)
        self._current_rgb = self._listening_rgb

    @classmethod
    def from_ui_config(cls, ui_config: UIConfig) -> OverlayAnimator:
        """Create an ``OverlayAnimator`` configured from ``UIConfig``."""
        return cls(
            fade_duration_ms=ui_config.fade_duration_ms,
            appear_duration_ms=ui_config.appear_duration_ms,
            hide_duration_ms=ui_config.hide_duration_ms,
            colors=ui_config.colors,
        )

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

    def set_audio_level(self, level: float) -> None:
        """Update normalized live microphone level in ``[0.0, 1.0]``."""
        self._target_audio_level = max(0.0, min(1.0, float(level)))

    def _state_rgb(self, state: OverlayState) -> tuple[float, float, float]:
        if state == OverlayState.THINKING:
            return self._thinking_rgb
        if state == OverlayState.SPEAKING:
            return self._speaking_rgb
        return self._listening_rgb

    def set_state(self, state: OverlayState | str) -> None:
        """Transition smoothly to ``state``."""
        parsed = OverlayState.parse(state)
        was_hidden = self._fade_progress == 0.0 and self._target_state == OverlayState.HIDDEN
        self._target_state = parsed
        if parsed != OverlayState.HIDDEN:
            if was_hidden:
                self._appearing = True
                self._current_rgb = self._state_rgb(parsed)
                self._thinking_mix = 1.0 if parsed == OverlayState.THINKING else 0.0
                self._speaking_mix = 1.0 if parsed == OverlayState.SPEAKING else 0.0
            self._visual_state = parsed
        else:
            self._appearing = False

    def step(self, dt_seconds: float) -> OrbFrame:
        """Advance animation clock by ``dt_seconds`` and return frame values."""
        dt = max(0.0, min(0.1, dt_seconds))
        self._elapsed_s += dt

        if self._target_state == OverlayState.HIDDEN:
            self._fade_progress = max(
                0.0, self._fade_progress - (dt / self._hide_duration_s)
            )
            if self._fade_progress == 0.0:
                self._visual_state = OverlayState.HIDDEN
                self._appearing = False
        else:
            self._fade_progress = min(
                1.0, self._fade_progress + (dt / self._appear_duration_s)
            )
            if self._fade_progress >= 1.0:
                self._appearing = False

        opacity = smoothstep(self._fade_progress)
        visible = opacity > 0.0 or self._target_state != OverlayState.HIDDEN
        state = self._visual_state

        if state == OverlayState.HIDDEN:
            return OrbFrame(
                state=OverlayState.HIDDEN,
                opacity=0.0,
                visible=visible,
                orb_scale=0.04,
                glow_strength=0.0,
                rotation_deg=0.0,
                pulse_rings=(),
                wave_rings=(),
                elapsed_s=self._elapsed_s,
                ring_phase=self._ring_phase,
                burst=0.0,
                energy_level=0.0,
                primary_rgb=self._current_rgb,
                secondary_rgb=(0.12, 0.44, 0.96),
                core_rgb=self._core_rgb,
                thinking_mix=0.0,
                speaking_mix=0.0,
            )

        # Smooth audio reactivity (fast attack, gentle decay)
        if self._target_audio_level > self._smoothed_audio_level:
            audio_alpha = 1.0 - math.exp(-dt * 24.0)
        else:
            audio_alpha = 1.0 - math.exp(-dt * 8.0)
        self._smoothed_audio_level += (
            self._target_audio_level - self._smoothed_audio_level
        ) * audio_alpha

        # Simulated rhythmic speaking envelope when in speaking state
        speech_mod = (
            0.48
            + 0.28 * math.sin(self._elapsed_s * 8.5)
            + 0.24 * abs(math.sin(self._elapsed_s * 14.2 + 0.7))
        )
        speech_level = max(0.15, min(1.0, speech_mod))

        if state == OverlayState.SPEAKING:
            energy_level = speech_level
        elif state == OverlayState.LISTENING:
            energy_level = self._smoothed_audio_level
        else:
            energy_level = 0.25 + 0.1 * math.sin(self._elapsed_s * 3.0)

        # Smooth color & state mix transitions
        color_blend = 1.0 - math.exp(-dt * 6.5) if dt > 0.0 else 1.0
        target_rgb = self._state_rgb(state)
        self._current_rgb = lerp_rgb(self._current_rgb, target_rgb, color_blend)

        target_thinking = 1.0 if state == OverlayState.THINKING else 0.0
        target_speaking = 1.0 if state == OverlayState.SPEAKING else 0.0
        self._thinking_mix += (target_thinking - self._thinking_mix) * color_blend
        self._speaking_mix += (target_speaking - self._speaking_mix) * color_blend

        # Deep blue secondary accent shifting toward magenta-violet when thinking
        blue_accent = (0.10, 0.42, 0.96)
        violet_accent = (0.38, 0.18, 0.92)
        secondary_rgb = lerp_rgb(blue_accent, violet_accent, self._thinking_mix)

        # Ring speed accelerates smoothly during thinking and reacts to audio
        target_speed = 1.0 + 1.85 * self._thinking_mix + 0.9 * energy_level
        self._ring_speed += (target_speed - self._ring_speed) * color_blend
        self._ring_phase += dt * self._ring_speed

        # Appear light burst & collapse scale
        burst = 0.0
        if self._target_state == OverlayState.HIDDEN:
            envelope_scale = 0.08 + 0.92 * opacity
        elif self._appearing:
            eased = ease_out_cubic(self._fade_progress)
            envelope_scale = 0.04 + 0.96 * eased
            burst = math.sin(self._fade_progress * math.pi) ** 1.3
        else:
            envelope_scale = 1.0

        if state == OverlayState.LISTENING:
            return self._listening_frame(
                opacity, visible, envelope_scale, burst, energy_level, secondary_rgb
            )
        if state == OverlayState.THINKING:
            return self._thinking_frame(
                opacity, visible, envelope_scale, burst, energy_level, secondary_rgb
            )
        return self._speaking_frame(
            opacity, visible, envelope_scale, burst, energy_level, secondary_rgb
        )

    def _listening_frame(
        self,
        opacity: float,
        visible: bool,
        envelope_scale: float,
        burst: float,
        energy_level: float,
        secondary_rgb: tuple[float, float, float],
    ) -> OrbFrame:
        breath = math.sin(self._elapsed_s * 3.0)
        orb_scale = envelope_scale * (1.0 + 0.04 * breath + 0.14 * energy_level)
        glow_strength = 0.78 + 0.14 * breath + 0.45 * energy_level + 0.8 * burst

        rings: list[tuple[float, float]] = []
        for offset in (0.0, 0.5):
            cycle = (self._elapsed_s * 0.65 + offset) % 1.0
            radius_factor = 1.05 + (1.05 + 0.25 * energy_level) * cycle
            ring_alpha = (1.0 - cycle) * (0.55 + 0.35 * energy_level)
            rings.append((radius_factor, ring_alpha))

        return OrbFrame(
            state=OverlayState.LISTENING,
            opacity=opacity,
            visible=visible,
            orb_scale=orb_scale,
            glow_strength=glow_strength,
            rotation_deg=(self._ring_phase * 55.0) % 360.0,
            pulse_rings=tuple(rings),
            wave_rings=(),
            elapsed_s=self._elapsed_s,
            ring_phase=self._ring_phase,
            burst=burst,
            energy_level=energy_level,
            primary_rgb=self._current_rgb,
            secondary_rgb=secondary_rgb,
            core_rgb=self._core_rgb,
            thinking_mix=self._thinking_mix,
            speaking_mix=self._speaking_mix,
        )

    def _thinking_frame(
        self,
        opacity: float,
        visible: bool,
        envelope_scale: float,
        burst: float,
        energy_level: float,
        secondary_rgb: tuple[float, float, float],
    ) -> OrbFrame:
        shimmer = math.sin(self._elapsed_s * 4.5)
        orb_scale = envelope_scale * (0.98 + 0.03 * shimmer)
        glow_strength = 0.88 + 0.15 * shimmer + 0.8 * burst
        rotation_deg = (self._ring_phase * 140.0) % 360.0

        return OrbFrame(
            state=OverlayState.THINKING,
            opacity=opacity,
            visible=visible,
            orb_scale=orb_scale,
            glow_strength=glow_strength,
            rotation_deg=rotation_deg,
            pulse_rings=(),
            wave_rings=(),
            elapsed_s=self._elapsed_s,
            ring_phase=self._ring_phase,
            burst=burst,
            energy_level=energy_level,
            primary_rgb=self._current_rgb,
            secondary_rgb=secondary_rgb,
            core_rgb=self._core_rgb,
            thinking_mix=self._thinking_mix,
            speaking_mix=self._speaking_mix,
        )

    def _speaking_frame(
        self,
        opacity: float,
        visible: bool,
        envelope_scale: float,
        burst: float,
        energy_level: float,
        secondary_rgb: tuple[float, float, float],
    ) -> OrbFrame:
        orb_scale = envelope_scale * (0.96 + 0.16 * energy_level)
        glow_strength = 0.78 + 0.42 * energy_level + 0.8 * burst

        waves: list[tuple[float, float, float]] = []
        for idx in range(3):
            phase = self._elapsed_s * (5.5 + idx * 1.8) + idx * 1.1
            modulation = 0.5 + 0.5 * math.sin(phase) * (0.5 + 0.5 * energy_level)
            radius_factor = 1.16 + idx * 0.24 + 0.16 * modulation
            alpha = max(0.15, (0.72 - idx * 0.18) * (0.55 + 0.45 * modulation))
            waves.append((radius_factor, alpha, modulation))

        return OrbFrame(
            state=OverlayState.SPEAKING,
            opacity=opacity,
            visible=visible,
            orb_scale=orb_scale,
            glow_strength=glow_strength,
            rotation_deg=(self._ring_phase * 70.0) % 360.0,
            pulse_rings=(),
            wave_rings=tuple(waves),
            elapsed_s=self._elapsed_s,
            ring_phase=self._ring_phase,
            burst=burst,
            energy_level=energy_level,
            primary_rgb=self._current_rgb,
            secondary_rgb=secondary_rgb,
            core_rgb=self._core_rgb,
            thinking_mix=self._thinking_mix,
            speaking_mix=self._speaking_mix,
        )
