# Proposed Guard: Template State Must Round-Trip

Not implemented. Written up after the SQ12 blendshape incident so the reasoning
survives, and so whoever picks it up does not have to re-derive it.

## The incident

`flipbook_runner.simulate()` refreshed the blendshape node by toggling its
bypass flag:

```python
blendshapes.bypass(True)
blendshapes.bypass(False)   # always leaves it ACTIVE
```

The toggle came from `headless_runner.py`, where it exists to force a recook.
It works only if every template ships that node active. Two do not:

| template | `blendshapes1` as saved |
| --- | --- |
| `HeroSoccer.hip` | **bypassed** |
| `SidekickSoccer.hip` | **bypassed** |
| `StrikerSoccer.hip` | active |
| `CaptainSoccer.hip` | active |
| `WingerSoccer.hip` | node absent |

So on Hero and Sidekick the runner switched on a deformer the artist had
deliberately switched off, and the delivered caches carried a garment that was
about 1-2 units thicker front to back while height and width were untouched.

Measured against the artist's own solve of the same shot, from the same
template and the same input Alembic:

| | max point deviation |
| --- | --- |
| before the fix | 2.862 - 3.838 |
| after the fix | 0.083 - 0.146 |

The remaining 0.1 is Vellum's own threading non-determinism. The defect was
roughly twenty-five times larger than the solver's noise floor.

## Why nothing caught it

Verification checked frame counts against the source Alembic, file integrity,
container format and naming. All of that passed, because all of it was true.
Nothing looked at the geometry, so 26 SQ26 shots and 10 SQ12 shots were
reported clean and four of them were wrong. It surfaced only because the artist
inspected the mesh by hand.

The flipbooks did not show it either. At the framing these shots use, a couple
of units of thickness is invisible.

## The guard

Record every node's bypass state before the run, compare afterwards, and refuse
to export if anything moved that the runner did not deliberately move.

```python
def bypass_snapshot(root="/obj/alembic1"):
    """Every node's bypass flag, so the template can be checked back in."""
    return {n.path(): n.isBypassed() for n in hou.node(root).allSubChildren()
            if hasattr(n, "isBypassed")}


def assert_bypass_restored(before, root="/obj/alembic1"):
    after = bypass_snapshot(root)
    moved = [p for p in before if p in after and before[p] != after[p]]
    if moved:
        raise RuntimeError(
            "These nodes were left in a different bypass state than the "
            "template has them:\n  " + "\n  ".join(
                "%s: template=%s, now=%s" % (p, before[p], after[p])
                for p in moved))
```

Take the snapshot straight after `hou.hipFile.load`, assert just before
`rop_alembic1` executes. It would have stopped the very first Hero shot with:

```
ERROR: /obj/alembic1/blendshapes1: template=True, now=False
```

instead of producing four wrong caches that passed every check.

### Why this one

It is exact. There is no threshold to tune and no judgement call: the template
either comes back the way it arrived or it does not. It also generalises -- it
catches any node the runner disturbs in future, not just this one.

The properties that make it worth having:

- **Fails loudly and early**, before an expensive solve is delivered.
- **No false positives.** A bypass flag is a boolean; it either matches or it
  does not.
- **Costs nothing.** Two dictionary walks per shot.

## The alternative that was rejected

Compare the delivered cloth's bounding box against the garment that went in and
warn when it grows disproportionately on one axis. This bug would have shown up
as roughly 6% growth in Z with X and Y unchanged.

It was rejected because cloth legitimately changes shape when simulated --
drape, billow, a character running -- so the check needs a threshold, and any
threshold is either loose enough to miss real problems or tight enough to cry
wolf on good shots. A check that is not trusted is not run.

Worth revisiting only if a defect appears that the state guard cannot catch,
because it would have to come from the solve itself rather than from the runner
disturbing the scene.

## Scope if implemented

`flipbook_runner.simulate()` and `headless_runner.process_file()` both load a
template, change parameters, and execute a ROP. Both should snapshot on load
and assert before export. Parameters the runner sets on purpose -- the Alembic
path, the Vellum cache basename, the frame range, the ROP filename -- are not
bypass flags, so they do not need excluding.
