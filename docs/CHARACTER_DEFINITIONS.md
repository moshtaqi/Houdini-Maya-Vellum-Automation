# Character Definitions

`CHARACTER_DEFINITIONS` in `maya/config.py` says which meshes an export
selects for each character. Nothing in the tool knows any character: every
name, rig namespace and mesh lives in this local file, which is never
committed. `maya/config.example.py` shows the shape with two placeholder
characters.

```python
CHARACTER_DEFINITIONS = {
    "CharacterA": {
        "objects": [
            "CharacterA_Rig:Body_Geo",
            "CharacterA_Rig:Shirt_Geo",
            "CharacterA_Rig:Pants_Geo",
        ],
        "detection_patterns": ["CharacterA_Rig:*"],
    },
}
```

- **The key is the handoff name.** The Alembic is written as
  `<SEQ>_<Shot>_<Key>_<EndFrame>F.abc`, and Houdini simulates it with
  `Templates/<Key>.hip`. Costumes or variants are separate keys
  (`CharacterA_Winter`).
- **`objects`** are exact node names, namespace included. A full DAG path
  (`"Rig:Clothes_Grp|Rig:Shirt"`) picks out a name that appears twice in one
  rig.
- **`detection_patterns`** recognise the character's rig in a scene. They are
  needed when the rig namespace does not contain the key.

## Where the lists come from

Whatever the artist selects by hand to export a character is the definition.
If the studio keeps selection shelf buttons or selection sets per character,
transcribe them in the same order, and treat the shelf as the source of truth:
when it changes, the config follows. Diffing the two -- each object list
against the config entry, order included -- catches a list whose count matches
while its contents do not.

Match the mesh set the character's Houdini template was built on. A template
that collides against a body, shoes or a worn prop needs those in the cache.

## Props are part of the character

A character's definition is not limited to their own rig. Anything worn or
carried that lives on its own reference -- a bag, a badge, a weapon -- belongs
in the list if the cloth should collide against it.

When a prop changes hands between shots (it is animated on its own rig, not
constrained to anyone), pin it per scene instead:

```python
FILE_CHARACTER_PROPS = {
    "D:/Production/SQ01/Maya/SQ01_Shot04.mb": {
        "CharacterA": ["Prop_Rig:Bag_Geo"],
    },
}
```

Reference numbering (`Prop_Rig1`, `Prop_Rig2`) is load order, not identity, so
confirm per shot who carries what before trusting it.

## The cast varies between shots

A sequence folder does not mean every shot holds every character.
`FILE_CHARACTER_MAPPING` must reflect that, and is best derived by opening
each scene and checking rather than assumed from the folder listing.

Getting it wrong used to be silent. Asked for a character who is not in the
shot, the exporter warned about the missing meshes, resolved whatever else
happened to exist -- a separately referenced prop, say -- and wrote a
correctly named cache, comfortably above the size threshold, and worth
nothing. A character that resolved to *nothing* was worse: it fell through to
auto-detection and then to every transform in the scene.

## The completeness guard

`require_complete_character` (on by default, exact matching only) refuses to
export a character unless the whole definition resolves. It checks twice,
because there are two ways to lose an object:

1. **Before resolution** -- the object is not in the scene. Usually the
   character is not in the shot. The message says so and names what is missing.
2. **After resolution** -- the object exists but did not come back. Character
   scoping, which keeps normalized and fuzzy matching from wandering into a
   neighbouring rig, used to discard exact names pointing outside the
   character's own rig, such as a prop on its own namespace.

Exact names are not scoped. Scoping guards a *guess*; an exact name is a
transcription of one node, and some of what a character wears is referenced
separately from their rig.
