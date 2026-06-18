# Cinematic Vellum Automation

A unified PyQt6 command deck for a headless Maya-to-Houdini cloth pipeline.

The application extracts character Alembics from Maya scenes through
`mayapy`, then matches those Alembics to character-specific Houdini templates
and runs Vellum caching/export through `hython`.

## Highlights

- Guided Maya workflow: configure, build the shot queue, export, and review.
- Per-shot multi-character assignments with import/export support.
- Timeline detection, manual frame overrides, object matching, and parallel
  Maya workers.
- Houdini template matching, dry runs, Vellum caching, final Alembic output,
  progress monitoring, and process cancellation.
- A single responsive PyQt6 interface; Maya and Houdini execute out-of-process.
- Bundled Comfortaa UI font and font-based minimal icons.

## Requirements

- Windows 10 or 11.
- Python 3.11+ for the desktop interface.
- Autodesk Maya with `mayapy.exe` and the Alembic plugins.
- SideFX Houdini with `hython.exe`.

The defaults target Maya 2025 and Houdini 21.0.440. Paths can be adjusted; see
[docs/SETUP.md](docs/SETUP.md).

## Quick Start

```powershell
setup.bat
run.bat
```

`setup.bat` creates a local `.venv` and installs the desktop dependencies.
`run.bat` launches the application.

## Repository Layout

```text
.
├── app.py
├── assets/fonts/
├── houdini/
│   ├── headless_runner.py
│   └── Templates/
├── maya/
│   ├── config.example.py
│   ├── maya_alembic_exporter.py
│   ├── maya_alembic_exporter_gui.py
│   └── run_exporter.bat
├── tests/
├── docs/
├── requirements.txt
├── setup.bat
└── run.bat
```

## Configuration

Local settings are intentionally not committed:

- `settings.json` stores desktop and Houdini path preferences.
- `maya/config.py` stores Maya settings, character definitions, and shot
  mappings.

The application creates `maya/config.py` from `maya/config.example.py` on
first launch.

## Tests

```powershell
python -m unittest discover -s tests -v
python -m py_compile app.py maya\maya_alembic_exporter_gui.py ^
  maya\maya_alembic_exporter.py houdini\headless_runner.py
```

The Houdini runner tests mock `hou`, so they do not require Houdini.

## Documentation

- [Setup and runtime paths](docs/SETUP.md)
- [Architecture and data flow](docs/ARCHITECTURE.md)
- [Houdini template contract](docs/TEMPLATES.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Change history](CHANGELOG.md)

## Third-Party Assets

- Comfortaa is bundled under the SIL Open Font License. See
  `assets/fonts/OFL.txt`.
- QtAwesome supplies font-based icons at runtime.

## Before Publishing Publicly

The HIP templates are binary production assets. Confirm that you have the
right to publish their embedded geometry, networks, textures, and references.
