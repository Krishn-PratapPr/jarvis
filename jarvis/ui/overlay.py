"""Frameless, transparent, always-on-top Jarvis orb overlay container."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

from PyQt6.QtCore import QElapsedTimer, Qt, QTimer, pyqtSlot
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from jarvis.ui.fallback_orb import FallbackOrbWidget
from jarvis.ui.gl_orb import GLOrbWidget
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


class OrbOverlay(QWidget):
    """Frameless, transparent, always-on-top holographic orb at bottom-center."""

    def __init__(
        self,
        config: Mapping[str, Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ui_config: UIConfig = ui_config_from_dict(config)
        self._animator = OverlayAnimator.from_ui_config(self._ui_config)
        self._frame: OrbFrame = self._animator.step(0.0)
        self._connected_screen = None
        self._using_fallback = False

        self._configure_window()
        self._renderer = self._create_renderer()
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

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

    def _create_renderer(self) -> GLOrbWidget | FallbackOrbWidget:
        if self._ui_config.use_opengl:
            try:
                gl_widget = GLOrbWidget(self._ui_config, self)
                gl_widget.opengl_failed.connect(self._switch_to_fallback)
                self._layout.addWidget(gl_widget)
                return gl_widget
            except Exception as exc:
                logger.exception("Could not create OpenGL orb widget; using fallback: %s", exc)

        self._using_fallback = True
        fallback = FallbackOrbWidget(self._ui_config, self)
        self._layout.addWidget(fallback)
        return fallback

    @pyqtSlot(str)
    def _switch_to_fallback(self, reason: str) -> None:
        if self._using_fallback:
            return
        self._using_fallback = True
        logger.error("Switching Jarvis overlay to QPainter fallback orb: %s", reason)

        old_renderer = self._renderer
        fallback = FallbackOrbWidget(self._ui_config, self)
        self._layout.removeWidget(old_renderer)
        old_renderer.deleteLater()
        self._layout.addWidget(fallback)
        self._renderer = fallback
        self._renderer.set_frame(self._frame)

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

    @property
    def using_fallback(self) -> bool:
        """Whether the 2D QPainter fallback renderer is active."""
        return self._using_fallback

    @pyqtSlot(float)
    def set_audio_level(self, level: float) -> None:
        """Update normalized live microphone level in ``[0.0, 1.0]``."""
        self._animator.set_audio_level(level)

    def set_state(self, state: OverlayState | str) -> None:
        """Transition smoothly to ``state`` (appear burst, state transition, or collapse)."""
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

        self._renderer.set_frame(self._frame)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if self._timer.isActive():
            self._timer.stop()
        self._disconnect_screen_signals()
        super().closeEvent(event)
