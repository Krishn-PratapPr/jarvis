# Jarvis

Windows voice assistant built in Python.

## Current Status — Phase 0 (Foundation)
Phase 0 establishes the project skeleton, virtual environment, configuration loader, rotating file logging, and a clean `python -m jarvis` entry point.

## Module Layout
- `jarvis/core/` — Configuration loading (`config.yaml`, `.env`) and logging (`logs/jarvis.log`)
- `jarvis/ui/` — UI and status animation (upcoming phase)
- `jarvis/wake/` — Wake-word detection (upcoming phase)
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
- Settings live in `config.yaml`.
- Secrets live in `.env` (copy `.env.example` to `.env`; `.env` is ignored by Git).

## Usage
Run Jarvis:
```powershell
.\.venv\Scripts\python.exe -m jarvis
```
Logs are written to `logs/jarvis.log` and stdout.

## Tests
Run the automated test suite:
```powershell
.\.venv\Scripts\python.exe -m pytest
```
