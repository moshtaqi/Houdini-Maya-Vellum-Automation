"""The guard that stops an incomplete character reaching an Alembic.

The cast varies between shots. Asked for a character who is not in the shot,
an exporter without this guard warns about the missing meshes, exports
whatever else resolved -- a prop on its own reference, say, which is present
regardless -- and writes a correctly named cache well above any size
threshold. Nothing downstream can tell.

So the guard is exercised here in both directions: it must refuse the two ways
a definition can come apart, and it must stay out of the way when the character
is wholly present.
"""

import contextlib
import io
import sys
import unittest
from unittest.mock import MagicMock

from test_shot_naming import exporter as exporter_module

SCENE = "C:/scenes/shot03/sq01_sh03_v05.mb"

CHARACTER = [
    "CharacterA_Rig:Shirt_Geo",
    "CharacterA_Rig:Pants_Geo",
    "Prop_Rig:Bag_Geo",
    "Prop_Rig:Strap_Geo",
]


class ExporterHarness(unittest.TestCase):
    """Stubs Maya out and runs one export, capturing its output."""

    def setUp(self):
        self.exporter = exporter_module.MayaAlembicExporter()
        self.exporter.character_definitions = {
            "CharacterA": {"objects": list(CHARACTER)},
        }
        self.exporter.name_matching_mode = "exact"
        self.exporter.require_complete_character = True

        self.cmds = MagicMock()
        self.saved_cmds = exporter_module.cmds
        self.saved_module = sys.modules.get("maya.cmds")
        # The method re-imports maya.cmds locally, so both bindings matter.
        exporter_module.cmds = self.cmds
        sys.modules["maya.cmds"] = self.cmds
        maya = sys.modules.get("maya")
        self.saved_attr = getattr(maya, "cmds", None) if maya else None
        if maya is not None:
            maya.cmds = self.cmds

    def tearDown(self):
        exporter_module.cmds = self.saved_cmds
        if self.saved_module is None:
            sys.modules.pop("maya.cmds", None)
        else:
            sys.modules["maya.cmds"] = self.saved_module
        maya = sys.modules.get("maya")
        if maya is not None and self.saved_attr is not None:
            maya.cmds = self.saved_attr

    def present(self, *names):
        """Make objExists true for exactly these names."""
        known = set(names)
        self.cmds.objExists.side_effect = lambda name: name in known

    def export(self):
        """Run the export, swallowing its progress output.

        The exporter writes check and cross marks, which a cp1252 console
        cannot encode; production sets PYTHONIOENCODING, and a StringIO takes
        anything. The captured text is returned so a test can assert on it.
        """
        self.output = io.StringIO()
        self.reached_export = False

        def past_the_guard(maya_file, end_frame, character_name=None):
            self.reached_export = True
            raise RuntimeError("stop before the Alembic write")

        if not hasattr(self, "_keep_filename"):
            self.exporter.generate_output_filename = past_the_guard
        with contextlib.redirect_stdout(self.output):
            return self.exporter.export_character_from_open_file(SCENE, "CharacterA")

    def assertRefusedByGuard(self, marker):
        """The export stopped *at the guard*, not somewhere further on.

        Returning False is not evidence: an absent character fails anyway,
        further down, for its own reasons. What distinguishes the guard is
        that it says why and stops before the export is set up at all.
        """
        self.assertIn(marker, self.output.getvalue())
        self.assertFalse(self.reached_export,
                         "guard did not stop the export before it began")


class ExportCompletenessTests(ExporterHarness):
    """The guard, in both directions."""

    def test_character_not_in_the_shot_is_refused(self):
        """Only the separately referenced prop resolves."""
        self.present("Prop_Rig:Bag_Geo", "Prop_Rig:Strap_Geo")
        self.assertFalse(self.export())
        self.assertRefusedByGuard("is incomplete in this scene")
        self.assertIn("CharacterA_Rig:Shirt_Geo", self.output.getvalue())

    def test_wholly_absent_character_is_refused(self):
        """Nothing resolves; without the guard this reached auto-detection."""
        self.present()
        self.assertFalse(self.export())
        self.assertRefusedByGuard("is not in this shot")

    def test_object_dropped_after_resolution_is_refused(self):
        """Everything exists, but resolution hands back less than it was given.

        Character scoping can discard names that point outside the
        character's own rig, such as a prop on its own namespace.
        """
        self.present(*CHARACTER)
        self.exporter.resolve_objects_with_matching = (
            lambda names, character=None: [n for n in names
                                           if not n.startswith("Prop_")])
        self.assertFalse(self.export())
        self.assertRefusedByGuard("resolved to 2 of 4 objects")
        self.assertIn("Prop_Rig:Strap_Geo", self.output.getvalue())

    def test_complete_character_is_not_refused(self):
        """The guard must not stand in the way of an ordinary export.

        Stops before the Alembic write, which needs a real Maya; reaching the
        filename is proof the guard let it through.
        """
        self.present(*CHARACTER)
        self.exporter.resolve_objects_with_matching = (
            lambda names, character=None: list(names))
        self.export()   # swallows its own exceptions and returns False
        self.assertTrue(self.reached_export,
                        "a complete character must not be refused")

    def test_guard_can_be_switched_off(self):
        self.present()
        self.exporter.require_complete_character = False
        self.exporter.resolve_objects_with_matching = (
            lambda names, character=None: [])
        # Falls through to auto-detection rather than refusing outright.
        self.exporter.auto_detect_character_hierarchy = lambda: []
        self.cmds.ls.return_value = []
        self.assertFalse(self.export())
        self.assertTrue(self.cmds.ls.called)


class PerFilePropsTests(unittest.TestCase):
    """Objects a character carries in one shot but not another.

    A prop animated on its own rig can change hands between scenes, so which
    character carries it depends on the shot. Pinning it in the character's
    definition would be wrong wherever it moved.
    """

    def setUp(self):
        self.exporter = exporter_module.MayaAlembicExporter()
        self.scene = "C:/scenes/shot05/sq01_sh05_v05.mb"
        self.exporter.file_character_props = {
            # Written with forward slashes, as the config is.
            "C:/scenes/shot05/sq01_sh05_v05.mb": {
                "CharacterA": ["Prop_Rig:Bag_Geo"],
            },
        }

    def test_props_are_found_for_that_file(self):
        self.assertEqual(
            self.exporter.props_for(self.scene, "CharacterA"),
            ["Prop_Rig:Bag_Geo"])

    def test_backslashes_still_match(self):
        """Maya hands back whatever it was given; the config uses slashes."""
        self.assertEqual(
            self.exporter.props_for(
                r"C:\scenes\shot05\sq01_sh05_v05.mb", "CharacterA"),
            ["Prop_Rig:Bag_Geo"])

    def test_another_character_in_the_same_file_gets_none(self):
        self.assertEqual(self.exporter.props_for(self.scene, "CharacterB"), [])

    def test_another_file_gets_none(self):
        """The point of the mechanism: shot05's prop is not shot03's."""
        self.assertEqual(self.exporter.props_for(SCENE, "CharacterA"), [])

    def test_no_props_configured_is_harmless(self):
        self.exporter.file_character_props = {}
        self.assertEqual(self.exporter.props_for(self.scene, "CharacterA"), [])


class PropsAreGuardedTests(ExporterHarness):
    """A prop is part of the character, so the guard must cover it too.

    Inherits the completeness harness: same stubs, same export helper. If a
    named prop is absent from the shot, that has to fail as loudly as a
    missing garment rather than shipping a cache without it.
    """

    def setUp(self):
        ExporterHarness.setUp(self)
        self.exporter.character_definitions = {
            "CharacterA": {"objects": ["CharacterA_Rig:Shirt_Geo"]},
        }
        self.exporter.file_character_props = {
            SCENE: {"CharacterA": ["Prop_Rig:Bag_Geo"]},
        }

    def test_a_missing_prop_fails_the_shot(self):
        self.present("CharacterA_Rig:Shirt_Geo")      # prop absent
        self.assertFalse(self.export())
        self.assertRefusedByGuard("is incomplete in this scene")
        self.assertIn("Prop_Rig:Bag_Geo", self.output.getvalue())

    def test_a_present_prop_is_selected(self):
        self.present("CharacterA_Rig:Shirt_Geo", "Prop_Rig:Bag_Geo")
        selected = {}
        self.exporter.resolve_objects_with_matching = (
            lambda names, character=None: selected.setdefault(
                "names", list(names)))
        self.export()
        self.assertIn("Prop_Rig:Bag_Geo", selected.get("names", []))
        self.assertTrue(self.reached_export)


if __name__ == "__main__":
    unittest.main()
