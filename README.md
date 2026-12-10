# Cinematic Vellum Automation

A unified PyQt6 command deck for a headless Maya-to-Houdini cloth pipeline,
including a Python 2.7-compatible worker for Maya 2020.

The application extracts character Alembics from Maya scenes through
`mayapy`, then matches those Alembics to character-specific Houdini templates
and runs Vellum caching/export through `hython`.

## Highlights

- Four stages in one window -- Overview, Extract, Simulate, Review -- with a
  sidebar that reports each stage's live status and both DCC runtimes.
- Guided Maya workflow: configure, build the shot queue, export, and review.
- Per-shot multi-character assignments with import/export support.
- Timeline detection, manual frame overrides, object matching, and parallel
  Maya workers.
- Houdini template matching, dry runs, Vellum caching, final Alembic output,
  progress monitoring, and process cancellation.
- Maya and Houdini execute out-of-process, so the interface stays responsive.
- One shared design system in `ui/`, so the shell and both DCC workspaces are
  the same product rather than three that happen to ship together.

## Requirements

- Windows 10 or 11.
- Python 3.11+ for the desktop interface (not Maya's embedded Python).
- Autodesk Maya 2020 or newer with `mayapy.exe` and the Alembic plugins.
  Maya 2020's Python 2.7 and newer Maya Python 3 runtimes are both supported.
- SideFX Houdini with `hython.exe`.

Maya defaults to 2020; Houdini is detected from the newest install
found. Paths can be adjusted; see [docs/SETUP.md](docs/SETUP.md).

## Quick Start

```powershell
setup.bat
maya\run_exporter.bat --check
run.bat
```

`setup.bat` creates a local `.venv` and installs the desktop dependencies.
`run.bat` launches the application.

## Repository Layout

```text
.
├── app.py                     shell: navigation, pages, DCC processes
├── ui/
│   ├── theme.py               design tokens and the one style sheet
│   └── widgets.py             shared components
├── assets/
│   ├── fonts/                 bundled brand face
│   └── icons/                 SVGs for style-sheet sub-controls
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
- [Design system and UI conventions](docs/DESIGN_SYSTEM.md)
- [Maya 2020 compatibility and maintenance](docs/MAYA_2020_COMPATIBILITY.md)
- [Architecture and data flow](docs/ARCHITECTURE.md)
- [Houdini template contract](docs/TEMPLATES.md)
- [Character definitions and the selection shelf](docs/CHARACTER_DEFINITIONS.md)
- [Camera flipbooks](docs/FLIPBOOKS.md)
- [Template state guard](docs/TEMPLATE_STATE_GUARD.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Change history](CHANGELOG.md)

## Third-Party Assets

- Comfortaa is bundled under the SIL Open Font License and is used for the
  wordmark only. See `assets/fonts/OFL.txt`. The interface itself uses the
  system UI face (Segoe UI Variable on Windows 11) and Cascadia Mono for
  paths, node names, and logs.
- QtAwesome supplies action icons at runtime, with Qt's standard icon set as
  the fallback if it is not installed.

## Before Publishing Publicly

HIP templates are no longer kept here. They are binary production assets and
this repository is public, so `houdini/Templates/` is gitignored; keep the
templates on the share and point `--templates` at them.

Note that templates committed before this policy remain reachable in earlier
history. Removing them from the published history needs a rewrite and a force
push, which has not been done.
