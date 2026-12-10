# Cinematic Vellum Automation

**A batch cloth pipeline for animated film: Maya scenes in, simulated Vellum
caches and review flipbooks out, with no one opening either application.**

![The Simulate stage: every Alembic in a sequence matched to its character's Houdini template and shot camera](docs/images/simulate.png)

On a feature, cloth is simulated per character per shot. A sequence can hold a
hundred character-shots, and each one means opening the Maya scene, selecting
the right meshes, exporting an Alembic, loading the character's Houdini
template, simulating, and rendering a preview. This tool does all of that
headlessly, in parallel, and checks its own output.

## In production

Built for and used on a feature-length animated production:

| | |
| --- | --- |
| Sequences processed | 12 |
| Character Alembics exported from Maya | ~880 |
| Vellum simulations cached | 370+ |
| Camera review flipbooks rendered | 330+ |

## How it works

```text
 Maya scenes (.ma/.mb)
      │  mayapy, parallel workers, Python 2.7 or 3
      ▼
 Alembic per character per shot      SQ01_Shot02_Hero_114F.abc
      │  the filename is the handoff: sequence, shot, character, end frame
      ▼
 Houdini template per character      Templates/Hero.hip
      │  hython: Vellum from pre-roll, final cache, OpenGL flipbook
      ▼
 Sims/*.abc  +  Flipbooks/*.mp4  →  optional post-sim polish  →  review
```

Maya and Houdini always run out of process, so the interface stays responsive
and a crashed DCC fails one shot, not the batch.

## Highlights

- **Four stages in one window** -- Overview, Extract, Simulate, Review -- with
  a sidebar that reports each stage's live status and both DCC runtimes.
- **Extraction:** per-shot, multi-character assignments; timeline detection
  and frame overrides; object matching from an artist's selection shelf;
  parallel Maya workers.
- **Simulation:** template matching by filename, dry runs, Vellum caching from
  pre-roll, final Alembic output, progress and cancellation.
- **Review flipbooks** through each shot's own camera, per character or with
  the whole cast in one shot, under a review look built relative to the camera
  so it needs no per-shot setup.
- **Guards that fail loudly instead of shipping a plausible wrong cache:**
  - a character exports only if every mesh in its definition resolves;
  - props such as medals are assigned to the nearest wearer one-to-one;
  - short shot names like `sq25_sh01` are read correctly;
  - a template must be checked back in with every node's bypass state as it
    was checked out.
- **Post-sim polish HDAs**, built from Python so they can be diffed and
  rebuilt: cloth-out-of-body penetration fix, layered-garment ordering, and a
  collider fix that separates self-intersecting body parts before the solve.
- **One design system** in `ui/`, so the shell and both DCC workspaces read
  as one product.

| Overview | Extract |
| --- | --- |
| ![Pipeline overview with runtime and folder health](docs/images/overview.png) | ![Maya extraction settings and character library](docs/images/extract.png) |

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
│   ├── headless_runner.py     template match + Vellum cache
│   ├── flipbook_runner.py     sim + camera flipbook per shot
│   ├── batch_flipbook.py      parallel driver for the above
│   ├── combined_flipbook.py   whole cast of a shot in one flipbook
│   ├── review_look.py         camera-relative lights, backdrop, ground
│   ├── template_state.py      bypass-state guard
│   ├── polish_penetration.py  batch post-sim polish
│   ├── build_*_hda.py         polish / collider-fix / folds HDAs
│   └── Templates/             local only (gitignored)
├── maya/
│   ├── config.example.py
│   ├── maya_alembic_exporter.py
│   ├── maya_alembic_exporter_gui.py
│   └── run_exporter.bat
├── tools/
│   └── frame_player.html      frame-accurate flipbook player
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
- `houdini/review_colours.json` optionally gives characters flat review
  colours; see `houdini/review_colours.example.json`.

The application creates `maya/config.py` from `maya/config.example.py` on
first launch. Production data -- character names, rig namespaces, paths --
belongs in these local files, never in code; the examples use placeholder
characters.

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

## Production assets

HIP templates are binary production assets, so `houdini/Templates/` is
gitignored; keep the templates on the share and point `--templates` at them.
