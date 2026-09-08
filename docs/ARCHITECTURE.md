# Architecture

## Process Model

```text
Python 3.11+ / PyQt6 Command Deck
├── Maya stage
│   └── run_exporter.bat -> mayapy.exe (Python 2.7 or 3) -> maya_alembic_exporter.py
└── Houdini stage
    └── hython.exe -> headless_runner.py
```

## Interface Model

```text
app.py                      shell: sidebar, four pages, process lifecycle
├── ui/theme.py             tokens + the single application style sheet
├── ui/widgets.py           shared components every page is built from
└── maya/maya_alembic_exporter_gui.py
                            the Extract workspace, embedded by the shell
```

`app.py` takes the exporter's central widget and reparents its run controls
into the page header, so the exporter keeps every signal connection it had
while the shell owns page chrome and navigation. The exporter still runs
standalone -- it applies the same theme and shows its own tab bar and status
line.

Appearance lives in `ui/theme.py` and nowhere else. Widgets carry an
`objectName` and, where they have states, a dynamic property; no file calls
`setStyleSheet`. See [the design system](DESIGN_SYSTEM.md).

DCC work runs outside the desktop process so the interface remains responsive.
This process boundary is also the compatibility boundary: desktop files may use
modern Python, while the Maya exporter and generated `config.py` must remain
valid Python 2.7 until Maya 2020 support is retired.

## Maya Data Flow

1. Scan `.ma` and `.mb` files.
2. Assign one or more character definitions per shot.
3. Write settings and mappings to `maya/config.py`.
4. Launch one or more `mayapy` workers.
5. Parse structured progress, result, object, and output markers.

## Houdini Data Flow

1. Scan the Alembic input directory.
2. Parse sequence, shot, character, and end frame from filenames.
3. Match `CharacterName.hip` case-insensitively.
4. Load the template and update the required nodes.
5. Cache Vellum, then execute the final Alembic ROP.
6. Report progress to the desktop interface.

## Local State

- `settings.json`: desktop and Houdini preferences.
- `maya/config.py`: Maya settings, characters, and shot mappings.

Both are excluded from version control.
