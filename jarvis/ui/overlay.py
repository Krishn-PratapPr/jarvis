"""PyQt6 frameless transparent glowing orb overlay for Jarvis."""

from __future__ import annotations

from collections.abc import Mapping
import logging
import math
from typing import Any

from PyQt6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QConicalGradient,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QWidget

from jarvis.ui.state import (
    OrbFrame,
    OverlayAnimator,
    OverlayState,
    ScreenRect,
    UIConfig,
    compute_bottom_center_position,
    ui_config_from_dict,
)

logger = logging.getLogger(__name__)


def _color_with_alpha(hex_color: str, alpha_01: float) -> QColor:
    """Return a ``QColor`` with normalized alpha in ``[0.0, 1.0]``."""
    color = QColor(hex_color)
    color.setAlphaF(max(0.0, min(1.0, alpha_01)))
    return color


class OrbOverlay(QWidget):
    """Frameless, transparent, always-on-top orb indicator at bottom-center."""

    def __init__(
        self,
        config: Mapping[str, Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ui_config: UIConfig = ui_config_from_dict(config)
        self._animator = OverlayAnimator(fade_duration_ms=self._ui_config.fade_duration_ms)
        self._frame: OrbFrame = self._animator.step(0.0)
        self._connected_screen = None

        self._configure_window()
        self._setup_timers()
        self.reposition()

    def _configure_window(self) -> None:
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(self._ui_config.window_size, self._ui_config.window_size)

    def _setup_timers(self) -> None:
        self._elapsed = QElapsedTimer()
        self._elapsed.start()
        self._last_ns = self._elapsed.nsecsElapsed()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(self._ui_config.frame_interval_ms)
        self._timer.timeout.connect(self._on_tick)

    @property
    def state(self) -> OverlayState:
        """Current target state of the overlay."""
        return self._animator.target_state

    def set_state(self, state: OverlayState | str) -> None:
        """Transition smoothly to ``state`` (fading in/out as needed)."""
        try:
            parsed = OverlayState.parse(state)
        except ValueError as exc:
            logger.error("Ignoring invalid overlay state: %s", exc)
            return

        self._animator.set_state(parsed)
        if parsed != OverlayState.HIDDEN:
            self.reposition()
            if not self.isVisible():
                self.show()

        if not self._timer.isActive():
            self._last_ns = self._elapsed.nsecsElapsed()
            self._timer.start()

        self._on_tick()

    def reposition(self) -> None:
        """Place the overlay at the bottom-center of the primary screen."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return

        if self._connected_screen is not screen:
            self._disconnect_screen_signals()
            self._connected_screen = screen
            screen.geometryChanged.connect(self._on_screen_changed)
            screen.availableGeometryChanged.connect(self._on_screen_changed)
            screen.logicalDotsPerInchChanged.connect(self._on_screen_changed)

        avail = screen.availableGeometry()
        rect = ScreenRect(
            x=avail.x(),
            y=avail.y(),
            width=avail.width(),
            height=avail.height(),
        )
        x, y = compute_bottom_center_position(
            rect,
            window_size=self._ui_config.window_size,
            bottom_margin=self._ui_config.bottom_margin,
        )
        self.move(x, y)

    def _disconnect_screen_signals(self) -> None:
        if self._connected_screen is None:
            return
        for signal in (
            self._connected_screen.geometryChanged,
            self._connected_screen.availableGeometryChanged,
            self._connected_screen.logicalDotsPerInchChanged,
        ):
            try:
                signal.disconnect(self._on_screen_changed)
            except (TypeError, RuntimeError):
                pass
        self._connected_screen = None

    def _on_screen_changed(self, *_args: Any) -> None:
        self.reposition()

    def _on_tick(self) -> None:
        now_ns = self._elapsed.nsecsElapsed()
        dt_seconds = max(0.0, (now_ns - self._last_ns) / 1_000_000_000.0)
        self._last_ns = now_ns

        self._frame = self._animator.step(dt_seconds)
        if not self._frame.visible:
            if self._timer.isActive():
                self._timer.stop()
            if self.isVisible():
                self.hide()
            return

        self.update()

    def _accent_hex(self, state: OverlayState) -> str:
        colors = self._ui_config.colors
        if state == OverlayState.THINKING:
            return colors.thinking
        if state == OverlayState.SPEAKING:
            return colors.speaking
        return colors.listening

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt override)
        _ = event
        frame = self._frame
        if not frame.visible or frame.opacity <= 0.0:
            return

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setOpacity(frame.opacity)

            center = QPointF(self.width() / 2.0, self.height() / 2.0)
            base_radius = float(self._ui_config.orb_radius)
            orb_radius = base_radius * frame.orb_scale
            accent_hex = self._accent_hex(frame.state)

            self._draw_ambient_glow(painter, center, orb_radius, accent_hex, frame.glow_strength)

            if frame.state == OverlayState.LISTENING:
                self._draw_listening_pulses(painter, center, base_radius, accent_hex, frame)
            elif frame.state == OverlayState.THINKING:
                self._draw_thinking_orbit(painter, center, orb_radius, accent_hex, frame)
            elif frame.state == OverlayState.SPEAKING:
                self._draw_speaking_waves(painter, center, base_radius, accent_hex, frame)

            self._draw_orb_core(painter, center, orb_radius, accent_hex)
        except Exception:
            logger.exception("Error while painting Jarvis overlay.")
        finally:
            if painter.isActive():
                painter.end()

    def _draw_ambient_glow(
        self,
        painter: QPainter,
        center: QPointF,
        orb_radius: float,
        accent_hex: str,
        glow_strength: float,
    ) -> None:
        halo_radius = orb_radius * 2.35
        gradient = QRadialGradient(center, halo_radius)
        gradient.setColorAt(0.0, _color_with_alpha(accent_hex, 0.45 * glow_strength))
        gradient.setColorAt(0.45, _color_with_alpha(accent_hex, 0.18 * glow_strength))
        gradient.setColorAt(1.0, _color_with_alpha(accent_hex, 0.0))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(center, halo_radius, halo_radius)

    def _draw_listening_pulses(
        self,
        painter: QPainter,
        center: QPointF,
        base_radius: float,
        accent_hex: str,
        frame: OrbFrame,
    ) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for radius_factor, alpha in frame.pulse_rings:
            radius = base_radius * radius_factor
            pen = QPen(_color_with_alpha(accent_hex, alpha), 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawEllipse(center, radius, radius)

    def _draw_thinking_orbit(
        self,
        painter: QPainter,
        center: QPointF,
        orb_radius: float,
        accent_hex: str,
        frame: OrbFrame,
    ) -> None:
        orbit_radius = orb_radius * 1.48
        rect = QRectF(
            center.x() - orbit_radius,
            center.y() - orbit_radius,
            orbit_radius * 2.0,
            orbit_radius * 2.0,
        )

        conical = QConicalGradient(center, -frame.rotation_deg)
        conical.setColorAt(0.0, _color_with_alpha(self._ui_config.colors.core, 0.95))
        conical.setColorAt(0.25, _color_with_alpha(accent_hex, 0.85))
        conical.setColorAt(0.65, _color_with_alpha(accent_hex, 0.08))
        conical.setColorAt(1.0, _color_with_alpha(self._ui_config.colors.core, 0.95))

        pen = QPen(conical, 3.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        start_16 = round(-frame.rotation_deg * 16)
        painter.drawArc(rect, start_16, 125 * 16)
        painter.drawArc(rect, start_16 + 180 * 16, 125 * 16)

        inner_radius = orb_radius * 1.24
        inner_rect = QRectF(
            center.x() - inner_radius,
            center.y() - inner_radius,
            inner_radius * 2.0,
            inner_radius * 2.0,
        )
        inner_pen = QPen(_color_with_alpha(accent_hex, 0.55), 1.8)
        inner_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(inner_pen)
        reverse_16 = round((frame.rotation_deg * 1.4) * 16)
        painter.drawArc(inner_rect, reverse_16, 85 * 16)

    def _draw_speaking_waves(
        self,
        painter: QPainter,
        center: QPointF,
        base_radius: float,
        accent_hex: str,
        frame: OrbFrame,
    ) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        points_count = 72
        phase_rad = math.radians(frame.rotation_deg * 2.0)

        for idx, (radius_factor, alpha, modulation) in enumerate(frame.wave_rings):
            ring_radius = base_radius * radius_factor
            amplitude = base_radius * (0.055 + 0.045 * modulation)
            freq = 4 + idx * 2

            path = QPainterPath()
            for step in range(points_count + 1):
                theta = (2.0 * math.pi * step) / points_count
                ripple = amplitude * math.sin(freq * theta + phase_rad * (1.0 + 0.3 * idx))
                r = ring_radius + ripple
                px = center.x() + r * math.cos(theta)
                py = center.y() + r * math.sin(theta)
                if step == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            path.closeSubpath()

            pen = QPen(_color_with_alpha(accent_hex, alpha), 2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPath(path)

    def _draw_orb_core(
        self,
        painter: QPainter,
        center: QPointF,
        orb_radius: float,
        accent_hex: str,
    ) -> None:
        focal = QPointF(center.x() - orb_radius * 0.28, center.y() - orb_radius * 0.28)
        gradient = QRadialGradient(center, orb_radius, focal)
        gradient.setColorAt(0.0, _color_with_alpha(self._ui_config.colors.core, 0.98))
        gradient.setColorAt(0.45, _color_with_alpha(accent_hex, 0.92))
        gradient.setColorAt(0.88, _color_with_alpha(accent_hex, 0.72))
        gradient.setColorAt(1.0, _color_with_alpha(accent_hex, 0.0))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(center, orb_radius, orb_radius)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if self._timer.isActive():
            self._timer.stop()
        self._disconnect_screen_signals()
        super().closeEvent(event)
