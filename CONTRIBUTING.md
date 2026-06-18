# Contributing

## Setup

```powershell
setup.bat
run.bat
```

## Before Committing

```powershell
.venv\Scripts\python.exe -m py_compile app.py ^
  maya\maya_alembic_exporter_gui.py ^
  maya\maya_alembic_exporter.py ^
  houdini\headless_runner.py

.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Rules

- Do not commit environments, bytecode, caches, logs, Alembics, or local
  settings.
- Keep production paths and shot mappings out of `config.example.py`.
- Preserve headless Maya and Houdini execution.
- Use the existing icon-font system instead of generated SVG icons.
- Keep logs and technical filenames monospace.
- Regression-test adding multiple characters to the same Maya queue row.
