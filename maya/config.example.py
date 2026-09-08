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

# Multiple Character Definitions
# ==============================
# Define different characters and their specific objects
CHARACTER_DEFINITIONS = {
    # --- Soccer sequence ---------------------------------------------------
    # Object lists mirror the selection shelf buttons in
    # maya/2020/prefs/shelves/shelf_Custom.mel, in the same order, so an
    # export selects exactly what clicking the shelf button selects.
    # Note that the rig namespaces do not match these character names
    # (Hero_Rig_FN -> HeroSoccer, SoccerPlayer02_Rig_FN -> Player02),
    # which is why each entry carries an explicit detection pattern.
    "HeroSoccer": {
        "objects": [
            "Hero_Rig_FN:Shirt_Low",
            "Hero_Rig_FN:Shorts_Low",
            "Hero_Rig_FN:ArmBand_Low",
            "Hero_Rig_FN:Sticky_Main_Bl",
            "Hero_Rig_FN:Socks_Low",
            "Hero_Rig_FN:Shoes_Low",
        ],
        "detection_patterns": [
            "Hero_Rig_FN:*",
        ]
    },
    "SidekickSoccer": {
        "objects": [
            "Sidekick_Rig_FN:Socks",
            "Sidekick_Rig_FN:Body_Geo",
            "Sidekick_Rig_FN:Shorts",
            "Sidekick_Rig_FN:Shirt1",
            "Sidekick_Rig_FN:Shoes",
        ],
        "detection_patterns": [
            "Sidekick_Rig_FN:*",
        ]
    },
    "StrikerSoccer": {
        "objects": [
            "Striker_Rig_FN:Shirt",
            "Striker_Rig_FN:Shorts",
            "Striker_Rig_FN:Body_Geo",
            "Striker_Rig_FN:Sleeves_Low",
            "Striker_Rig_FN:Necklace_Low",
            "Striker_Rig_FN:Shoes",
            "Striker_Rig_FN:Socks_Low",
        ],
        "detection_patterns": [
            "Striker_Rig_FN:*",
        ]
    },
    "WingerSoccer": {
        "objects": [
            "Winger_Rig_FN:Shorts_Low",
            "Winger_Rig_FN:Shirt_Low",
            "Winger_Rig_FN:Sleeves_Low",
            "Winger_Rig_FN:Socks_Low",
            "Winger_Rig_FN:Shoes_Low",
            "Winger_Rig_FN:Body_Geo",
        ],
        "detection_patterns": [
            "Winger_Rig_FN:*",
        ]
    },
    "CaptainSoccer": {
        "objects": [
            # Full DAG path: "Shirt" is ambiguous inside this rig, so the
            # shelf disambiguates it through Clothes_Grp. objExists() accepts
            # the path as-is; keep NAME_MATCHING_MODE on "exact" for Captain or
            # a looser mode may resolve the wrong Shirt.
            "Captain_Rig_FN:Clothes_Grp|Captain_Rig_FN:Shirt",
            "Captain_Rig_FN:Shorts_Low",
            "Captain_Rig_FN:Body_Geo",
            "Captain_Rig_FN:Socks_Low",
            "Captain_Rig_FN:Shoes_Low",
        ],
        "detection_patterns": [
            "Captain_Rig_FN:*",
        ]
    },
    "Player02": {
        "objects": [
            "SoccerPlayer02_Rig_FN:Body_Geo",
            "SoccerPlayer02_Rig_FN:Socks",
            "SoccerPlayer02_Rig_FN:Shorts",
            "SoccerPlayer02_Rig_FN:Shirt",
            "SoccerPlayer02_Rig_FN:Shoes",
        ],
        "detection_patterns": [
            "SoccerPlayer02_Rig_FN:*",
        ]
    },
    "Player01": {
        "objects": [
            "SoccerPlayer01_Rig_FN:Shorts_Low",
            "SoccerPlayer01_Rig_FN:Body_Geo",
            "SoccerPlayer01_Rig_FN:Shirt_Low",
            "SoccerPlayer01_Rig_FN:Socks_Low",
            "SoccerPlayer01_Rig_FN:Shoes_Low",
        ],
        "detection_patterns": [
            "SoccerPlayer01_Rig_FN:*",
        ]
    },
    "Player07": {
        "objects": [
            "SoccerPlayer07_Rig_FN:Shoes",
            "SoccerPlayer07_Rig_FN:Socks_Low",
            "SoccerPlayer07_Rig_FN:Body_Geo",
            "SoccerPlayer07_Rig_FN:Shorts",
            "SoccerPlayer07_Rig_FN:Shirt",
        ],
        "detection_patterns": [
            "SoccerPlayer07_Rig_FN:*",
        ]
    },
    "Player08": {
        "objects": [
            "SoccerPlayer08_Rig_FN:Shirt_Low",
            "SoccerPlayer08_Rig_FN:Shorts_Low",
            "SoccerPlayer08_Rig_FN:Body_Geo",
            # This rig names its socks and shoes _Geo rather than _Low.
            "SoccerPlayer08_Rig_FN:Sh_Geo",
            "SoccerPlayer08_Rig_FN:Shoes_Geo",
        ],
        "detection_patterns": [
            "SoccerPlayer08_Rig_FN:*",
        ]
    },
}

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
    "*:Sidekick_*",
    "*Sidekick*", 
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
