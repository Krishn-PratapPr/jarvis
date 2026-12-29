"""User interface and holographic 3D orb overlay module for Jarvis."""

from jarvis.ui.fallback_orb import FallbackOrbWidget
from jarvis.ui.gl_orb import GLOrbWidget, configure_opengl_surface_format
from jarvis.ui.overlay import OrbOverlay
from jarvis.ui.state import (
    OrbFrame,
    OverlayAnimator,
    OverlayState,
    ScreenRect,
    UIColors,
    UIConfig,
    compute_bottom_center_position,
    hex_to_rgb_float,
    lerp_rgb,
    ui_config_from_dict,
)

__all__ = [
    "FallbackOrbWidget",
    "GLOrbWidget",
    "OrbFrame",
    "OrbOverlay",
    "OverlayAnimator",
    "OverlayState",
    "ScreenRect",
    "UIColors",
    "UIConfig",
    "compute_bottom_center_position",
    "configure_opengl_surface_format",
    "hex_to_rgb_float",
    "lerp_rgb",
    "ui_config_from_dict",
]
