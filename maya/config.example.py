# Maya Alembic Exporter Configuration
# -*- coding: utf-8 -*-
# Repository-safe default configuration

from __future__ import unicode_literals

# Directories
SOURCE_DIRECTORY = r""
OUTPUT_DIRECTORY = r""
MAYA_PATH = r"C:\Program Files\Autodesk\Maya2020\bin"

# File Search Settings
RECURSIVE_SEARCH = True

# Frame Range
START_FRAME = -100
END_FRAME = 100

# Timeline Detection Settings
USE_TIMELINE_RANGE = True
OVERRIDE_START_FRAME = True
OVERRIDE_END_FRAME = False

# Naming Configuration
CHARACTER_NAME = ""

# Character Definitions
# =====================
# One entry per character: the meshes an export selects, and the patterns
# that recognise the character's rig in a scene. The key is the handoff name:
# the Alembic is written as <SEQ>_<Shot>_<Key>_<EndFrame>F.abc and Houdini
# looks for Templates/<Key>.hip. Copy an entry per character and edit it to
# match your rigs; nothing in the tool assumes these names.
#
# Use exact node names (namespace included) with NAME_MATCHING_MODE "exact".
# A full DAG path ("Rig:Grp|Rig:Shirt") disambiguates a name that appears
# twice in one rig. With "exact" and a complete definition required, a shot
# where any listed mesh is missing fails instead of exporting a partial cache.
CHARACTER_DEFINITIONS = {
    "CharacterA": {
        "objects": [
            "CharacterA_Rig:Body_Geo",
            "CharacterA_Rig:Shirt_Geo",
            "CharacterA_Rig:Pants_Geo",
            "CharacterA_Rig:Shoes_Geo",
        ],
        "detection_patterns": [
            "CharacterA_Rig:*",
        ]
    },
    "CharacterB": {
        "objects": [
            "CharacterB_Rig:Body_Geo",
            "CharacterB_Rig:Dress_Geo",
        ],
        "detection_patterns": [
            "CharacterB_Rig:*",
        ]
    },
}

# Per-file props (optional)
# =========================
# Extra objects a character carries in one particular scene, for props whose
# owner changes from shot to shot. {maya_file: {character: [objects]}}
# FILE_CHARACTER_PROPS = {
#     "D:/Production/SQ01/Maya/SQ01_Shot04.mb": {
#         "CharacterA": ["Prop_Rig:Bag_Geo"],
#     },
# }

# Selected Character (which character to export)
SELECTED_CHARACTER = "Not Selected"

# Per-File Character Mapping
# ==========================
# Maps each Maya file to its selected character for export
FILE_CHARACTER_MAPPING = {}

# File Patterns
MAYA_FILE_EXTENSIONS = ["*.ma", "*.mb"]

# Character Detection Patterns
CHARACTER_ROOT_PATTERNS = [
    "*Character*",
    "*character*",
    "*Rig*",
    "*rig*"
]

# Specific Objects to Export (legacy - now uses CHARACTER_DEFINITIONS)
# This will be automatically set based on SELECTED_CHARACTER
SPECIFIC_OBJECTS = CHARACTER_DEFINITIONS.get(SELECTED_CHARACTER, {}).get("objects", [])

# Auto-detection Settings
AUTO_DETECT_CHARACTERS = True
INCLUDE_HIERARCHY = True
EXPORT_SELECTED_ONLY = False

# Alembic Export Settings
ALEMBIC_SETTINGS = {
    "dataFormat": "hdf",
    "writeVisibility": True,
    "writeUVs": True,
    "writeColorSets": True,
    "writeFaceSets": True,
    "wholeFrameGeo": True,
    "worldSpace": True,
    "step": 1
}

# Name Matching
NAME_MATCHING_MODE = "exact"
FUZZY_MATCH_THRESHOLD = 0.4

# Cross-character Search
# If True, name matching is allowed to select nodes outside the selected character's hierarchy.
# If False (default), matches are scoped to the character to avoid cross-character leakage.
CROSS_CHARACTER_SEARCH = True
