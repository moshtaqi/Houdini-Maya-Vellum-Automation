# Architecture

## Process Model

```text
PyQt6 Command Deck
├── Maya stage
│   └── run_exporter.bat -> mayapy.exe -> maya_alembic_exporter.py
└── Houdini stage
    └── hython.exe -> headless_runner.py
```

DCC work runs outside the desktop process so the interface remains responsive.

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
