# Houdini Template Contract

The Alembic character token must match a HIP filename:

```text
SQ24_Shot23_Inspector_Detective_180F.abc
houdini/Templates/Inspector_Detective.hip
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
SQ04_Shot01_Chef200F.abc
SQ04_Shot01_Chef_200F.abc
SQ04_Shot01_Chef_200.abc
SQ04_Shot02_Mr_Incredible_150.abc
```

Character names may contain underscores.

## Adding a Template

1. Duplicate a working template.
2. Verify the required nodes and parameters.
3. Name it after the character token.
4. Add it to `houdini/Templates/`.
5. Refresh the Simulate queue and confirm the match.
