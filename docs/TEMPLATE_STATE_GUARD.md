# Template State Guard

A runner opens a HIP, changes a handful of parameters, executes a ROP, and
never saves. Anything else it disturbs is invisible -- the scene is discarded at
exit, so a mistake surfaces only in the delivered cache.

`houdini/template_state.py` snapshots every node's bypass flag when the
template loads and compares it before the export. If anything moved that the
runner did not put back, the shot fails instead of shipping.

## The incident that motivated it

`simulate()` refreshed the blendshape node by toggling its bypass flag:

```python
blendshapes.bypass(True)
blendshapes.bypass(False)   # always leaves it ACTIVE
```

That works only if every template ships the node active. Two do not:

| template | `blendshapes1` as saved |
| --- | --- |
| `HeroSoccer.hip` | **bypassed** |
| `SidekickSoccer.hip` | **bypassed** |
| `StrikerSoccer.hip` | active |
| `CaptainSoccer.hip` | active |
| `WingerSoccer.hip` | node absent |

So on Hero and Sidekick the runner switched on a deformer the artist had
deliberately switched off. Measured against the artist's own solve of the same
shot, from the same template and the same input:

| | max point deviation |
| --- | --- |
| before the fix | 2.862 - 3.838 |
| after the fix | 0.083 - 0.146 |

The remaining 0.1 is Vellum's threading non-determinism. The defect was roughly
twenty-five times the solver's noise floor -- and it still looked right in a
flipbook, because at those framings a couple of units of thickness is invisible.

Verification checked frame counts, file integrity, container format and naming.
All of it passed, because all of it was true. Nothing looked at the geometry.

## What the guard does

```python
template_bypass = template_state.bypass_snapshot()   # straight after load
...
template_state.assert_restored(template_bypass)      # before the ROP executes
```

On a violation it raises `TemplateStateError`:

```
Refusing to export -- the delivered cache would not match the template.
  /obj/alembic1/blendshapes1: template has bypassed=True, run left it False
```

Both `flipbook_runner.simulate()` and `headless_runner.process_file()` snapshot
on load and assert before their export. In a batch the shot fails and the driver
reports it; the other shots continue.

Nodes that appear or disappear between snapshot and check are ignored, because
the runner adds its own -- lights, a backdrop, an imported camera -- and those
are not part of the template's state. A template without `/obj/alembic1` is not
checked at all; the nodes the runner genuinely needs are required separately.

## Why this shape of check

It is exact. A bypass flag is a boolean, so there is no threshold to tune and no
false positives, and it costs two dictionary walks per shot. It also
generalises: it catches any node a future change disturbs, not just this one.

## The alternative that was rejected

Comparing the delivered cloth's bounding box against the garment that went in,
and warning when it grows disproportionately on one axis. This bug showed up as
roughly 6% growth in Z with X and Y unchanged.

Rejected because cloth legitimately changes shape when simulated -- drape,
billow, a character running -- so the check needs a threshold, and any threshold
is either loose enough to miss real problems or tight enough to cry wolf. A
check that is not trusted does not get run.

Worth revisiting only for a defect this guard cannot catch, which would have to
come from the solve itself rather than from the runner disturbing the scene.

## A trap worth knowing

Both runners are used two ways: hython executes them as scripts, and `app.py`
and the tests import them as `houdini.<module>`. A bare `import template_state`
only resolves the first way, so the guard silently became `None` under the
second and did nothing. The imports now try the bare form first and fall back to
the relative one.

This was caught by reintroducing the original bug and confirming the guard
fired. It is worth re-running that mutation check after any change here -- a
guard that has never been seen to fail is not known to work.
