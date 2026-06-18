# Maya Alembic Exporter Configuration
# Repository-safe default configuration

# Directories
SOURCE_DIRECTORY = r""
OUTPUT_DIRECTORY = r""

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
    "Sidekick": {
        "objects": [
        ],
        "detection_patterns": [
            "Sidekick:*",
            "*Sidekick*",
        ]
    },
    "Museum Guard": {
        "objects": [
            "MuseumGuard_Rig_FN:MuseumGuard_vest",
            "MuseumGuard_Rig_FN:MuseumGuard_suit",
            "MuseumGuard_Rig_FN:MuseumGuard_coat_button",
            "MuseumGuard_Rig_FN:MuseumGuard_Bow_tie",
            "MuseumGuard_Rig_FN:MuseumGuard_Shirt",
            "MuseumGuard_Rig_FN:Body_Geo",
            "MuseumGuard_Rig_FN:MuseumGuard_Pants3",
            "MuseumGuard_Rig_FN:MuseumGuard_socks",
            "MuseumGuard_Rig_FN:MuseumGuard_shoe",
            "MuseumGuard_Rig_FN:MuseumGuard_Vest_button",
        ],
        "detection_patterns": [
        ]
    },
    "Blake": {
        "objects": [
            "Blake_Rig_FN:Blake_Boot",
            "Blake_Rig_FN:Blake_Pants",
            "Blake_Rig_FN:Blake_coat",
            "Blake_Rig_FN:Blake_Buttom",
            "Blake_Rig_FN:Blake_shirt",
            "Blake_Rig_FN:Blake_Tie",
            "Blake_Rig_FN:Body_Geo",
        ],
        "detection_patterns": [
        ]
    },
    "Elder": {
        "objects": [
            "Elder_Rig_FN:Elder_Pants1",
            "Elder_Rig_FN:Elder_Men_s_coat",
            "Elder_Rig_FN:Body_Geo",
            "Elder_Rig_FN:Elder_men_shirt",
            "Elder_Rig_FN:Elder_polySurface10",
            "Elder_Rig_FN:Elder_belt",
            "Elder_Rig_FN:Elder_buckle",
            "Elder_Rig_FN:Elder_Shirt_s_button",
            "Elder_Rig_FN:Elder_Bow_tie",
            "Elder_Rig_FN:Elder_polySurface21",
            "Elder_Rig_FN:Elder_socks",
            "Elder_Rig_FN:Elder_polySurface20",
        ],
        "detection_patterns": [
        ]
    },
    "Detective_Suit": {
        "objects": [
            "Detective_Rig_FN:Shoes_Low",
            "Detective_Rig_FN:Pants_Low",
            "Detective_Rig_FN:Body_Geo",
            "Detective_Rig_FN:Jacket_Low",
            "Detective_Rig_FN:Jacket_Buttons_Low",
            "Detective_Rig_FN:Jacket_Pockets_Low",
            "Detective_Rig_FN:Tie_Low",
            "Detective_Rig_FN:Shirt_Low",
            "Detective_Rig_FN:Hat_Low",
        ],
        "detection_patterns": [
        ]
    },
    "Soheil": {
        "objects": [
            "Soheil_Rig_FN:Coat01_low",
            "Soheil_Rig_FN:Shirt01_low",
            "Soheil_Rig_FN:Body_Geo",
            "Soheil_Rig_FN:Soheil_Mustache",
            "Soheil_Rig_FN:Button02_low",
            "Soheil_Rig_FN:trousers01_low",
        ],
        "detection_patterns": [
        ]
    },
    "MinisterSecretary": {
        "objects": [
            "MinisterSecretary_Rig_FN:MinisterSecretary_College_shoes",
            "MinisterSecretary_Rig_FN:Body_Geo",
            "MinisterSecretary_Rig_FN:MinisterSecretary_suit",
            "MinisterSecretary_Rig_FN:MinisterSecretary_bow_tie",
            "MinisterSecretary_Rig_FN:MinisterSecretary_Shirt",
            "MinisterSecretary_Rig_FN:MinisterSecretary_Pants",
            "MinisterSecretary_Rig_FN:MinisterSecretary_Button04",
        ],
        "detection_patterns": [
        ]
    },
    "Chef_Chef": {
        "objects": [
            "Chef_Rig_FN:Shirt_low",
            "Chef_Rig_FN:Trousers_low",
            "Chef_Rig_FN:Body_Geo",
            "Chef_Rig_FN:Belt_low",
            "Chef_Rig_FN:Button_low",
            "Chef_Rig_FN:shoes_low1",
        ],
        "detection_patterns": [
        ]
    },
    "Rookie": {
        "objects": [
            "Rookie_Rig_FN:Rookie_Shoes_Low",
            "Rookie_Rig_FN:Rookie_Pants_Low",
            "Rookie_Rig_FN:Rookie_LabCoat_Low",
            "Rookie_Rig_FN:Rookie_Shirt_Low",
            "Rookie_Rig_FN:Rookie_Belt_Low",
            "Rookie_Rig_FN:Body_Geo",
        ],
        "detection_patterns": [
        ]
    },
    "Inspector_Suit": {
        "objects": [
            "Inspector_Rig_FN:Shifer_Shoes",
            "Inspector_Rig_FN:Pants_Low",
            "Inspector_Rig_FN:Jacket_Low",
            "Inspector_Rig_FN:Belt_Low",
            "Inspector_Rig_FN:Belt_Buckle_Low",
            "Inspector_Rig_FN:Suit_Button_Low",
            "Inspector_Rig_FN:Vest_Low",
            "Inspector_Rig_FN:Vest_Buttons_Low",
            "Inspector_Rig_FN:Body_Geo",
            "Inspector_Rig_FN:Shirt_ss",
            "Inspector_Rig_FN:Tie_Low",
        ],
        "detection_patterns": [
        ]
    },
    "Inspector_Detective": {
        "objects": [
            "Inspector_Rig_FN1:TrenchCoat_Low",
            "Inspector_Rig_FN1:Leather_Belt_Low",
            "Inspector_Rig_FN1:Body_Geo",
            "Inspector_Rig_FN1:Jeans_Low",
            "Inspector_Rig_FN1:ShoeUpper_Low",
            "Inspector_Rig_FN1:Shirt_Fit",
            "Inspector_Rig_FN1:ShoeSole_Low",
            "PolaroidCamera_Rig_FN:Camera_geo",
            "PolaroidCamera_Rig_FN:Wire_geo",
        ],
        "detection_patterns": [
        ]
    },
    "Chef_Detective": {
        "objects": [
            "Chef_Rig_FN:shoes_low",
            "Chef_Rig_FN:Trousers01_high",
            "Chef_Rig_FN:Belt03_low",
            "Chef_Rig_FN:Belt05_low",
            "Chef_Rig_FN:Coat02_low",
            "Chef_Rig_FN:Body_Geo",
            "Chef_Rig_FN:Dress06_low",
            "Chef_Rig_FN:Button01_low",
            "Chef_Rig_FN:Belt04_low",
        ],
        "detection_patterns": [
        ]
    },
    "Chef_Robe": {
        "objects": [
            "Chef_Rig_FN:Body_Geo",
            "Chef_Rig_FN:MainSuit_LP",
            "Chef_Rig_FN:FabricBelt_LP",
        ],
        "detection_patterns": [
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
SPECIFIC_OBJECTS = CHARACTER_DEFINITIONS.get(SELECTED_CHARACTER, {}).get("objects", [
    "Rival_With_Bag_Rig_FN:Pants",
    "Rival_With_Bag_Rig_FN:Rival_Shirt2",
    "Rival_With_Bag_Rig_FN:Rival_Vest",
    "Rival_With_Bag_Rig_FN:bodyKif_geo",
    "Rival_With_Bag_Rig_FN:band_geo",
    "Rival_With_Bag_Rig_FN:Body_Geo",
    "Rival_With_Bag_Rig_FN:Rival_Shoes",
])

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

