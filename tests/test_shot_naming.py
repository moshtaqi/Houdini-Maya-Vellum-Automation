"""The shot and sequence tokens read out of a scene's name.

A wrong shot number is silent: the cache exports, passes every integrity check,
and then pairs the shot with another shot's camera. A sequence hit exactly that --
``sq07_sh01_v06_Tpose.mb`` matched no pattern, so all eight shots called
themselves Shot01 -- so the parsing is pinned here against the real names from
every sequence the pipeline has run.
"""

import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO = Path(__file__).resolve().parent.parent


def load_exporter():
    """Import the exporter with Maya stubbed out.

    The module is written for mayapy and exits if ``maya.cmds`` is missing, so
    the stubs stand in for it. Its import-time Maya calls are all wrapped in
    try/except and fall through harmlessly against mocks; the printing they do
    is swallowed.
    """
    stubs = {name: MagicMock() for name in
             ("maya", "maya.cmds", "maya.mel", "maya.standalone", "maya.utils")}
    saved = {name: sys.modules.get(name) for name in stubs}
    sys.modules.update(stubs)
    try:
        spec = importlib.util.spec_from_file_location(
            "_exporter_under_test", REPO / "maya" / "maya_alembic_exporter.py")
        module = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(io.StringIO()):
            spec.loader.exec_module(module)
        return module
    finally:
        for name, previous in saved.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous


exporter = load_exporter()


class ShotTokenTests(unittest.TestCase):

    def token(self, *names):
        return exporter.find_token(exporter.SHOT_PATTERNS, *names)

    def test_spelled_out_shot(self):
        """SQ12 and SQ26 name the shot in full."""
        self.assertEqual(self.token("SQ 12_Shot07_14"), "07")
        self.assertEqual(self.token("SQ26_Shot03_v12"), "03")

    def test_abbreviated_shot(self):
        """Short names abbreviate it -- the case that was silently defaulting to 01."""
        self.assertEqual(self.token("sq07_sh01_v06_Tpose"), "01")
        self.assertEqual(self.token("sq07_sh08_v03_Tpose"), "08")

    def test_filename_wins_over_folder(self):
        """A folder is the backstop, never an override."""
        self.assertEqual(self.token("SQ12_Shot07_14", "shot09"), "07")

    def test_folder_used_when_filename_has_none(self):
        self.assertEqual(self.token("scene_v03", "shot04"), "04")

    def test_no_shot_anywhere(self):
        self.assertIsNone(self.token("untitled", "Maya"))

    def test_sequence_token(self):
        find = exporter.find_token
        patterns = exporter.SEQUENCE_PATTERNS
        self.assertEqual(find(patterns, "sq07_sh01_v06_Tpose"), "07")
        self.assertEqual(find(patterns, "SQ 12_Shot07_14"), "12")
        self.assertEqual(find(patterns, "SQ49a_Shot01"), "49a")
        self.assertEqual(find(patterns, "scene_v01", "SQ26 Sim"), "26")

    def test_every_abbreviated_scene_gets_its_own_number(self):
        """The defect in one assertion: eight scenes, eight distinct shots."""
        names = ["sq07_sh0%d_v0%d_Tpose" % (n, n) for n in range(1, 9)]
        numbers = [self.token(name) for name in names]
        self.assertEqual(
            numbers, ["01", "02", "03", "04", "05", "06", "07", "08"])
        self.assertEqual(len(set(numbers)), 8)


if __name__ == "__main__":
    unittest.main()
