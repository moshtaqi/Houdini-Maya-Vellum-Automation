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
