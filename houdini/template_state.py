"""Check a template back in the way it was checked out.

A runner opens a HIP, changes a handful of parameters, executes a ROP, and
never saves. Anything else it disturbs is invisible: the scene is discarded at
exit, so a mistake shows up only in the delivered cache.

A refresh toggle that leaves a Blend Shapes node enabled on a template that
ships it bypassed is the typical case: the cloth comes out thicker than the
artist's own solve on every shot, while frame counts, file sizes and naming
are all correct, so nothing catches it.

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


# Node types that hold on to what they last cooked and are not recooked when a
# headless run swaps the Alembic underneath them. Toggling bypass forces it.
REFRESH_NODE_TYPES = ("blendshapes",)


def _base_type(node) -> str:
    """``blendshapes::2.0`` -> ``blendshapes``; empty if the type is unreadable."""
    try:
        return node.type().name().split("::")[0].lower()
    except Exception:
        return ""


def refresh_nodes(root: str = DEFAULT_ROOT,
                  types: tuple = REFRESH_NODE_TYPES) -> list:
    """Force every node of ``types`` under ``root`` to recook.

    Each node's own bypass setting comes back afterwards: a template may ship
    one deliberately bypassed, and leaving it enabled changes the cloth.
    Found by type rather than by name, so a template is free to name, add or
    leave out these nodes. Returns ``(path, was_bypassed)`` per node.
    """
    if hou is None:
        return []
    container = hou.node(root)
    if container is None:
        return []
    refreshed = []
    for node in container.allSubChildren():
        if _base_type(node) not in types:
            continue
        was_bypassed = node.isBypassed()
        node.bypass(not was_bypassed)
        node.bypass(was_bypassed)
        refreshed.append((node.path(), was_bypassed))
    return refreshed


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
