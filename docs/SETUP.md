# Setup and Runtime Paths

## Desktop Python

Run `setup.bat` from the repository root. It creates `.venv` and installs
PyQt6 and QtAwesome. The environment is ignored by Git.

## Maya

The default runner expects:

```text
C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe
```

Override it for a shell session:

```powershell
$env:MAYA_PATH = "C:\Program Files\Autodesk\Maya2026\bin"
run.bat
```

Maya must provide the `AbcExport` and `AbcImport` plugins.

## Houdini

The default is:

```text
C:\Program Files\Side Effects Software\Houdini 21.0.440\bin\hython.exe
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
