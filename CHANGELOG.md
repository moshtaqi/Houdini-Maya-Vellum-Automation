# Changelog

## Unreleased

### Added

- A template state guard. Both runners snapshot every node's bypass
  flag when the template loads and refuse to export if anything moved
  that they did not put back, so a disturbed template fails on the
  first shot rather than shipping. See
  [docs/TEMPLATE_STATE_GUARD.md](docs/TEMPLATE_STATE_GUARD.md).
- Unified PyQt6 Command Deck.
- Guided Maya export workflow and multi-character shot queue.
- Headless Hython runner with template validation and progress.
- Comfortaa typography and QtAwesome icons.
- Repository setup scripts and documentation.
- Maya 2020/Python 2.7 runtime smoke test and compatibility maintenance guide.
- Shared design system in `ui/` (`theme.py` tokens plus `widgets.py`
  components) and `docs/DESIGN_SYSTEM.md`.
- Live per-stage status and DCC runtime health in the sidebar.
- Empty states on every table, and severity-tinted process logs.
- An Environment panel and a template-library listing on the Overview.
- Soccer-sequence characters: HeroSoccer, SidekickSoccer, StrikerSoccer,
  WingerSoccer, CaptainSoccer, Player01, Player02, Player07, and Player08. Object
  lists are transcribed from the Maya selection shelf, in shelf order.

- A Flipbook tab on the Simulate screen: camera folder, MP4 output, ffmpeg
  (auto-detected), review look, resolution, frame rate and first frame. The
  queue gains a Camera column and a Cameras found stat, and Start becomes
  Simulate + flipbook.
- A review look for flipbooks -- camera-parented lights and backdrop, and a
  floor at the subject's lowest point. Built per shot from the camera and the
  character's bounds, so no template needs adjusting.
- Camera flipbooks. `houdini/flipbook_runner.py` simulates one shot and
  renders a review MP4 through that shot's camera, and
  `houdini/batch_flipbook.py` drives it across a character's shots, one
  Houdini process each. See [docs/FLIPBOOKS.md](docs/FLIPBOOKS.md).

### Changed

- Templates for finished projects removed from `houdini/Templates/`; the
  library now holds only the current show's Player rigs. Recover any of them
  with `git checkout` if a shot needs revisiting.

- Rebuilt the interface around one design system. A single sidebar replaces the
  icon rail and the stage stepper, every page now shares the same header and
  counter strip, and the Maya and Houdini workspaces read as one product.
- Moved the interface to the system UI face with a monospace face for paths,
  node names, and logs; Comfortaa is now the wordmark only.
- Reduced the accent palette to one interactive colour, with DCC colours kept
  as identity marks and the remaining colours reserved for state.
- Promoted the Maya run controls into the page header so they stay reachable
  from any step, and split object matching out of the character library.
- Made the Maya exporter's configuration a two-column layout.
- Made the out-of-process Maya exporter valid on both Python 2.7 and Python 3.
- Changed the default Maya runtime to Maya 2020 while retaining `MAYA_PATH`
  overrides for newer versions.
- Connected the Extract screen's Maya Installation field to export workers.

- The Simulate screen now defaults to the newest installed Houdini rather
  than a pinned 21.0.440, which reported a missing runtime on machines
  that had Houdini installed under any other version.

### Fixed

- The blendshape refresh forced `blendshapes1` active instead of
  restoring the template's own setting. Two templates ship that node
  bypassed, so their delivered cloth came out roughly 1-2 units
  thicker than the artist's own solve. Both runners now snapshot the
  state, toggle to force the recook, and put it back. See
  [docs/TEMPLATE_STATE_GUARD.md](docs/TEMPLATE_STATE_GUARD.md) for the guard
  that would have caught it.

- Export success was judged with integer division under Maya 2020's Python 2.7
  (`bytes / (1024 * 1024)`), so any Alembic under 1 MB measured as 0 MB and a
  perfectly good export was reported as failed. The check now works in bytes,
  and its floor rejects only a file too small to be a real Alembic archive
  rather than demanding an arbitrary 0.1 MB.
- Filename character detection now reads the character library instead of a
  hard-coded three-name list, and matches the longest name first so a shot
  named for a variant resolves to the variant rather than the base character.
- Removed 77 inline widget style sheets from the Maya exporter that the shell
  had been stripping at runtime; widgets created after startup, such as
  character chips and result rows, no longer keep the old look.
- Sidebar navigation labels no longer truncate, and workflow step labels no
  longer clip when they become active.
- Status tags in tables no longer clip: columns holding cell widgets are sized
  explicitly rather than by `ResizeToContents`.
- The character remove control now sits inside its chip, so it is clear which
  assignment it drops.
- Checkbox ticks and dropdown carets render again after the controls were
  styled.
- Transparent labels under Remote Desktop.
- Redundant Maya Actions column and clipped character names.
- Crash when adding a second character to a shot.
