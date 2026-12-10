# Houdini Template Contract

> HIP templates are **not** kept in this repository. They are production
> assets, and the repository is public. Keep them on the share (for this show,
> `D:\Production\Templates`) and point the batch at them with `--templates`, or set the
> HIP templates folder on the Simulate screen. `houdini/Templates/` is
> gitignored so a local working copy never gets committed.

The Alembic character token must match a HIP filename:

```text
SQ13_Shot01_Player01_24F.abc
houdini/Templates/Player01.hip
```

Matching is case-insensitive.

## Required Nodes

| Node | Parameters | Purpose |
| --- | --- | --- |
| `/obj/alembic1/alembic1` | `fileName` | Alembic input |
| `/obj/alembic1/rop_alembic1` | `filename`, `trange`, `f1`, `f2`, `execute` | Final export |

Expected production nodes:

| Node | Action | Purpose |
| --- | --- | --- |
| `/obj/alembic1/vellumio1` | `execute` | Cache Vellum |
| `/obj/alembic1/blendshapes1` | bypass toggle | Refresh state |

## Supported Filenames

```text
SQ13_Shot01_Player01_24F.abc
SQ13_Shot05_Player01_75F.abc
SQ13_Shot05_Player01_75.abc
SQ04_Shot02_Mr_Incredible_150.abc
```

Character names may contain underscores.

## Adding a Template

1. Duplicate a working template.
2. Verify the required nodes and parameters.
3. Name it after the character token.
4. Add it to `houdini/Templates/`.
5. Refresh the Simulate queue and confirm the match.

## Deriving One Template From Another

Step 1 above is only cheap when the garment matches. A template's pin masks are
painted on one particular mesh, so **pick the base by topology, not by
character**. SQ25's new players needed shirts of 5,484 points and 5,388
primitives, which is Striker's shirt exactly; Hero's (22,250) and Captain's
(15,178) are different meshes, and their painted masks would have landed on
nothing.

Four things in a template are bound to a character. Two follow automatically,
two do not:

| what | how it is bound | on a copy |
| --- | --- | --- |
| `shirt`, `short` blasts | `@path=...` naming the cloth | must be repointed |
| `collision` blast | expression reading the two above | follows on its own |
| `blast1` (collider trim) | a list of primitive **numbers** | must be cleared |
| `shirt_clean_up_mesh`, `shorts_clean_up_mesh` | primitive numbers, but indexed into the garment | carry over if the garment is identical |

Primitive numbers are the trap. They depend on which meshes are in the cache
and the order Alembic writes them, so `blast1`'s list -- which trims a couple
of thousand body and sleeve primitives out of the collider -- deletes arbitrary
geometry on anyone else's cache. Clearing it keeps the whole body and the medal
as collider, which is the conservative reading. Whether the trim is worth
recreating is a question for the flipbook, after the first shot.

The garment cleanups are safe only because the garment is verified identical
first. Check points *and* primitives; they are not the same test.

### Read the cloth path out of the cache

Do not compose the `@path=` pattern from the mesh name. The shape suffix is not
a convention: these player rigs name a shape `Shirt_Low_Shape` where Striker's
names hers `ShirtShape`. A composed pattern matched nothing, and that failure
is silent -- the blast yields empty geometry, the solver has nothing to solve,
and the shot still reports success.

Load the character's own cache, read its distinct `path` values, and match on
the **transform** (the first component) rather than the shape:

```
/SoccerPlayer04_Rig_FN:Shirt_Low/SoccerPlayer04_Rig_FN:Shirt_Low_Shape
 ^-------------- match this ----^
```

### Confirm it before simulating

Cook the copy and compare against the base: the cloth blasts should report the
same primitive and point counts, the garment cleanups likewise, and the
collider should list the body and that character's medal. An empty blast is the
failure to look for.

### Worn props need no wiring

`collision` removes only the shirt and shorts, so everything else in the cache
is already collision geometry -- body, socks, and the medal included. Getting
a prop to collide is therefore an *export* question, not a template one: put it
in the cache and the solver collides against it.
