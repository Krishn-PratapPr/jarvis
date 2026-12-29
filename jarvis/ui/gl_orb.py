"""PyQt6 OpenGL GLSL 3D holographic energy sphere widget."""

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QSurfaceFormat
from PyQt6.QtOpenGL import (
    QOpenGLFunctions_4_1_Core,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLVertexArrayObject,
)
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import QWidget

from jarvis.ui.state import OrbFrame, UIConfig

logger = logging.getLogger(__name__)

_GL_COLOR_BUFFER_BIT = 0x00004000
_GL_TRIANGLES = 0x0004

_VERTEX_SHADER = """#version 410 core
void main() {
    vec2 pos = vec2((gl_VertexID == 1) ? 3.0 : -1.0, (gl_VertexID == 2) ? 3.0 : -1.0);
    gl_Position = vec4(pos, 0.0, 1.0);
}
"""

_FRAGMENT_SHADER = """#version 410 core
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_ring_phase;
uniform float u_scale;
uniform float u_opacity;
uniform float u_burst;
uniform float u_energy;
uniform float u_thinking;
uniform float u_speaking;
uniform vec3 u_primary;
uniform vec3 u_secondary;
uniform vec3 u_core;

out vec4 fragColor;

float hash31(vec3 p) {
    p = fract(p * 0.1031);
    p += dot(p, p.yzx + 33.33);
    return fract((p.x + p.y) * p.z);
}

float valueNoise3D(vec3 p) {
    vec3 i = floor(p);
    vec3 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);

    float n000 = hash31(i + vec3(0.0, 0.0, 0.0));
    float n100 = hash31(i + vec3(1.0, 0.0, 0.0));
    float n010 = hash31(i + vec3(0.0, 1.0, 0.0));
    float n110 = hash31(i + vec3(1.0, 1.0, 0.0));
    float n001 = hash31(i + vec3(0.0, 0.0, 1.0));
    float n101 = hash31(i + vec3(1.0, 0.0, 1.0));
    float n011 = hash31(i + vec3(0.0, 1.0, 1.0));
    float n111 = hash31(i + vec3(1.0, 1.0, 1.0));

    float nx00 = mix(n000, n100, f.x);
    float nx10 = mix(n010, n110, f.x);
    float nx01 = mix(n001, n101, f.x);
    float nx11 = mix(n011, n111, f.x);
    float nxy0 = mix(nx00, nx10, f.y);
    float nxy1 = mix(nx01, nx11, f.y);
    return mix(nxy0, nxy1, f.z);
}

float fbm(vec3 p) {
    float v = 0.0;
    float a = 0.52;
    mat3 rot = mat3(
        0.80, -0.48,  0.36,
        0.48,  0.86,  0.14,
       -0.36,  0.14,  0.92
    );
    for (int i = 0; i < 4; ++i) {
        v += a * valueNoise3D(p);
        p = rot * p * 2.04 + vec3(1.7, 9.2, 4.3);
        a *= 0.5;
    }
    return v;
}

mat3 rotX(float a) {
    float c = cos(a), s = sin(a);
    return mat3(1.0, 0.0, 0.0, 0.0, c, -s, 0.0, s, c);
}

mat3 rotY(float a) {
    float c = cos(a), s = sin(a);
    return mat3(c, 0.0, s, 0.0, 1.0, 0.0, -s, 0.0, c);
}

mat3 rotZ(float a) {
    float c = cos(a), s = sin(a);
    return mat3(c, -s, 0.0, s, c, 0.0, 0.0, 0.0, 1.0);
}

vec2 intersectSphere(vec3 ro, vec3 rd, float r) {
    float b = dot(ro, rd);
    float c = dot(ro, ro) - r * r;
    float h = b * b - c;
    if (h < 0.0) {
        return vec2(-1.0);
    }
    h = sqrt(h);
    return vec2(-b - h, -b + h);
}

// Evaluates a tilted 3D glowing orbital ring: returns (intensity, hit_t)
vec2 evalRing(vec3 ro, vec3 rd, mat3 invRot, float radius, float thickness, float phaseOffset) {
    vec3 lro = invRot * ro;
    vec3 lrd = invRot * rd;
    if (abs(lrd.y) < 1e-4) {
        return vec2(0.0, 1e6);
    }
    float t = -lro.y / lrd.y;
    if (t <= 0.0) {
        return vec2(0.0, 1e6);
    }
    vec3 p = lro + lrd * t;
    float r = length(p.xz);
    float ang = atan(p.z, p.x);

    // Subtle harmonic wave ripple along the ring driven by voice/mic energy
    float wave = 0.018 * u_energy * sin(6.0 * ang + u_time * 8.0 + phaseOffset);
    float d = abs(r - (radius + wave));

    float line = exp(-pow(d / max(0.0025, thickness), 1.6) * 2.2);
    float halo = exp(-d / (thickness * 5.0)) * 0.35;

    // Traveling energy pulse along the ring arc
    float arc = 0.55 + 0.45 * sin(ang * 2.0 - u_ring_phase * 2.4 + phaseOffset);
    return vec2((line + halo) * arc, t);
}

void main() {
    if (u_opacity <= 0.001 || u_scale <= 0.005) {
        fragColor = vec4(0.0);
        return;
    }

    vec2 uv = (gl_FragCoord.xy / max(u_resolution, vec2(1.0))) * 2.0 - 1.0;
    float radialDist = length(uv);

    // Soft circular edge fade so bloom never clips against the 480px quad border
    float edgeMask = 1.0 - smoothstep(0.76, 0.99, radialDist);
    if (edgeMask <= 0.0) {
        fragColor = vec4(0.0);
        return;
    }

    vec3 ro = vec3(0.0, 0.0, 3.0);
    vec3 rd = normalize(vec3(uv, -2.15));

    float sphereRadius = 0.52 * u_scale;
    vec2 hitOuter = intersectSphere(ro, rd, sphereRadius);
    bool hasOuter = hitOuter.x > 0.0;
    float tFront = hasOuter ? hitOuter.x : 1e6;

    // Closest ray distance to origin for soft ambient bloom
    float bDot = -dot(ro, rd);
    vec3 closestPt = ro + rd * bDot;
    float distToCenter = length(closestPt);
    float distOutside = max(0.0, distToCenter - sphereRadius);

    // Soft radial bloom & 400 ms appear light burst
    float bloom = exp(-distOutside * (5.2 - 1.4 * u_energy)) * (0.42 + 0.30 * u_energy);
    float burstGlow = u_burst * (
        exp(-distToCenter * 3.8) * 1.35 +
        exp(-abs(distToCenter - sphereRadius * 1.35) * 18.0) * 0.95
    );
    vec3 color = mix(u_secondary, u_primary, 0.6) * bloom + u_core * burstGlow;

    // 3 tilted 3D rings (separate front/back passes around the sphere)
    mat3 r1 = rotZ(0.42) * rotX(1.08 + 0.14 * sin(u_ring_phase * 0.45)) * rotY(u_ring_phase * 0.55);
    mat3 r2 = rotZ(-0.68) * rotX(1.22 + 0.12 * cos(u_ring_phase * 0.35)) * rotY(-u_ring_phase * 0.72 + 1.1);
    mat3 r3 = rotZ(0.15) * rotX(0.72) * rotY(u_ring_phase * 0.95 + 2.4);

    vec2 ring1 = evalRing(ro, rd, transpose(r1), sphereRadius * (1.26 + 0.08 * u_energy), 0.0085, 0.0);
    vec2 ring2 = evalRing(ro, rd, transpose(r2), sphereRadius * (1.42 + 0.10 * u_energy), 0.0070, 2.1);
    vec2 ring3 = evalRing(ro, rd, transpose(r3), sphereRadius * (1.58 + 0.06 * u_thinking), 0.0055, 4.2);

    vec3 ringColor1 = mix(u_primary, u_core, 0.35);
    vec3 ringColor2 = mix(u_secondary, u_primary, 0.55);
    vec3 ringColor3 = mix(u_secondary, u_core, 0.25 + 0.25 * u_thinking);

    // Back portions of rings (behind the glass sphere)
    if (ring1.y >= tFront) color += ringColor1 * ring1.x * 0.36;
    if (ring2.y >= tFront) color += ringColor2 * ring2.x * 0.34;
    if (ring3.y >= tFront) color += ringColor3 * ring3.x * 0.30;

    // 3D orbiting particles (back pass + front pass)
    vec3 particleBack = vec3(0.0);
    vec3 particleFront = vec3(0.0);
    for (int i = 0; i < 20; ++i) {
        float fi = float(i);
        float phi = acos(1.0 - 2.0 * ((fi + 0.5) / 20.0));
        float theta = fi * 2.3999632 + u_ring_phase * (0.45 + 0.04 * mod(fi, 5.0));
        float orbitR = sphereRadius * (1.20 + 0.55 * hash31(vec3(fi, 3.1, 7.7)));
        orbitR += 0.03 * u_energy * sin(u_time * 4.0 + fi);

        vec3 p = vec3(
            sin(phi) * cos(theta),
            cos(phi) + 0.12 * sin(u_time * 1.4 + fi),
            sin(phi) * sin(theta)
        ) * orbitR;

        float tP = dot(p - ro, rd);
        if (tP > 0.0) {
            float dRay = length((ro + rd * tP) - p);
            float pSize = 0.008 + 0.004 * hash31(vec3(fi, 1.3, 9.1));
            float pGlow = exp(-pow(dRay / pSize, 2.0) * 1.6);
            vec3 pCol = mix(u_primary, u_core, 0.55) * pGlow * (0.75 + 0.45 * u_energy);
            if (tP < tFront) {
                particleFront += pCol;
            } else {
                particleBack += pCol * 0.42;
            }
        }
    }
    color += particleBack;

    // Holographic sphere interior plasma + glass shell
    float shellAlpha = 0.0;
    if (hasOuter) {
        vec3 hitPos = ro + rd * hitOuter.x;
        vec3 normal = normalize(hitPos);

        // Surface displacement ripple for listening / speaking
        float ripple = fbm(normal * 3.4 + vec3(0.0, u_time * 1.6, u_time * 0.9));
        vec3 perturbedNormal = normalize(normal + (ripple - 0.5) * (0.08 + 0.24 * u_energy));

        // Volumetric raymarch through inner plasma core
        vec3 plasmaAccum = vec3(0.0);
        float tStart = hitOuter.x;
        float tEnd = hitOuter.y;
        float dtStep = (tEnd - tStart) / 8.0;
        vec3 flowShift = vec3(0.0, -u_time * 0.45, u_time * 0.28);

        for (int s = 0; s < 8; ++s) {
            float tSample = tStart + (float(s) + 0.5) * dtStep;
            vec3 pos = (ro + rd * tSample) / max(sphereRadius, 0.001);
            float rNorm = length(pos);
            float coreFalloff = exp(-rNorm * rNorm * (2.6 - 0.9 * u_energy));

            float n = fbm(pos * (2.5 + 0.7 * u_speaking) + flowShift);
            float filament = smoothstep(0.32, 0.84, n);
            vec3 plasmaCol = mix(u_secondary, u_primary, filament);
            plasmaCol = mix(plasmaCol, u_core, smoothstep(0.64, 0.94, n) * coreFalloff);

            float density = coreFalloff * (0.28 + 0.95 * filament) * (0.78 + 0.65 * u_energy);
            plasmaAccum += plasmaCol * density * 0.24;
        }

        // Bright inner energy nucleus
        float coreDist = length(closestPt) / max(sphereRadius, 0.001);
        float nucleus = exp(-coreDist * coreDist * 4.8) * (0.65 + 0.45 * u_energy);
        plasmaAccum += mix(u_primary, u_core, 0.72) * nucleus;

        // Glass outer shell Fresnel rim & specular highlights
        float ndotv = max(dot(-rd, perturbedNormal), 0.0);
        float fresnel = pow(1.0 - ndotv, 2.7);
        vec3 lightDir1 = normalize(vec3(-0.55, 0.78, 0.82));
        vec3 lightDir2 = normalize(vec3(0.65, -0.45, 0.55));
        vec3 halfVec1 = normalize(lightDir1 - rd);
        vec3 halfVec2 = normalize(lightDir2 - rd);
        float spec1 = pow(max(dot(perturbedNormal, halfVec1), 0.0), 42.0);
        float spec2 = pow(max(dot(perturbedNormal, halfVec2), 0.0), 18.0);

        vec3 glassRim = mix(u_primary, u_core, 0.45) * fresnel * (1.15 + 0.35 * u_energy);
        vec3 glassSpec = u_core * (spec1 * 0.95 + spec2 * 0.25);

        color = color * 0.45 + plasmaAccum + glassRim + glassSpec;
        shellAlpha = clamp(0.42 + fresnel * 0.55 + nucleus * 0.45, 0.0, 1.0);
    }

    // Foreground rings & particles in front of the sphere
    if (ring1.y < tFront) color += ringColor1 * ring1.x * 1.15;
    if (ring2.y < tFront) color += ringColor2 * ring2.x * 1.05;
    if (ring3.y < tFront) color += ringColor3 * ring3.x * 0.95;
    color += particleFront;

    // Soft tone mapping + clean premultiplied alpha for Windows DWM transparency
    color = color / (1.0 + color * 0.42);
    color *= edgeMask;

    float lumAlpha = max(max(color.r, color.g), color.b);
    float alpha = clamp(max(lumAlpha * 1.15, shellAlpha * edgeMask), 0.0, 1.0) * u_opacity;
    vec3 premul = min(color * u_opacity, vec3(alpha));
    fragColor = vec4(premul, alpha);
}
"""


def configure_opengl_surface_format() -> None:
    """Configure Qt's default OpenGL surface format for 8-bit transparent FBOs."""
    fmt = QSurfaceFormat()
    fmt.setVersion(4, 1)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setAlphaBufferSize(8)
    fmt.setSamples(4)
    QSurfaceFormat.setDefaultFormat(fmt)


class GLOrbWidget(QOpenGLWidget):
    """QOpenGLWidget rendering the 3D holographic orb via GLSL shaders."""

    opengl_failed = pyqtSignal(str)

    def __init__(self, ui_config: UIConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ui_config = ui_config
        self._frame: OrbFrame | None = None
        self._gl: QOpenGLFunctions_4_1_Core | None = None
        self._program: QOpenGLShaderProgram | None = None
        self._vao: QOpenGLVertexArrayObject | None = None
        self._failed = False

        fmt = QSurfaceFormat.defaultFormat()
        fmt.setVersion(4, 1)
        fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        fmt.setAlphaBufferSize(8)
        self.setFormat(fmt)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_frame(self, frame: OrbFrame) -> None:
        """Store latest animation frame and schedule repaint."""
        self._frame = frame
        self.update()

    def _fail(self, reason: str) -> None:
        if self._failed:
            return
        self._failed = True
        logger.error("OpenGL orb initialization/rendering failed: %s", reason)
        self.opengl_failed.emit(reason)

    def initializeGL(self) -> None:  # noqa: N802 (Qt override)
        try:
            ctx = self.context()
            if ctx is None or not ctx.isValid():
                self._fail("No valid OpenGL context.")
                return

            gl = QOpenGLFunctions_4_1_Core()
            if not gl.initializeOpenGLFunctions():
                self._fail("Failed to resolve OpenGL 4.1 Core functions.")
                return
            self._gl = gl

            vao = QOpenGLVertexArrayObject(self)
            if not vao.create():
                self._fail("Failed to create OpenGL Vertex Array Object.")
                return
            self._vao = vao

            program = QOpenGLShaderProgram(self)
            if not program.addShaderFromSourceCode(
                QOpenGLShader.ShaderTypeBit.Vertex, _VERTEX_SHADER
            ):
                self._fail(f"Vertex shader error: {program.log()}")
                return
            if not program.addShaderFromSourceCode(
                QOpenGLShader.ShaderTypeBit.Fragment, _FRAGMENT_SHADER
            ):
                self._fail(f"Fragment shader error: {program.log()}")
                return
            if not program.link():
                self._fail(f"Shader link error: {program.log()}")
                return
            self._program = program
        except Exception as exc:
            logger.exception("Unhandled OpenGL setup error.")
            self._fail(str(exc))

    def resizeGL(self, width: int, height: int) -> None:  # noqa: N802 (Qt override)
        if self._gl is None or self._failed:
            return
        dpr = self.devicePixelRatioF()
        self._gl.glViewport(0, 0, max(1, round(width * dpr)), max(1, round(height * dpr)))

    def paintGL(self) -> None:  # noqa: N802 (Qt override)
        if self._failed or self._gl is None or self._program is None or self._vao is None:
            return

        try:
            self._gl.glClearColor(0.0, 0.0, 0.0, 0.0)
            self._gl.glClear(_GL_COLOR_BUFFER_BIT)

            frame = self._frame
            if frame is None or not frame.visible or frame.opacity <= 0.0:
                return

            dpr = self.devicePixelRatioF()
            res_w = float(max(1, round(self.width() * dpr)))
            res_h = float(max(1, round(self.height() * dpr)))

            self._vao.bind()
            self._program.bind()
            self._program.setUniformValue("u_resolution", res_w, res_h)
            self._program.setUniformValue("u_time", float(frame.elapsed_s))
            self._program.setUniformValue("u_ring_phase", float(frame.ring_phase))
            self._program.setUniformValue("u_scale", float(frame.orb_scale))
            self._program.setUniformValue("u_opacity", float(frame.opacity))
            self._program.setUniformValue("u_burst", float(frame.burst))
            self._program.setUniformValue("u_energy", float(frame.energy_level))
            self._program.setUniformValue("u_thinking", float(frame.thinking_mix))
            self._program.setUniformValue("u_speaking", float(frame.speaking_mix))
            self._program.setUniformValue("u_primary", *frame.primary_rgb)
            self._program.setUniformValue("u_secondary", *frame.secondary_rgb)
            self._program.setUniformValue("u_core", *frame.core_rgb)

            self._gl.glDrawArrays(_GL_TRIANGLES, 0, 3)

            self._program.release()
            self._vao.release()
        except Exception as exc:
            logger.exception("Unhandled OpenGL paint error.")
            self._fail(str(exc))
