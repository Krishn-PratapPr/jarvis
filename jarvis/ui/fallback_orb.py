"""QPainter fallback orb renderer when OpenGL is unavailable or disabled."""

from __future__ import annotations

import logging
import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QConicalGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QWidget

from jarvis.ui.state import OrbFrame, OverlayState, UIConfig

logger = logging.getLogger(__name__)


def _color_from_rgb(rgb: tuple[float, float, float], alpha_01: float) -> QColor:
    color = QColor()
    color.setRgbF(
        max(0.0, min(1.0, rgb[0])),
        max(0.0, min(1.0, rgb[1])),
        max(0.0, min(1.0, rgb[2])),
        max(0.0, min(1.0, alpha_01)),
    )
    return color


class FallbackOrbWidget(QWidget):
    """2D QPainter glowing orb fallback used if OpenGL fails."""

    def __init__(self, ui_config: UIConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ui_config = ui_config
        self._frame: OrbFrame | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_frame(self, frame: OrbFrame) -> None:
        """Store latest animation frame and schedule repaint."""
        self._frame = frame
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt override)
        _ = event
        frame = self._frame
        if frame is None or not frame.visible or frame.opacity <= 0.0:
            return

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setOpacity(frame.opacity)

            center = QPointF(self.width() / 2.0, self.height() / 2.0)
            base_radius = float(self._ui_config.orb_radius)
            orb_radius = base_radius * frame.orb_scale
            accent_rgb = frame.primary_rgb
            core_rgb = frame.core_rgb

            halo_radius = orb_radius * (2.25 + 0.5 * frame.burst)
            halo = QRadialGradient(center, halo_radius)
            halo.setColorAt(0.0, _color_from_rgb(accent_rgb, min(1.0, 0.45 * frame.glow_strength)))
            halo.setColorAt(0.45, _color_from_rgb(accent_rgb, min(1.0, 0.18 * frame.glow_strength)))
            halo.setColorAt(1.0, _color_from_rgb(accent_rgb, 0.0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(center, halo_radius, halo_radius)

            if frame.state == OverlayState.LISTENING:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                for radius_factor, alpha in frame.pulse_rings:
                    radius = base_radius * radius_factor
                    pen = QPen(_color_from_rgb(accent_rgb, alpha), 2.4)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    painter.setPen(pen)
                    painter.drawEllipse(center, radius, radius)
            elif frame.state == OverlayState.THINKING:
                orbit_radius = orb_radius * 1.42
                rect = QRectF(
                    center.x() - orbit_radius,
                    center.y() - orbit_radius,
                    orbit_radius * 2.0,
                    orbit_radius * 2.0,
                )
                conical = QConicalGradient(center, -frame.rotation_deg)
                conical.setColorAt(0.0, _color_from_rgb(core_rgb, 0.95))
                conical.setColorAt(0.25, _color_from_rgb(accent_rgb, 0.85))
                conical.setColorAt(0.65, _color_from_rgb(accent_rgb, 0.1))
                conical.setColorAt(1.0, _color_from_rgb(core_rgb, 0.95))
                pen = QPen(conical, 3.4)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                start_16 = round(-frame.rotation_deg * 16)
                painter.drawArc(rect, start_16, 125 * 16)
                painter.drawArc(rect, start_16 + 180 * 16, 125 * 16)
            elif frame.state == OverlayState.SPEAKING:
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
                    pen = QPen(_color_from_rgb(accent_rgb, alpha), 2.2)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    painter.setPen(pen)
                    painter.drawPath(path)

            focal = QPointF(center.x() - orb_radius * 0.28, center.y() - orb_radius * 0.28)
            core = QRadialGradient(center, orb_radius, focal)
            core.setColorAt(0.0, _color_from_rgb(core_rgb, 0.98))
            core.setColorAt(0.45, _color_from_rgb(accent_rgb, 0.92))
            core.setColorAt(0.88, _color_from_rgb(accent_rgb, 0.72))
            core.setColorAt(1.0, _color_from_rgb(accent_rgb, 0.0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(core)
            painter.drawEllipse(center, orb_radius, orb_radius)
        except Exception:
            logger.exception("Error while painting fallback Jarvis orb.")
        finally:
            if painter.isActive():
                painter.end()
