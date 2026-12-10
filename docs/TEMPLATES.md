# Houdini Template Contract

> HIP templates are **not** kept in this repository. They are production
> assets. Keep them on your project share and point the batch at them with
> `--templates`, or set the HIP templates folder on the Simulate screen.
> `houdini/Templates/` is gitignored so a local working copy never gets
> committed.

The Alembic character token must match a HIP filename:

```text
SQ01_Shot01_CharacterA_120F.abc
Templates/CharacterA.hip
```

Matching is case-insensitive. One template per character (or per costume:
`CharacterA_Winter.hip` is matched by `SQ01_Shot01_CharacterA_Winter_120F.abc`).

## Required Nodes

| Node | Parameters | Purpose |
| --- | --- | --- |
| `/obj/alembic1/alembic1` | `fileName` | Alembic input |
| `/obj/alembic1/rop_alembic1` | `filename`, `trange`, `f1`, `f2`, `execute` | Final export |

Expected nodes:

| Node | Action | Purpose |
| --- | --- | --- |
| `/obj/alembic1/vellumio1` | `execute` | Cache Vellum |

Everything else inside the template is the artist's: garment blasts, constraints,
pins, cleanups. The runner does not care what they are called.

**Nodes refreshed by type.** Some nodes hold on to what they last cooked and
are not recooked when the runner swaps the Alembic underneath them. The runner
finds every node of those types under `/obj/alembic1` (today: Blend Shapes) and
toggles its bypass to force a recook, putting each node's own bypass setting
back afterwards. Name them anything; add or leave them out freely. The types
are listed in `REFRESH_NODE_TYPES` in `houdini/template_state.py`.

## Supported Filenames

```text
SQ01_Shot01_CharacterA_120F.abc
SQ01_Shot05_CharacterA_75F.abc
SQ01_Shot05_CharacterA_75.abc
SQ04_Shot02_Character_B_150.abc
```

Character names may contain underscores.

## Adding a Template

1. Duplicate a working template.
2. Verify the required nodes and parameters.
3. Name it after the character token.
4. Put it in the templates folder.
5. Refresh the Simulate queue and confirm the match.

## Deriving One Template From Another

Step 1 above is only cheap when the garment matches. A template's pin masks are
painted on one particular mesh, so **pick the base by topology, not by
character**. Two characters wearing the same garment mesh (same point *and*
primitive counts) can share a base template; a different mesh means the
painted masks land on nothing.

Parts of a template are bound to a character in different ways:

| what | how it is bound | on a copy |
| --- | --- | --- |
| garment blasts | `@path=...` naming the cloth | must be repointed |
| collision blast | an expression reading the garment blasts | follows on its own |
| collider trims by primitive number | a list of primitive **numbers** | must be cleared or redone |
| garment cleanups by primitive number | numbers indexed into the garment | carry over only if the garment is identical |

Primitive numbers are the trap. They depend on which meshes are in the cache
and the order Alembic writes them, so a collider trim saved as numbers deletes
arbitrary geometry on anyone else's cache. Clearing it keeps the whole body as
collider, which is the conservative reading; whether to recreate the trim is a
question for the flipbook, after the first shot.

Garment cleanups carry over only because the garment is verified identical
first. Check points *and* primitives; they are not the same test.

### Read the cloth path out of the cache

Do not compose the `@path=` pattern from the mesh name. Shape suffixes are not
a convention: one rig names a shape `Shirt_Low_Shape`, another `ShirtShape`. A
composed pattern that matches nothing fails silently -- the blast yields empty
geometry, the solver has nothing to solve, and the shot still reports success.

Load the character's own cache, read its distinct `path` values, and match on
the **transform** (the first component) rather than the shape:

```
/CharacterA_Rig:Shirt_Geo/CharacterA_Rig:Shirt_GeoShape
 ^------ match this -----^
```

### Confirm it before simulating

Cook the copy and compare against the base: the cloth blasts should report the
same primitive and point counts, the garment cleanups likewise, and the
collider should hold the body and anything worn over it. An empty blast is the
failure to look for.

### Worn props need no wiring

If the collision blast removes only the simulated garments, everything else in
the cache is already collision geometry -- body, shoes, and any prop exported
with the character. Getting a prop to collide is therefore an *export*
question, not a template one: put it in the character's definition (or in
`FILE_CHARACTER_PROPS` for one shot) and the solver collides against it.
