from __future__ import annotations

import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import MagicMock

from houdini import headless_runner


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


class FakeNode:
    def __init__(self, path, bypassed=False):
        self._path = path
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


class HeadlessRunnerTests(unittest.TestCase):
    def test_supported_filename_formats(self):
        self.assertEqual(
            headless_runner.parse_filename("SQ04_Shot01_Chef200F.abc"),
            ("SQ04", "Shot01", "Chef", 200),
        )
        self.assertEqual(
            headless_runner.parse_filename("SQ04_Shot02_Mr_Incredible_150.abc"),
            ("SQ04", "Shot02", "Mr_Incredible", 150),
        )
        self.assertEqual(
            headless_runner.parse_filename("SQ04_Shot01_Waiter_2F.abc"),
            ("SQ04", "Shot01", "Waiter", 2),
        )

    def test_full_mocked_batch(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            input_dir = base / "input"
            templates_dir = base / "templates"
            output_dir = base / "output"
            input_dir.mkdir()
            templates_dir.mkdir()
            (input_dir / "SQ04_Shot01_Waiter_42F.abc").touch()
            (templates_dir / "Waiter.hip").touch()

            nodes = {
                path: FakeNode(path)
                for path in (
                    "/obj/alembic1/alembic1",
                    "/obj/alembic1/vellumio1",
                    "/obj/alembic1/blendshapes1",
                    "/obj/alembic1/rop_alembic1",
                )
            }
            fake_hou = MagicMock()
            fake_hou.LoadWarning = type("LoadWarning", (Exception,), {})
            fake_hou.Error = type("HouError", (Exception,), {})
            fake_hou.node.side_effect = nodes.get
            original_hou = headless_runner.hou
            headless_runner.hou = fake_hou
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

            self.assertEqual(result, 0)
            fake_hou.playbar.setFrameRange.assert_called_once_with(-100, 2)
            self.assertTrue(nodes["/obj/alembic1/vellumio1"].parm("execute").pressed)
            self.assertTrue(nodes["/obj/alembic1/rop_alembic1"].parm("execute").pressed)
            blendshapes = nodes["/obj/alembic1/blendshapes1"]
            self.assertEqual(blendshapes.bypass_values, [True, False])
            # Started active, so it must end active.
            self.assertFalse(blendshapes.isBypassed())

    def test_bypassed_blendshapes_stays_bypassed(self):
        """A node the template ships bypassed must still be bypassed after a run.

        The refresh toggle used to force this node active regardless, which
        silently thickened the delivered cloth on the two characters whose
        templates disable it.
        """
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            input_dir = base / "input"
            templates_dir = base / "templates"
            input_dir.mkdir()
            templates_dir.mkdir()
            (input_dir / "SQ04_Shot01_Waiter_42F.abc").touch()
            (templates_dir / "Waiter.hip").touch()

            blendshapes = FakeNode("/obj/alembic1/blendshapes1", bypassed=True)
            nodes = {
                "/obj/alembic1/alembic1": FakeNode("/obj/alembic1/alembic1"),
                "/obj/alembic1/vellumio1": FakeNode("/obj/alembic1/vellumio1"),
                "/obj/alembic1/blendshapes1": blendshapes,
                "/obj/alembic1/rop_alembic1": FakeNode("/obj/alembic1/rop_alembic1"),
            }
            fake_hou = MagicMock()
            fake_hou.LoadWarning = type("LoadWarning", (Exception,), {})
            fake_hou.Error = type("HouError", (Exception,), {})
            fake_hou.node.side_effect = nodes.get
            original_hou = headless_runner.hou
            headless_runner.hou = fake_hou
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

            self.assertEqual(result, 0)
            # Toggled to force a recook, then put back the way it was found.
            self.assertEqual(blendshapes.bypass_values, [False, True])
            self.assertTrue(blendshapes.isBypassed())


if __name__ == "__main__":
    unittest.main()
