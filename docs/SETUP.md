# Setup and Runtime Paths

## Desktop Python

Run `setup.bat` from the repository root. It creates `.venv` and installs
PyQt6 and QtAwesome. The environment is ignored by Git.

## Maya

The default runner expects:

```text
C:\Program Files\Autodesk\Maya2020\bin\mayapy.exe
```

Validate the embedded Python syntax, Maya startup, and both Alembic plugins
without opening a production scene:

```powershell
maya\run_exporter.bat --check
```

Override it for a shell session:

```powershell
$env:MAYA_PATH = "C:\Program Files\Autodesk\Maya2025\bin"
run.bat
```

The Maya Installation field on the Extract screen is passed to every export
worker as `MAYA_PATH`; changing the field therefore changes the `mayapy.exe`
that actually runs. Maya must provide the `AbcExport` and `AbcImport` plugins.

Maya 2020 embeds Python 2.7. The desktop Command Deck still runs under Python
3.11+ and PyQt6; only `maya/maya_alembic_exporter.py` and its generated config
are loaded by Maya's Python. The exporter uses `maya.cmds`, not PyMEL.

## Houdini

The Simulate screen defaults to the highest-numbered Houdini installed
under the SideFX program folder, so an upgrade is picked up without
editing anything:

```text
C:\Program Files\Side Effects Software\Houdini <version>\bin\hython.exe
```

Change the path from the Simulate screen. It is saved in `settings.json`.

## Local Configuration

On first launch:

```text
maya/config.example.py -> maya/config.py
```

`maya/config.py` is ignored because it may contain workstation paths and shot
mappings. Delete it while the app is closed to reset the Maya configuration.

## Troubleshooting

If the UI does not start:

```powershell
setup.bat
.venv\Scripts\python.exe app.py
```

If Maya cannot find `mayapy`, set `MAYA_PATH`.

If Houdini reports that `hou` is missing, select a valid `hython.exe`.
