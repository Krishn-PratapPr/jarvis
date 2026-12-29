# Jarvis

Windows voice assistant built in Python.

## Current Status — Phase 2 (Wake Word Detection)
- **Phase 0**: Project skeleton, virtual environment, `config.yaml` / `.env` loader, and rotating logging (`logs/jarvis.log`).
- **Phase 1**: Frameless, transparent, always-on-top PyQt6 glowing orb overlay (`jarvis/ui`) at 60 FPS with `hidden`, `listening`, `thinking`, and `speaking` animations.
- **Phase 2**: Background wake-word detection (`jarvis/wake`) using `openWakeWord` (`onnx` framework, pretrained `hey_jarvis` downloaded on first run, plus optional `models/hello_jarvis.onnx`) reading from one shared 16 kHz mono 1280-sample microphone stream (`jarvis/core/audio.py`). Emits Qt signals to show the `listening` orb and play a short confirmation beep, and recovers cleanly if a microphone is missing or unplugged.

## Module Layout
- `jarvis/core/` — Config/env loading, logging, shared microphone stream (`SharedAudioStream`), and confirmation beep
- `jarvis/ui/` — PyQt6 glowing orb overlay, animation state machine, and Phase 1 demo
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
  - `ui`: window size, bottom margin, FPS, fade duration, orb radius, colors
  - `audio`: `sample_rate` (`16000`), `channels` (`1`), `frame_samples` (`1280`), `device` (`null` for default, or device index/name)
  - `wake`: `model` (`hey_jarvis`), `custom_model_path` (`models/hello_jarvis.onnx`), `inference_framework` (`onnx`), `threshold` (`0.5`), `cooldown_seconds` (`2.0`), `beep_frequency`, `beep_duration_ms`, `listening_display_ms`
- Secrets live in `.env` (copy `.env.example` to `.env`; `.env` is ignored by Git).

## Usage
Run Jarvis in the background listening for `"hey jarvis"` (downloads openWakeWord models on first run):
```powershell
.\.venv\Scripts\python.exe -m jarvis
```

Validate configuration and logging without starting the audio/UI loop:
```powershell
.\.venv\Scripts\python.exe -m jarvis --check
```

Run the Phase 1 overlay state-cycling demo:
```powershell
.\.venv\Scripts\python.exe -m jarvis.ui.demo
```

Logs are written to `logs/jarvis.log` and stdout.

## Tests
Run the automated test suite:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
