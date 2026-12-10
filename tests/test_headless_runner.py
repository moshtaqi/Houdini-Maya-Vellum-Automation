from __future__ import annotations

import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import MagicMock

from houdini import headless_runner, template_state


class FakeParm:
    def __init__(self):
        self.value = None
        self.pressed = False

    def set(self, value):
        self.value = value

    def pressButton(self):
        self.pressed = True

    def name(self):
        return "execute"


class FakeContainer:
    """Stands in for /obj/alembic1 so the state snapshot has something to walk."""

    def __init__(self, children):
        self._children = list(children)

    def allSubChildren(self):
        return list(self._children)

    def path(self):
        return "/obj/alembic1"


class FakeType:
    def __init__(self, name):
        self._name = name

    def name(self):
        return self._name


class FakeNode:
    def __init__(self, path, bypassed=False, node_type="null"):
        self._path = path
        self._type = FakeType(node_type)
        self.parameters = {}
        self.bypass_values = []
        self._bypassed = bypassed

    def path(self):
        return self._path

    def parm(self, name):
        return self.parameters.setdefault(name, FakeParm())

    def parms(self):
        return list(self.parameters.values())

    def bypass(self, value):
        self.bypass_values.append(value)
        self._bypassed = value

    def isBypassed(self):
        return self._bypassed

    def type(self):
        return self._type


class HeadlessRunnerTests(unittest.TestCase):
    def test_supported_filename_formats(self):
        self.assertEqual(
            headless_runner.parse_filename("SQ04_Shot01_CharacterA200F.abc"),
            ("SQ04", "Shot01", "CharacterA", 200),
        )
        self.assertEqual(
            headless_runner.parse_filename("SQ04_Shot02_Character_B_150.abc"),
            ("SQ04", "Shot02", "Character_B", 150),
        )
        self.assertEqual(
            headless_runner.parse_filename("SQ04_Shot01_CharacterC_2F.abc"),
            ("SQ04", "Shot01", "CharacterC", 2),
        )

    def test_full_mocked_batch(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            input_dir = base / "input"
            templates_dir = base / "templates"
            output_dir = base / "output"
            input_dir.mkdir()
            templates_dir.mkdir()
            (input_dir / "SQ04_Shot01_CharacterC_42F.abc").touch()
            (templates_dir / "CharacterC.hip").touch()

            nodes = {
                path: FakeNode(path)
                for path in (
                    "/obj/alembic1/alembic1",
                    "/obj/alembic1/vellumio1",
                    "/obj/alembic1/rop_alembic1",
                )
            }
            # Any name: refresh finds these nodes by type.
            nodes["/obj/alembic1/wrinkle_blend"] = FakeNode(
                "/obj/alembic1/wrinkle_blend", node_type="blendshapes::2.0")
            nodes["/obj/alembic1"] = FakeContainer(nodes.values())
            fake_hou = MagicMock()
            fake_hou.LoadWarning = type("LoadWarning", (Exception,), {})
            fake_hou.Error = type("HouError", (Exception,), {})
            fake_hou.node.side_effect = nodes.get
            original_hou = headless_runner.hou
            original_state_hou = template_state.hou
            headless_runner.hou = fake_hou
            # template_state holds its own hou reference; without patching it
            # too the guard silently does nothing and the test proves little.
            template_state.hou = fake_hou
            try:
                result = headless_runner.run(
                    Namespace(
                        input=str(input_dir),
                        templates=str(templates_dir),
                        output=str(output_dir),
                        dry_run=True,
                        start_frame=-100,
                    )
                )
            finally:
                headless_runner.hou = original_hou
                template_state.hou = original_state_hou

            self.assertEqual(result, 0)
            fake_hou.playbar.setFrameRange.assert_called_once_with(-100, 2)
            self.assertTrue(nodes["/obj/alembic1/vellumio1"].parm("execute").pressed)
            self.assertTrue(nodes["/obj/alembic1/rop_alembic1"].parm("execute").pressed)
            blendshapes = nodes["/obj/alembic1/wrinkle_blend"]
            self.assertEqual(blendshapes.bypass_values, [True, False])
            # Started active, so it must end active.
            self.assertFalse(blendshapes.isBypassed())

    def test_bypassed_blendshapes_stays_bypassed(self):
        """A node the template ships bypassed must still be bypassed after a run.

        A refresh toggle that forces it active regardless silently changes
        the delivered cloth for any template that disables it.
        """
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            input_dir = base / "input"
            templates_dir = base / "templates"
            input_dir.mkdir()
            templates_dir.mkdir()
            (input_dir / "SQ04_Shot01_CharacterC_42F.abc").touch()
            (templates_dir / "CharacterC.hip").touch()

            blendshapes = FakeNode("/obj/alembic1/blendshapes1", bypassed=True,
                                   node_type="blendshapes")
            nodes = {
                "/obj/alembic1/alembic1": FakeNode("/obj/alembic1/alembic1"),
                "/obj/alembic1/vellumio1": FakeNode("/obj/alembic1/vellumio1"),
                "/obj/alembic1/blendshapes1": blendshapes,
                "/obj/alembic1/rop_alembic1": FakeNode("/obj/alembic1/rop_alembic1"),
            }
            nodes["/obj/alembic1"] = FakeContainer(nodes.values())
            fake_hou = MagicMock()
            fake_hou.LoadWarning = type("LoadWarning", (Exception,), {})
            fake_hou.Error = type("HouError", (Exception,), {})
            fake_hou.node.side_effect = nodes.get
            original_hou = headless_runner.hou
            original_state_hou = template_state.hou
            headless_runner.hou = fake_hou
            # template_state holds its own hou reference; without patching it
            # too the guard silently does nothing and the test proves little.
            template_state.hou = fake_hou
            try:
                result = headless_runner.run(
                    Namespace(
                        input=str(input_dir),
                        templates=str(templates_dir),
                        output=str(base / "output"),
                        dry_run=True,
                        start_frame=-100,
                    )
                )
            finally:
                headless_runner.hou = original_hou
                template_state.hou = original_state_hou

            self.assertEqual(result, 0)
            # Toggled to force a recook, then put back the way it was found.
            self.assertEqual(blendshapes.bypass_values, [False, True])
            self.assertTrue(blendshapes.isBypassed())


class TemplateStateTests(unittest.TestCase):
    """The guard that stops a disturbed template reaching the export."""

    def _network(self, **bypassed):
        nodes = {path: FakeNode(path, bypassed=state)
                 for path, state in bypassed.items()}
        container = FakeContainer(nodes.values())
        fake_hou = MagicMock()
        fake_hou.node.side_effect = lambda p: (
            container if p == "/obj/alembic1" else nodes.get(p))
        return nodes, fake_hou

    def test_snapshot_records_each_node(self):
        nodes, fake_hou = self._network(
            **{"/obj/a": True, "/obj/b": False})
        original = template_state.hou
        template_state.hou = fake_hou
        try:
            self.assertEqual(
                template_state.bypass_snapshot(),
                {"/obj/a": True, "/obj/b": False},
            )
        finally:
            template_state.hou = original

    def test_restored_state_passes(self):
        nodes, fake_hou = self._network(**{"/obj/a": True})
        original = template_state.hou
        template_state.hou = fake_hou
        try:
            before = template_state.bypass_snapshot()
            # Toggled and put back, the way the refresh does it.
            nodes["/obj/a"].bypass(False)
            nodes["/obj/a"].bypass(True)
            template_state.assert_restored(before)   # must not raise
        finally:
            template_state.hou = original

    def test_disturbed_state_raises(self):
        """A refresh that leaves a node enabled the template ships bypassed."""
        nodes, fake_hou = self._network(**{"/obj/alembic1/blendshapes1": True})
        original = template_state.hou
        template_state.hou = fake_hou
        try:
            before = template_state.bypass_snapshot()
            # What the old refresh did: forced active regardless.
            nodes["/obj/alembic1/blendshapes1"].bypass(False)
            with self.assertRaises(template_state.TemplateStateError) as caught:
                template_state.assert_restored(before)
        finally:
            template_state.hou = original
        message = str(caught.exception)
        self.assertIn("blendshapes1", message)
        self.assertIn("Refusing to export", message)

    def test_refresh_matches_type_not_name(self):
        """Only nodes of a refresh type are toggled, whatever they are called."""
        nodes = {
            "/obj/alembic1/blendshapes1": FakeNode(
                "/obj/alembic1/blendshapes1", node_type="null"),
            "/obj/alembic1/my_blend": FakeNode(
                "/obj/alembic1/my_blend", bypassed=True, node_type="blendshapes::2.0"),
        }
        container = FakeContainer(nodes.values())
        fake_hou = MagicMock()
        fake_hou.node.side_effect = lambda p: (
            container if p == "/obj/alembic1" else nodes.get(p))
        original = template_state.hou
        template_state.hou = fake_hou
        try:
            refreshed = template_state.refresh_nodes()
        finally:
            template_state.hou = original
        self.assertEqual(refreshed, [("/obj/alembic1/my_blend", True)])
        self.assertEqual(nodes["/obj/alembic1/blendshapes1"].bypass_values, [])
        self.assertTrue(nodes["/obj/alembic1/my_blend"].isBypassed())

    def test_missing_network_is_not_checked(self):
        """A template without the usual layout is skipped, not broken."""
        fake_hou = MagicMock()
        fake_hou.node.return_value = None
        original = template_state.hou
        template_state.hou = fake_hou
        try:
            self.assertEqual(template_state.bypass_snapshot(), {})
            template_state.assert_restored({})       # must not raise
        finally:
            template_state.hou = original


if __name__ == "__main__":
    unittest.main()
