"""Check a template back in the way it was checked out.

A runner opens a HIP, changes a handful of parameters, executes a ROP, and
never saves. Anything else it disturbs is invisible: the scene is discarded at
exit, so a mistake shows up only in the delivered cache.

That is exactly how the blendshape incident happened. The refresh toggle left
``blendshapes1`` active on the two templates that ship it bypassed, and the
cloth came out thicker than the artist's own solve on every shot for those
characters. Frame counts, file sizes and naming were all correct, so nothing
caught it.

Taking a snapshot of every node's bypass flag on load and comparing before the
export turns that class of mistake into a loud failure on the first shot. It is
exact -- a bypass flag is a boolean, so there is no threshold to tune and no
false positives.

See docs/TEMPLATE_STATE_GUARD.md for the reasoning in full.
"""

from __future__ import annotations

try:
    import hou
except ImportError:  # pragma: no cover - only importable under hython
    hou = None

DEFAULT_ROOT = "/obj/alembic1"


class TemplateStateError(RuntimeError):
    """A node was left in a different state than the template has it."""


def bypass_snapshot(root: str = DEFAULT_ROOT) -> dict:
    """Every node's bypass flag under ``root``, keyed by path.

    Returns an empty mapping when the network is absent, so a template that
    does not follow the usual layout is simply not checked rather than
    breaking the run. The nodes the runner actually needs are required
    separately and will fail on their own.
    """
    if hou is None:
        return {}
    container = hou.node(root)
    if container is None:
        return {}
    try:
        children = container.allSubChildren()
    except Exception:
        return {}

    state = {}
    for node in children:
        checker = getattr(node, "isBypassed", None)
        if checker is None:
            continue
        try:
            state[node.path()] = bool(checker())
        except Exception:
            continue
    return state


def assert_restored(before: dict, root: str = DEFAULT_ROOT) -> None:
    """Raise if any node's bypass flag differs from the snapshot.

    Nodes that appeared or disappeared since the snapshot are ignored: the
    runner adds its own (lights, a backdrop, an imported camera) and those are
    not part of the template's state.
    """
    if not before:
        return
    after = bypass_snapshot(root)
    moved = [path for path, was in before.items()
             if path in after and after[path] != was]
    if not moved:
        return
    detail = "\n  ".join(
        "%s: template has bypassed=%s, run left it %s"
        % (path, before[path], after[path]) for path in sorted(moved))
    raise TemplateStateError(
        "Refusing to export -- the delivered cache would not match the "
        "template.\n  " + detail)
