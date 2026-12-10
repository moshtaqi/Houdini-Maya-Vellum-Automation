# Character Definitions

`CHARACTER_DEFINITIONS` in `maya/config.py` says which meshes an export
selects. Each entry is transcribed from a button on the artist's Maya selection
shelf (`maya/2020/prefs/shelves/shelf_Custom.mel`), in the shelf's own order,
so that an automated export selects exactly what clicking that button selects.

The shelf is the source of truth. When it changes, the config follows.

## Reading the shelf

The shelf is MEL. Each button's `-command` is a run of `select -r`/`-add`
calls, so the object list can be lifted from it directly rather than by hand.
Two details make a diff worth doing rather than eyeballing:

- A button's `-label` is not its config key. `SoccerPlayer04` maps to
  `Player04`, and a legacy `Hero` button duplicates `HeroSoccer`.
- Some labels appear twice. There are two `Player02` buttons -- one plain, one
  that adds `Dressing_Room:Closet_Geo` for the dressing-room scenes. The config
  carries the plain one.

## Props are part of the character

A character's definition is not limited to their own rig. From September 2026
every soccer character also selects two `Medal_Type02` meshes, which live in
separate references:

| character | medal namespace |
| --- | --- |
| `WingerSoccer` | `Medal_Type02_Rig_FN` (its cylinder is `Cylinder1`) |
| `StrikerSoccer` | `Medal_Type02_Rig_FN1` |
| `HeroSoccer` | `Medal_Type02_Rig_FN4` |
| `CaptainSoccer` | `Medal_Type02_Rig_FN5` |
| `SidekickSoccer` | `Medal_Type02_Rig_FN6` |

The medal is worn, and the templates collide cloth against it, so an export
without it thins the drape at the chest.

**The numbering is reference load order, not identity.** It cannot be inferred
from the character, it is not guaranteed to survive into a new sequence, and it
is not even internally consistent on the shelf -- the `SoccerPlayer04` button
selects `Medal_Type02_Rig_FN5`, which belongs to Captain. Player04's own medals
are `FN2` and `FN8`.

Confirm the mapping before trusting it on a new sequence, and confirm it
**per shot**: the animators re-assign medals between scenes. In SQ25 shot05,
Player04's first copy wears the medal Captain wears everywhere else.

There is nothing structural to read. The medals are not parented to anyone,
not constrained to anyone, and have no incoming connections -- each is
keyframed on its own rig -- so ownership can only be measured. Three attempts
were needed to measure it correctly:

1. **Distance between bounding-box centres.** Useless. It measured the whole
   medal *namespace*, rig controls included, so it was not measuring where the
   medal is. It reported one medal as 1,244 units from everybody.
2. **Variation of that distance over time.** No better. The characters stand in
   a huddle and move together, so every candidate scored alike -- 0.86 against
   0.93 for the right answer versus the wrong one.
3. **Position in the wearer's own moving frame.** This works. A local frame is
   built from three vertices near the top of each character's shirt, and the
   medal's centre is expressed in it. A worn medal barely shifts in that frame;
   anyone else's swings about. Genuine pairs land 5-27 units apart with the
   runner-up 2-26x worse.

Two refinements matter as much as the measure:

- **Gate on distance.** A worn medal is within about 45 units. Without the
  gate, a medal whose wearer is absent from the shot gets forced onto whoever
  is left -- in shot03 that put Captain's medal on Striker at 126 units and left
  Striker's own medal unassigned.
- **Assign globally, not per medal.** Each character wears at most one medal,
  so nearest-wins double-books: in shot01 Hero was the closest chest to two
  medals and Sidekick to another two. Take the most confident pair, retire both,
  repeat.

`scratchpad/match_medals.py` in the session that built SQ25 implements this;
the SQ25 result is recorded in `maya/config.py` next to the per-shot mapping.

## The cast varies between shots

A sequence folder does not mean every shot holds every character. In SQ25:

| shot | of Hero, Striker, Winger, Captain |
| --- | --- |
| 01, 02, 06, 07, 08 | all four |
| 03 | Hero, Striker |
| 04 | Captain |
| 05 | Hero, Striker |

`FILE_CHARACTER_MAPPING` must reflect that, and is best derived by opening each
scene and checking rather than assumed from the folder listing.

Getting it wrong used to be silent. Asked for Winger in shot03, where no
`Winger_Rig_FN` namespace exists at all, the exporter warned about six missing
meshes, resolved the two medals -- present, because medal namespaces are
numbered independently of who is in the shot -- and wrote a cache of nothing
but a medal. Correctly named, comfortably above the size threshold, and worth
nothing. A character that resolved to *nothing* was worse: it fell through to
auto-detection and then to every transform in the scene.

## The completeness guard

`require_complete_character` (on by default, exact matching only) refuses to
export a character unless the whole definition resolves. It checks twice,
because there are two ways to lose an object:

1. **Before resolution** -- the object is not in the scene. Usually the
   character is not in the shot. The message says so and names what is missing.
2. **After resolution** -- the object exists but did not come back. This is how
   the medals were lost when they were first added: character scoping, which
   keeps normalized and fuzzy matching from wandering into a neighbouring rig,
   also discarded the two exact names that pointed outside `Hero_Rig_FN`.

Exact names are no longer scoped. Scoping guards a *guess*; an exact name is a
transcription of one node, and some of what a character wears is referenced
separately from their rig.

## Checking a config against the shelf

Worth doing after any shelf change, and it is quick -- parse the buttons, then
compare each object list against the config entry for equality including order.
The one expected difference is the duplicated `Player02` label described above.
Everything else should match exactly; a count that matches while the contents
do not is the failure this catches.
