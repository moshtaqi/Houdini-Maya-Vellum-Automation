# Camera Flipbooks

Simulating a shot and rendering a review MP4 through its shot camera, headless.

## From the Command Deck

Simulate screen, **Flipbook** tab: tick *Render a flipbook for every shot*, then
set the shot-camera folder, the MP4 output folder, and an ffmpeg. The Start
button becomes **Simulate + flipbook**, the queue gains a **Camera** column
showing which shots resolved a camera, and a **Cameras found** stat appears
beside the template counts. Everything is saved to `settings.json`.

ffmpeg is auto-detected from `PATH`, falling back to Houdini's bundled
`hffmpeg.exe`. Shots whose camera is missing are skipped and reported rather
than rendered from an arbitrary viewpoint.

## From the command line

```powershell
.venv\Scripts\python.exe houdini\batch_flipbook.py `
  --input        "D:\Production\SQ01\AlembicOut" `
  --templates    "houdini\Templates" `
  --cameras      "D:\Production\SQ01\Camera" `
  --sim-output   "D:\Production\SQ01\Sims" `
  --flipbook-output "D:\Production\SQ01\Flipbooks" `
  --hython       "C:\Program Files\Side Effects Software\Houdini 22.0.368\bin\hython.exe" `
  --ffmpeg       "C:\path\to\ffmpeg.exe" `
  --look bright --width 1920 --height 1080
```

`--character CharacterA` limits it to one character and `--shots 05 07 11` to
particular shots. `batch_flipbook.py` runs under ordinary Python and launches
hython itself; `flipbook_runner.py` does a single shot and is what you call to
redo one.

## What one shot does

1. Loads the character's HIP template.
2. Deletes any camera subnet the template was saved with, then imports the
   shot's camera FBX, so exactly one camera is present. Templates in this show
   carry leftovers from whichever shot was open when they were last saved.
3. Points `/obj/alembic1/alembic1` at the extracted Alembic.
4. Sets the playbar to the simulation range. This is what drives the cache --
   `vellumio1`'s frame parameters are `$FSTART`/`$FEND` expressions, not values.
5. Caches the Vellum solve, then executes `/obj/alembic1/rop_alembic1`.
6. Sets the display flag on `/obj/alembic1/FlipBook`, renders through the shot
   camera, and encodes the frames to H.264.

Naming follows the same contract as the rest of the pipeline. An input of
`SQ01_Shot01_CharacterA_120F.abc` produces `SQ01_Shot01_CharacterA.abc` next to the
other sims and `SQ01_Shot01_CharacterA.mp4` in the flipbook folder. The camera is
matched from the sequence and shot tokens: `SQ01_Shot01_Camera.fbx`.

## Frame ranges

The simulation runs from `--start-frame` (default -50) so the cloth settles
before the shot starts. The flipbook starts at `--first-frame` (default 1) so
that pre-roll stays out of the review MP4.

`rop_alembic1`'s own `f1`/`f2` are deliberately left alone. The templates set
`f1` to 0 and `f2` to `$FEND`; overwriting `f1` with the pre-roll start, which
is what `headless_runner.py` does, would put the settling frames into the
delivered cache.

## Three constraints worth knowing

**A viewport flipbook needs a GUI.** `Render > Flipbook` is a viewport
operation and is not available to hython. The OpenGL ROP is the headless
equivalent: the same shaded-viewport image through the same camera, without the
viewport HUD and ignoring interactive display options. Expect it to be close to
what you see interactively, not identical.

**One Houdini process per shot.** The OpenGL ROP segfaults on the second render
inside a process, and it segfaults again during interpreter teardown even when
the render succeeded. `batch_flipbook.py` therefore spawns a fresh hython per
shot and judges success by the runner's `OK` line rather than by exit code.

**MP4 needs a real ffmpeg.** Writing `.mp4` straight from the OpenGL ROP
produces a file with no `moov` atom that no player will open. The runner renders
a JPEG sequence and encodes it instead. Houdini's bundled `hffmpeg.exe` is built
without `libx264`, so pass a full ffmpeg via `--ffmpeg`; `libopenh264` in
`hffmpeg` works as a fallback if you change the codec.

## The review look

`--look` adds lights, a backdrop and a floor: `bright` (the default),
`studio`, `dark`, or `none` for the raw viewport on black. None of it is
placed in world space, so no template needs adjusting and no shot needs
tuning:

- Distant lights **parented to the shot camera** carry direction only.
- A backdrop card **parented to the camera**, sized from its focal and
  aperture, and pushed well behind the subject -- close in, it lands inside
  the key light's shadow map and a ghost copy of the character appears on it.
- A floor at the subject's **bounding-box minimum Y**, measured per shot,
  because feet in this show are not at a constant height.

It is built after the cache and after the Alembic export, so it cannot reach
the delivered result, and the scene is never saved back to the template.

This is a review look, not a lighting check: it shows silhouette, fold motion
and ground contact, and says nothing about how the shot is actually lit.

## What gets rendered

Templates carrying a `FlipBook` null render that -- typically it
merges the simulated cloth with the collision body, so the character is whole.
Rendering the exported cache instead would give you a headless torso, since the
cache holds only the garments.

Templates without one fall back to whatever node currently has the display
flag, which is what a viewport flipbook would show today. The runner logs which
was used on every shot.

## Vellum cache names

Templates ship with whatever `basename` was last used -- often another
character entirely. The runner sets it per shot
(`SQ01_Shot01_CharacterA.vellumio1`) so shots do not overwrite each other's cache.
