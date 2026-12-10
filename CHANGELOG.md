# Changelog

## Unreleased

### Added

- A Cloth Layer Polish HDA (`houdini/build_layer_polish_hda.py`), placed after
  Cloth Penetration Polish. Input 1 is the body and inputs 2–5 the garments
  from the inside out, with one output per garment. Where an inner garment
  comes through an outer one, only the outer one moves, and only outward. A
  ray from each point finds every inner surface it sits under (linings and
  pockets included), and half-edge tests catch narrow things like belt loops
  coming through between vertices. A Tuck Mask reverses the order where a
  garment is tucked in; it isn't verified on real tucked data yet.
- A Collider Intersection Fix HDA (`houdini/build_collider_fix_hda.py`),
  placed last before the solver's collision input. It pulls apart parts of the
  body that pass through each other (arms into the torso, forearms into the
  belly) and leaves a set gap for the cloth. Buried points are found by winding
  number, because an SDF of a self-intersecting mesh reads buried surface as
  sitting on the surface: on the SQ16 referee it saw 258 of 1955. Any pass
  that folds the surface through itself is withdrawn.
- A template state guard. Both runners snapshot every node's bypass
  flag when the template loads and refuse to export if anything moved
  that they did not put back, so a disturbed template fails on the
  first shot rather than shipping. See
  [docs/TEMPLATE_STATE_GUARD.md](docs/TEMPLATE_STATE_GUARD.md).
- A completeness guard on Maya exports. A character is exported only if its
  whole definition resolves; otherwise the shot fails and names what is
  missing. The cast varies between shots in a sequence, and asking for a
  character who is not in one used to produce a plausible cache of their
  medal alone. See
  [docs/CHARACTER_DEFINITIONS.md](docs/CHARACTER_DEFINITIONS.md).
- The `Medal_Type02` props each soccer character wears, added to their object
  lists. The medal is a collider the templates already expected; exports
  without it thinned the drape at the chest.
- Characters the selection shelf had but the config did not: `Player03`,
  `Player04`, `Player05`, `Player06` and `Traveler`.
- `FILE_CHARACTER_PROPS`, which attaches objects to a character for one
  specific file. Needed because what a character wears is not always fixed:
  SQ25's medals are keyframed on their own rigs, with no constraint or parent
  tying them to anybody, and the animators re-assigned them between scenes.
  Props go through the completeness guard like anything else.
- An `EXPORT_CHARACTERS` filter, so a run can cover part of the cast without
  editing the mapping. Same shape as the existing `EXPORT_WORKER_ID` sharding.
- `Player04A`/`Player04B` and `Player05A`/`Player05B`. SQ25 references each of
  those rigs twice and animates the copies as different children, so each
  instance is its own character and its own template.
- Guidance in [docs/TEMPLATES.md](docs/TEMPLATES.md) on deriving one template
  from another: pick the base by garment topology rather than by character,
  read the cloth's `@path` out of the cache instead of composing it, and clear
  the collider trim because primitive numbers do not survive a change of cache.
- `docs/CHARACTER_DEFINITIONS.md`, on keeping the config in step with the
  selection shelf, why medal namespaces cannot be inferred, and how the cast
  varies per shot.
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

- Character data now lives only in local configuration. The Maya exporter
  GUI no longer carries built-in characters; its character list comes from
  `CHARACTER_DEFINITIONS` in `maya/config.py`. Per-character review colours
  moved out of `houdini/review_look.py` into a local
  `houdini/review_colours.json` (see `review_colours.example.json`). The
  examples, tests and docs use placeholder character names.
- The HDA build scripts install to `~/Documents/houdini22.0/otls` for the
  current user instead of a fixed user path.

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

- Saving the Maya exporter's settings when `maya/config.py` existed but could
  not be loaded replaced its `CHARACTER_DEFINITIONS` with three hard-coded
  characters, dropping every other definition. It now refuses to save and
  reports why.
- Shot numbers were read only from names that spell "shot" out. SQ25 names
  its scenes `sq25_sh01_v06_Tpose.mb`, which matched nothing, so all eight
  shots fell back to the default and exported as Shot01 -- pairing every one
  of them with Shot01's camera. Abbreviated forms are now recognised, the
  shot's folder is used as a backstop, and a name that yields no shot number
  at all says so instead of quietly defaulting.
- Exact object names were filtered by character scope, which discarded any
  object outside the character's own rig -- including the medals, which are
  referenced separately. Scoping still applies to normalized and fuzzy
  matching, where a name is being guessed at.
- The MEL fallback for `AbcExport` built an unrunnable command: the job string
  contains `-file "path"`, and wrapping it in another pair of quotes ended the
  string early. It surfaced as `Line 1.764: Syntax error` rather than as the
  missing Alembic plugin that had sent it down that path.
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
