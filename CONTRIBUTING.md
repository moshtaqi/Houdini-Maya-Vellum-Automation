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
maya\run_exporter.bat --check
```

## Rules

- Do not commit environments, bytecode, caches, logs, Alembics, or local
  settings.
- Keep production paths and shot mappings out of `config.example.py`.
- Preserve headless Maya and Houdini execution.
- Keep the Maya exporter, runtime smoke test, example config, and generated
  config syntax compatible with Maya 2020's Python 2.7. See
  `docs/MAYA_2020_COMPATIBILITY.md`.
- Never call `setStyleSheet` on a widget. Give it an `objectName` and, if it
  has states, a dynamic property, then add the rule to `ui/theme.py`. See
  `docs/DESIGN_SYSTEM.md`.
- Take colours, spacing, and fonts from `ui.theme`; do not write a hex value
  into a page.
- Build pages out of `ui.widgets` -- `PageHeader`, `StatBar`, `Card`, `Tag`,
  `PathField` -- rather than hand-rolling equivalents.
- Use QtAwesome through `theme.icon()` for action glyphs. The SVGs in
  `assets/icons/` exist only for style-sheet sub-controls that Qt will not
  draw natively once styled.
- Keep logs, paths, and technical filenames monospace.
- Any table column holding a cell widget needs `fixed_column`;
  `ResizeToContents` measures items only and clips the widget.
- Regression-test adding multiple characters to the same Maya queue row.
