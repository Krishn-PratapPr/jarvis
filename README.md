# Jarvis

Windows voice assistant built in Python.

## Current Status — Phase 2.5 (3D Holographic Orb Overlay)
- **Phase 0**: Project skeleton, virtual environment, `config.yaml` / `.env` loader, and rotating logging (`logs/jarvis.log`).
- **Phase 1**: Frameless, transparent, always-on-top PyQt6 overlay (`jarvis/ui`) at 60 FPS with `hidden`, `listening`, `thinking`, and `speaking` states.
- **Phase 2**: Background wake-word detection (`jarvis/wake`) using `openWakeWord` (`onnx` framework, pretrained `hey_jarvis` downloaded on first run, plus optional `models/hello_jarvis.onnx`) reading from one shared 16 kHz mono 1280-sample microphone stream (`jarvis/core/audio.py`).
- **Phase 2.5**: Upgraded orb visuals to a 480 px `QOpenGLWidget` + GLSL 3D holographic energy sphere (flowing noise plasma core, glass outer shell with Fresnel rim lighting & soft bloom, 3 tilted 3D rings, orbiting 3D particles, 400 ms appear burst, live mic reactivity, violet thinking shift, simulated speaking waves, and collapse/fade on hide), with automatic fallback to the 2D `QPainter` orb if OpenGL fails.

## Module Layout
- `jarvis/core/` — Config/env loading, logging, shared microphone stream (`SharedAudioStream`, `compute_rms_level`), and confirmation beep
- `jarvis/ui/` — GLSL 3D orb (`gl_orb.py`), `QPainter` fallback (`fallback_orb.py`), overlay wrapper (`overlay.py`), animation state machine (`state.py`), and demo (`demo.py`)
- `jarvis/wake/` — `openWakeWord` ONNX worker thread, cooldown logic, and Qt signals
- `jarvis/stt/` — Speech-to-text (upcoming phase)
- `jarvis/tts/` — Text-to-speech (upcoming phase)
- `jarvis/commands/` — Command execution (upcoming phase)
- `jarvis/brain/` — Assistant reasoning and intent routing (upcoming phase)

## Setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configuration & Secrets
- Settings live in `config.yaml`:
  - `ui`: `window_size` (`480`), `bottom_margin` (`12`), `fps` (`60`), `appear_duration_ms` (`400`), `hide_duration_ms` (`300`), `use_opengl` (`true`), and `colors`
  - `audio`: `sample_rate` (`16000`), `channels` (`1`), `frame_samples` (`1280`), `device` (`null` for default, or device index/name)
  - `wake`: `model` (`hey_jarvis`), `custom_model_path` (`models/hello_jarvis.onnx`), `inference_framework` (`onnx`), `threshold` (`0.5`), `cooldown_seconds` (`2.0`), `beep_frequency`, `beep_duration_ms`, `listening_display_ms`
- Secrets live in `.env` (copy `.env.example` to `.env`; `.env` is ignored by Git).

## Usage
Run Jarvis in the background listening for `"hey jarvis"`:
```powershell
.\.venv\Scripts\python.exe -m jarvis
```

Validate configuration and logging without starting the audio/UI loop:
```powershell
.\.venv\Scripts\python.exe -m jarvis --check
```

Run the Phase 2.5 3D orb demo (cycles through `listening`, `thinking`, `speaking`, and `hidden`):
```powershell
.\.venv\Scripts\python.exe -m jarvis.ui.demo
```

Logs are written to `logs/jarvis.log` and stdout.

## Tests
Run the automated test suite:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
