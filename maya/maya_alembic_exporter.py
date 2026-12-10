# -*- coding: utf-8 -*-
"""
Maya Alembic Exporter Script
============================

This script exports character animation from Maya files as Alembic (.abc) files.
It can process multiple Maya files and export selected objects or entire hierarchies.

Requirements:
- Maya 2018 or later (with Alembic plugin)
- Python 2.7 or 3.x (depending on Maya version)

Usage:
    python maya_alembic_exporter.py

Author: GitHub Copilot Assistant
Date: August 2025
"""

from __future__ import print_function, unicode_literals

import os
import re
import sys
import glob
from datetime import datetime
from difflib import SequenceMatcher

# Ensure console encoding can handle Unicode (Windows may default to cp1252)
try:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

# Try to import Maya modules with better error handling
try:
    import maya.cmds as cmds
    import maya.mel as mel
    print("✓ Maya modules imported successfully")
    
    # Initialize Maya standalone mode
    try:
        import maya.standalone
        maya.standalone.initialize(name='python')
        print("✓ Maya standalone mode initialized")
        
        # Set Maya preferences to allow Python built-in functions automatically
        try:
            # Set security preferences to allow Python functions
            cmds.optionVar(intValue=('securityDebuggingPrompt', 0))
            cmds.optionVar(intValue=('securityAllowPythonCalls', 1))
            print("✓ Maya security settings configured to allow Python functions")
        except Exception as security_error:
            print("⚠ Could not set security preferences: {}".format(security_error))
            
    except Exception as standalone_error:
        print("⚠ Maya standalone initialization warning: {}".format(standalone_error))
        # Try alternative initialization
        try:
            import maya.utils
            print("✓ Maya utils loaded")
        except:
            pass
    
    # Test basic Maya functionality after initialization
    try:
        maya_version = cmds.about(version=True)
        print("✓ Maya version: {}".format(maya_version))
        print("✓ Available Maya commands: file={}, ls={}, AbcExport={}".format(hasattr(cmds, 'file'), hasattr(cmds, 'ls'), hasattr(cmds, 'AbcExport')))
        
        # Test MEL functionality
        try:
            mel.eval('print "MEL is working"')
            print("✓ MEL functionality confirmed")
        except Exception as mel_test_error:
            print("⚠ MEL test failed: {}".format(mel_test_error))
            
    except Exception as test_error:
        print("⚠ Maya command test failed: {}".format(test_error))
        
except ImportError as import_error:
    print("✗ Failed to import Maya modules: {}".format(import_error))
    print("Make sure you're running this script with Maya Python (mayapy.exe)")
    sys.exit(1)


# Smallest plausible Alembic archive. An empty or header-only file lands
# well below this; any cache carrying real geometry lands well above it.
MIN_VALID_ABC_BYTES = 4096

# Shot and Sequence Naming
# ========================
# Scenes are named inconsistently between sequences -- "SQ 12_Shot07_14.mb"
# spells the shot out, "sq25_sh01_v06_Tpose.mb" abbreviates it -- while the
# folder holding the scene ("shot01") has been reliable in every sequence so
# far. So the filename is read first and the folder is the backstop.
SHOT_PATTERNS = [
    r'[Ss]hot[\s_-]?(\d+)',      # Shot07, shot_07, Shot 07
    r'(?:^|[_\s-])[Ss]h(\d+)',   # sq25_sh01
]

SEQUENCE_PATTERNS = [
    r'(?:SQ|Sq|sq)[_\s-]?(\d+[A-Za-z]?)',   # SQ49a, SQ 12, sq25
]


def find_token(patterns, *names):
    """First capture of any pattern across ``names``, tried in order.

    Each name is tried against every pattern before moving on, so a filename
    that carries the token always wins over the folder that contains it.
    """
    for name in names:
        if not name:
            continue
        for pattern in patterns:
            match = re.search(pattern, name)
            if match:
                return match.group(1)
    return None


class MayaAlembicExporter:
    """
    A class to handle exporting Maya character animations to Alembic format.
    """
    
    def __init__(self):
        """Initialize the exporter with default settings."""
        self.source_directory = ""
        self.output_directory = ""
        self.frame_range = (1, 100)  # Default frame range
        self.objects_to_export = []
        self.file_pattern = "*.ma"  # Default to Maya ASCII files
        
        # Timeline detection settings
        self.use_timeline_range = True  # Detect timeline from each file
        self.override_start_frame = False  # Override detected start frame with configured value
        self.override_end_frame = False  # Override detected end frame with configured value
        
        # Character management
        self.file_character_mapping = {}  # Maps file paths to character names
        # Maps a file path to {character: [extra objects]}, for props whose
        # owner changes from shot to shot.
        self.file_character_props = {}
        self.character_definitions = {}  # Character definitions with objects
        self.character_name = "Character"  # Default character name
        
        # Alembic export settings
        self.alembic_settings = {
            'dataFormat': 'hdf',  # 'hdf' or 'ogawa'
            'step': 1.0,  # Frame step
            'writeVisibility': True,
            'writeUVs': True,
            'writeColorSets': True,
            'writeFaceSets': True,
            'wholeFrameGeo': True,
            'worldSpace': True,
            'stripNamespaces': False,
        }

        # Name matching settings
        # Modes: 'exact' (only cmds.objExists), 'normalized' (strip namespace/underscores/digits, lowercase), 'fuzzy' (normalized + similarity)
        self.name_matching_mode = 'exact'
        self.fuzzy_threshold = 0.8  # 0..1 similarity for fuzzy mode
        # Cache for scene name index (normalized -> set(real names)) built per open file
        self._scene_name_index = None
        # Restrict matching results to the selected character's hierarchy
        self.scope_match_to_character = True
        # Refuse to export a character the scene only partly contains.
        self.require_complete_character = True

    # -----------------------------
    # Progress reporting helper
    # -----------------------------
    def print_progress(self, maya_file, character_name, percent):
        """Emit a structured progress line for GUI parsing.

        Format: PROGRESS: FILE=<basename> | CHAR=<name> | PCT=<0-100>
        """
        try:
            base = os.path.basename(maya_file) if maya_file else ""
            pct = int(max(0, min(100, int(percent))))
            char = character_name or ""
            print("PROGRESS: FILE={} | CHAR={} | PCT={}".format(base, char, pct))
        except Exception:
            pass

    # -----------------------------
    # Name normalization and matching helpers
    # -----------------------------
    def normalize_object_name(self, name):
        """
        Normalize a Maya DAG path or node name to a canonical token for matching.
        Examples:
          'Sidekick_With_Bag_Rig_FN3:Sidekick_Vest2' -> 'sidekickvest'
          '|grp|mesh_GEO|pCube1Shape' -> 'pcubeshape' (we generally match transforms, but safe)
        """
        try:
            if not name:
                return ''
            # Keep last path component if DAG path
            base = name.split('|')[-1]
            # Drop namespace prefix if any
            base = base.split(':')[-1]
            # Lowercase
            base = base.lower()
            # Remove non-letters to get stable core name
            # This strips digits, underscores, spaces, and punctuation
            import re
            base = re.sub(r'[^a-z]+', '', base)
            return base
        except Exception:
            return str(name).lower()

    def build_scene_name_index(self):
        """Scan scene transform nodes once and build an index of normalized -> set of actual node names."""
        try:
            names = set()
            try:
                # Collect all transform nodes (we export transforms that carry meshes)
                names.update(cmds.ls(type='transform') or [])
                # Also include shapes, in case definitions reference shapes
                names.update(cmds.ls(type='mesh') or [])
            except Exception:
                # Fallback to listing all nodes
                names.update(cmds.ls() or [])

            index = {}
            for n in names:
                token = self.normalize_object_name(n)
                if not token:
                    continue
                index.setdefault(token, set()).add(n)
            self._scene_name_index = index
            return index
        except Exception as e:
            print("⚠ Failed building scene name index: {}".format(e))
            self._scene_name_index = {}
            return self._scene_name_index

    def _ensure_scene_index(self):
        if self._scene_name_index is None:
            return self.build_scene_name_index()
        return self._scene_name_index

    def _best_fuzzy_match(self, target_token):
        """Return the best matching real names for a normalized token using fuzzy similarity."""
        index = self._ensure_scene_index()
        best_score = 0.0
        best_token = None
        for token in index.keys():
            score = SequenceMatcher(None, target_token, token).ratio()
            if score > best_score:
                best_score = score
                best_token = token
        if best_token is not None and best_score >= float(self.fuzzy_threshold):
            return list(index.get(best_token, [])), best_score
        return [], best_score

    def get_character_scope_roots(self, character_name):
        """Find probable root transforms for a character to scope matches under."""
        roots = set()
        try:
            # From character definitions patterns
            patterns = []
            if character_name and character_name in self.character_definitions:
                patterns = self.character_definitions[character_name].get('detection_patterns', []) or \
                           self.character_definitions[character_name].get('patterns', []) or []
            # Always include a simple pattern with the character name
            if character_name:
                patterns += ["*{}*".format(character_name), "*:{}*".format(character_name)]
            for pat in patterns:
                try:
                    for n in cmds.ls(pat, type='transform') or []:
                        roots.add(n)
                except Exception:
                    continue
            # Promote to top-level roots (no parent within roots)
            top = set()
            roots_list = list(roots)
            roots_long = {r: (cmds.ls(r, long=True) or [r])[0] for r in roots_list}
            for r, long_r in roots_long.items():
                parent = cmds.listRelatives(r, parent=True)
                if not parent:
                    top.add(r)
            return list(top) or roots_list
        except Exception:
            return list(roots)

    def _is_candidate_in_character_scope(self, candidate_name, character_name, scope_roots):
        try:
            long_name = (cmds.ls(candidate_name, long=True) or [candidate_name])[0]
        except Exception:
            long_name = candidate_name
        long_lower = long_name.lower()
        # If we have explicit roots, ensure candidate is under one
        if scope_roots:
            try:
                root_longs = [(cmds.ls(r, long=True) or [r])[0] for r in scope_roots]
            except Exception:
                root_longs = scope_roots
            for root in root_longs:
                if long_name == root or long_name.startswith(root + "|"):
                    return True
            return False
        # Fallback: substring of character token in normalized candidate to avoid cross-character bleed
        if character_name:
            token = self.normalize_object_name(character_name)
            cand_token = self.normalize_object_name(long_name)
            return token and token in cand_token
        return True

    def props_for(self, maya_file, character_name):
        """Extra objects this character wears in this particular file.

        Paths are normalised both sides, because the mapping is written with
        forward slashes and Maya hands back whatever the caller passed in.
        """
        if not self.file_character_props or not character_name:
            return []
        wanted = os.path.normpath(maya_file).lower()
        for file_path, characters in self.file_character_props.items():
            if os.path.normpath(file_path).lower() == wanted:
                return list(characters.get(character_name, []))
        return []

    def resolve_objects_with_matching(self, wanted_names, character_name=None):
        """
        Given a list of wanted object names (possibly with namespaces),
        resolve them to objects present in the scene according to the configured matching mode.
        Returns a list of actual scene node names (deduplicated).
        """
        if not wanted_names:
            return []

        resolved = []
        missing = []

        for obj in wanted_names:
            try:
                if cmds.objExists(obj):
                    resolved.append(obj)
                else:
                    missing.append(obj)
            except Exception:
                missing.append(obj)

        if self.name_matching_mode == 'exact':
            if missing:
                for m in missing:
                    print("    ⚠ Missing (exact): {}".format(m))
            # Deliberately not scoped to the character's hierarchy. The scope
            # keeps normalized and fuzzy matching from wandering into a
            # neighbouring rig, which matters when a name is being guessed at.
            # An exact name is not a guess -- it was transcribed from a shelf
            # button and names one node -- and some of what a character wears
            # lives outside their own rig. The medals are referenced separately
            # as Medal_Type02_Rig_FN*, so scoping Hero to Hero_Rig_FN threw
            # away the two objects the shelf had just added.
            return list(dict.fromkeys(resolved))

        # Build index once if we need normalized/fuzzy
        index = self._ensure_scene_index()

        # Normalized matching
        if self.name_matching_mode in ('normalized', 'fuzzy'):
            for m in missing:
                target_token = self.normalize_object_name(m)
                # First try direct normalized hit
                candidates = list(index.get(target_token, []))
                if candidates:
                    print("    ✓ Normalized match for '{}' -> {}".format(m, candidates))
                    resolved.extend(candidates)
                    continue
                # If fuzzy mode, try similarity
                if self.name_matching_mode == 'fuzzy':
                    cand, score = self._best_fuzzy_match(target_token)
                    if cand:
                        print("    ✓ Fuzzy match for '{}' (score {:.2f}) -> {}".format(m, score, cand))
                        resolved.extend(cand)
                    else:
                        print("    ⚠ No fuzzy match above threshold for '{}' (best {:.2f})".format(m, score))
                else:
                    print("    ⚠ No normalized match for '{}'".format(m))

        # Map any shapes to their transform parents and ensure transforms
        transformed = []
        for n in resolved:
            try:
                if cmds.objectType(n, isType='transform'):
                    transformed.append(n)
                    continue
            except Exception:
                pass
            # Try to get transform parent if n is a shape
            try:
                parents = cmds.listRelatives(n, parent=True, type='transform') or []
                if parents:
                    transformed.append(parents[0])
                else:
                    transformed.append(n)
            except Exception:
                transformed.append(n)

        # Apply scoping if requested
        if self.scope_match_to_character and character_name:
            scope_roots = self.get_character_scope_roots(character_name)
            transformed = [n for n in transformed if self._is_candidate_in_character_scope(n, character_name, scope_roots)]
        # Deduplicate while preserving order
        dedup = list(dict.fromkeys(transformed))
        return dedup
    
    def load_alembic_plugin(self):
        """Load the Alembic plugin if not already loaded."""
        try:
            # Try different methods to load Alembic plugins
            plugins_to_load = ['AbcExport', 'AbcImport']
            
            for plugin in plugins_to_load:
                try:
                    # Try to load plugin directly without checking if loaded
                    cmds.loadPlugin(plugin, quiet=True)
                    print("✓ {} plugin loaded successfully".format(plugin))
                except:
                    # Plugin might already be loaded or not available
                    pass
            
            # Test if we can access the AbcExport command
            try:
                # This will fail if plugin is not properly loaded
                help(cmds.AbcExport)
                print("✓ Alembic export functionality available")
                return True
            except:
                # Try using MEL to load plugins
                try:
                    mel.eval('loadPlugin "AbcExport"')
                    mel.eval('loadPlugin "AbcImport"')
                    print("✓ Alembic plugins loaded via MEL")
                    return True
                except:
                    print("⚠ Alembic plugin may not be available, but continuing...")
                    return True  # Continue anyway, let export fail gracefully
                    
        except Exception as e:
            print("⚠ Plugin loading issue: {}".format(e))
            print("Continuing anyway - export will attempt to work...")
            return True  # Don't fail here, let the export attempt
    
    def set_directories(self, source_dir, output_dir):
        """
        Set source and output directories.
        
        Args:
            source_dir (str): Directory containing Maya files
            output_dir (str): Directory to save Alembic files
        """
        self.source_directory = source_dir.replace('\\', '/')
        self.output_directory = output_dir.replace('\\', '/')
        
        # Create output directory if it doesn't exist
        if not os.path.exists(self.output_directory):
            os.makedirs(self.output_directory)
            print("✓ Created output directory: {}".format(self.output_directory))
    
    def set_frame_range(self, start_frame, end_frame):
        """
        Set the frame range for animation export.
        
        Args:
            start_frame (int): Starting frame
            end_frame (int): Ending frame
        """
        self.frame_range = (start_frame, end_frame)
        print("✓ Frame range set to: {} - {}".format(start_frame, end_frame))
    
    def detect_timeline_range(self):
        """
        Detect the timeline start and end frames from the current Maya scene.
        
        Returns:
            tuple: (start_frame, end_frame) or None if detection fails
        """
        try:
            # Get timeline range from Maya playback options
            min_time = cmds.playbackOptions(query=True, minTime=True)
            max_time = cmds.playbackOptions(query=True, maxTime=True)
            
            # Also check animation start/end time which might be different
            anim_start = cmds.playbackOptions(query=True, animationStartTime=True)
            anim_end = cmds.playbackOptions(query=True, animationEndTime=True)
            
            # Use the wider range if animation range is different
            start_frame = int(min(min_time, anim_start))
            end_frame = int(max(max_time, anim_end))
            
            print("✓ Detected timeline range: {} to {}".format(start_frame, end_frame))
            print("  - Playback range: {} to {}".format(int(min_time), int(max_time)))
            print("  - Animation range: {} to {}".format(int(anim_start), int(anim_end)))
            
            return (start_frame, end_frame)
            
        except Exception as e:
            print("⚠ Could not detect timeline range: {}".format(e))
            # Try alternative method using current time range
            try:
                current_start = cmds.currentTime(query=True)
                # If we can't get proper range, use default or current settings
                print("⚠ Fallback: Using default frame range")
                return None
            except:
                return None
    
    def generate_output_filename(self, maya_file, end_frame, character_name=None):
        """
        Generate output filename following the format: "Shot[number]_[character]_[endframe]F.abc"
        Preserves folder structure for nested Maya files.
        
        Args:
            maya_file (str): Path to the Maya file
            end_frame (int): End frame of the animation
            character_name (str): Character name (defaults to config.CHARACTER_NAME)
            
        Returns:
            str: Full output path preserving folder structure
        """
        try:
            # Extract base filename without extension
            base_name = os.path.splitext(os.path.basename(maya_file))[0]
            
            # Get the relative directory from source to maintain folder structure
            maya_dir = os.path.dirname(maya_file)
            relative_dir = os.path.relpath(maya_dir, self.source_directory)
            
            parent_name = os.path.basename(os.path.dirname(maya_file))

            # A wrong shot number is worse than a loud failure: it sends the
            # shot to another shot's camera and overwrites its neighbour's
            # cache. Say so rather than quietly exporting everything as 01.
            shot_number = find_token(SHOT_PATTERNS, base_name, parent_name)
            if shot_number is None:
                shot_number = "01"
                print("⚠ No shot number in '{}' or its folder '{}' - "
                      "defaulting to Shot01. Check the naming before "
                      "trusting this export.".format(base_name, parent_name))
            shot_number = shot_number.zfill(2)

            sequence = find_token(SEQUENCE_PATTERNS, base_name, parent_name,
                                  os.path.basename(self.source_directory or ""))
            sequence_prefix = "SQ{}".format(sequence) if sequence else None
            
            # Use provided character name or default from config
            if character_name is None:
                character_name = 'Character'  # Default character name
            
            # Generate filename: prefer using sequence prefix (e.g. SQ49a) if present, otherwise Shot[number]
            if sequence_prefix:
                filename = "{}_Shot{}_{}_{}F.abc".format(sequence_prefix, shot_number, character_name, end_frame)
            else:
                filename = "Shot{}_{}_{}F.abc".format(shot_number, character_name, end_frame)
            
            # Create full output path preserving folder structure
            if relative_dir == '.' or relative_dir == '':
                # File is in root directory
                output_path = os.path.join(self.output_directory, filename)
                print("✓ Generated filename: {} (root directory)".format(filename))
            else:
                # File is in subdirectory - preserve structure
                output_subdir = os.path.join(self.output_directory, relative_dir)
                output_path = os.path.join(output_subdir, filename)
                print("✓ Generated filename: {} (preserving folder structure)".format(os.path.join(relative_dir, filename)))
                
                # Ensure output subdirectory exists
                if not os.path.isdir(output_subdir):
                    os.makedirs(output_subdir)
                print("  - Created directory: {}".format(output_subdir))
            
            print("  - Shot number: {}".format(shot_number))
            print("  - Character: {}".format(character_name))
            print("  - End frame: {}".format(end_frame))
            print("  - Full output path: {}".format(output_path))
            
            return output_path
            
        except Exception as e:
            print("⚠ Error generating filename: {}".format(e))
            # Fallback to simple naming in root output directory
            base_name = os.path.splitext(os.path.basename(maya_file))[0]
            fallback_filename = "{}_{}_{}F.abc".format(base_name, character_name or 'Character', end_frame)
            return os.path.join(self.output_directory, fallback_filename)
    
    def filter_hierarchy_conflicts(self, objects):
        """
        Filter out objects that have parent-child relationships to avoid export conflicts.
        
        Args:
            objects (list): List of objects to filter
            
        Returns:
            list: Filtered list without hierarchy conflicts
        """
        if not objects:
            return objects
            
        try:
            # Create a set to track objects to remove
            objects_to_remove = set()
            
            for obj in objects:
                if not cmds.objExists(obj):
                    objects_to_remove.add(obj)
                    continue
                    
                # Check if this object is a child of any other object in the list
                for other_obj in objects:
                    if obj != other_obj and cmds.objExists(other_obj):
                        try:
                            # Check if obj is a descendant of other_obj
                            if cmds.ls(obj, long=True)[0].startswith(cmds.ls(other_obj, long=True)[0] + "|"):
                                objects_to_remove.add(obj)
                                print("⚠ Removing {} (child of {})".format(obj, other_obj))
                                break
                        except:
                            continue
            
            # Remove conflicting objects
            filtered_objects = [obj for obj in objects if obj not in objects_to_remove]
            
            # Also filter out constraint nodes and foster parents
            final_objects = []
            for obj in filtered_objects:
                try:
                    if cmds.objExists(obj):
                        # Skip constraint nodes
                        if 'constraint' in obj.lower() or 'fosterparent' in obj.lower():
                            print("⚠ Skipping constraint/foster parent: {}".format(obj))
                            continue
                        final_objects.append(obj)
                except:
                    continue
            
            print("✓ Filtered objects: {} → {}".format(len(objects), len(final_objects)))
            return final_objects
            
        except Exception as e:
            print("⚠ Error filtering hierarchy: {}".format(e))
            return objects
    
    def auto_detect_character_hierarchy(self):
        """
        Automatically detect character hierarchy based on common patterns.
        
        Returns:
            list: List of detected character root objects
        """
        # Common character root patterns
        root_patterns = [
            "*Character*",
            "*character*",
            "*Rig*",
            "*rig*"
        ]
        
        character_roots = []
        for pattern in root_patterns:
            found = cmds.ls(pattern, type='transform')
            character_roots.extend(found)
        
        # Filter to get top-level objects only
        top_level_roots = []
        for obj in character_roots:
            parent = cmds.listRelatives(obj, parent=True)
            if not parent or parent[0] not in character_roots:
                top_level_roots.append(obj)
        
        return list(set(top_level_roots))

    def find_character_objects(self, root_name=None, search_patterns=None):
        """
        Find character objects in the scene based on a root and/or name patterns.

        Args:
            root_name (str | None): Root transform to search under. If provided and exists, include it and its transform descendants.
            search_patterns (list | None): Maya ls patterns (supports wildcards). If provided, include any matching transforms.

        Returns:
            list[str]: Unique list of transforms likely containing geometry.
        """
        objects_to_export = []

        try:
            if root_name and cmds.objExists(root_name):
                # Include root and its transform descendants
                children = cmds.listRelatives(root_name, allDescendents=True, type='transform') or []
                objects_to_export.extend(children)
                objects_to_export.append(root_name)
        except Exception as e:
            print("⚠ Error traversing root '{}': {}".format(root_name, e))

        try:
            if search_patterns:
                for pattern in search_patterns:
                    try:
                        found_objects = cmds.ls(pattern, type='transform') or []
                        objects_to_export.extend(found_objects)
                    except Exception:
                        continue
        except Exception:
            pass

        # Remove duplicates and filter invalid
        objects_to_export = list(dict.fromkeys(objects_to_export))
        valid_objects = []
        for obj in objects_to_export:
            try:
                if cmds.objExists(obj):
                    valid_objects.append(obj)
            except Exception:
                continue

        print("✓ Found {} transform candidates for export".format(len(valid_objects)))
        return valid_objects
    
    def find_geometry_shapes(self, objects):
        """
        Robustly find transform nodes that have renderable mesh shapes under the specified scope.

        Strategy:
        - Build long-path roots for the provided objects (existing transforms only).
        - List all mesh shapes in scene (long path, dag=True), skip intermediate shapes.
        - Map shapes to their transform parents (handle multiple parents / instancing).
        - Keep transforms whose long path is under any provided root (or included exactly).
        - Deduplicate and return transform long names for stable -root usage.

        Args:
            objects (list[str]): Transform candidates defining the scope.

        Returns:
            list[str]: Unique transform long paths containing meshes in the scope.
        """
        try:
            # Resolve scope roots to long paths and filter to existing transforms only
            scope_roots = []
            for obj in (objects or []):
                try:
                    if not cmds.objExists(obj):
                        continue
                    # Prefer transform; if a shape is passed, get its parent transform
                    if not cmds.objectType(obj, isType='transform'):
                        parents = cmds.listRelatives(obj, parent=True, type='transform', fullPath=True) or []
                        if not parents:
                            continue
                        obj_long = parents[0]
                    else:
                        obj_long = (cmds.ls(obj, long=True) or [obj])[0]
                    scope_roots.append(obj_long)
                except Exception:
                    continue

            # If no valid roots, nothing to search
            if not scope_roots:
                print("⚠ No valid scope roots provided for geometry search")
                return []

            # Helper to check if a path is under any scope root
            def _is_under_scope(path_long):
                for root in scope_roots:
                    if path_long == root or path_long.startswith(root + "|"):
                        return True
                return False

            # List all mesh shapes once (long paths), include in-DAG only
            all_mesh_shapes = cmds.ls(type='mesh', dag=True, long=True) or []

            result_transforms = []
            seen = set()

            for shp in all_mesh_shapes:
                try:
                    # Skip intermediate objects (construction history, not renderable)
                    try:
                        if cmds.getAttr(shp + ".intermediateObject"):
                            continue
                    except Exception:
                        # If attr missing, continue
                        pass

                    # Parent transform(s)
                    parents = cmds.listRelatives(shp, parent=True, type='transform', fullPath=True) or []
                    for tr in parents:
                        if not _is_under_scope(tr):
                            continue
                        if tr not in seen:
                            seen.add(tr)
                            result_transforms.append(tr)
                except Exception:
                    continue

            print("✓ Total geometry transforms found in scope: {}".format(len(result_transforms)))
            return result_transforms
        except Exception as e:
            print("⚠ Error during geometry search: {}".format(e))
            return []
    
    def export_alembic_with_selection(self, objects, output_file, progress_cb=None):
        """
        Export specified objects to Alembic format using Maya's selection-based approach.
        This mimics the MEL workflow: select objects first, then export.
        
        Args:
            objects (list): List of objects to export
            output_file (str): Output Alembic file path
        
        Returns:
            bool: Success status
        """
        if not objects:
            print("✗ No objects specified for export")
            return False
        
        try:
            # Clear selection first
            cmds.select(clear=True)
            
            # Find actual geometry under the specified objects
            print("Searching for geometry in specified objects...")
            geometry_objects = self.find_geometry_shapes(objects)
            if progress_cb:
                try:
                    progress_cb(15)
                except Exception:
                    pass
            
            if not geometry_objects:
                print("✗ No geometry found in any of the specified objects")
                return False
            
            # Select geometry objects one by one (like the MEL script)
            valid_objects = []
            for i, obj in enumerate(geometry_objects):
                if cmds.objExists(obj):
                    if i == 0:
                        # First object: select -r (replace selection)
                        cmds.select(obj, replace=True)
                        print("✓ Selected: {}".format(obj))
                    else:
                        # Additional objects: select -tgl (toggle add to selection)
                        cmds.select(obj, add=True)
                        print("✓ Added to selection: {}".format(obj))
                    valid_objects.append(obj)
                else:
                    print("⚠ Object not found, skipping: {}".format(obj))
                # Advance selection progress up to ~30%
                if progress_cb and geometry_objects:
                    try:
                        progress_cb(15 + int((i + 1) / max(1, len(geometry_objects)) * 15))
                    except Exception:
                        pass
            
            if not valid_objects:
                print("✗ No valid geometry objects found for export")
                return False
            
            # Get frame range
            start_frame, end_frame = self.frame_range
            
            # Clean up the output file path
            output_file = output_file.replace('\\', '/')
            
            # Log a concise list of what will be exported (single-line for GUI parsing)
            try:
                print("EXPORTED_OBJECTS: {} | {}".format(len(valid_objects), ', '.join(valid_objects)))
            except Exception:
                pass

            # Method 1: Simple and reliable AbcExport with geometry
            try:
                # Check what we're actually trying to export
                print("Analyzing objects before export:")
                for obj in valid_objects:
                    try:
                        obj_type = cmds.objectType(obj)
                        shapes = cmds.listRelatives(obj, shapes=True)
                        print("  {}: type={}, shapes={}".format(obj, obj_type, shapes))
                    except:
                        print("  {}: Could not analyze".format(obj))
                
                # Build the root parameter for Alembic export
                root_param = ""
                for obj in valid_objects:
                    if cmds.objExists(obj):
                        root_param += " -root {}".format(obj)
                
                # Build simple, reliable Alembic export command
                abc_export_cmd = (
                    "-frameRange {} {} "
                    "-step 1.0 "
                    "-dataFormat hdf "
                    "-writeVisibility "
                    "-uvWrite "
                    "-writeColorSets "
                    "-writeFaceSets "
                    "-wholeFrameGeo "
                    "-worldSpace "
                    "{} "
                    "-file \"{}\"".format(start_frame, end_frame, root_param, output_file)
                )
                
                print("Exporting geometry objects: {}".format(', '.join(valid_objects)))
                print("Command: AbcExport -j \"{}\"".format(abc_export_cmd))
                if progress_cb:
                    try:
                        progress_cb(40)
                    except Exception:
                        pass
                
                # Execute the export
                try:
                    # Method 1: Direct AbcExport command
                    cmds.AbcExport(j=abc_export_cmd)
                    print("✓ AbcExport command executed")
                    if progress_cb:
                        try:
                            progress_cb(80)
                        except Exception:
                            pass
                    
                    # Wait a moment for file system to sync
                    import time
                    time.sleep(2)
                    
                except AttributeError:
                    # Method 2: Use MEL command if Python command fails
                    # The job string carries -file "path"; without escaping,
                    # that inner quote ends the argument early.
                    mel_cmd = 'AbcExport -j "{}"'.format(
                        abc_export_cmd.replace('"', '\\"'))
                    mel.eval(mel_cmd)
                    print("✓ MEL AbcExport command executed")
                    if progress_cb:
                        try:
                            progress_cb(80)
                        except Exception:
                            pass
                    
                    # Wait a moment for file system to sync
                    import time
                    time.sleep(2)
                
                # Check file multiple times to make sure it's stable
                for check_attempt in range(5):
                    if os.path.exists(output_file):
                        # Measured in bytes and divided as a float. Under Maya
                        # 2020's Python 2.7, "bytes / (1024 * 1024)" is integer
                        # division, so every cache below 1 MB measured as 0 MB
                        # and a perfectly good export was reported as failed.
                        size_bytes = os.path.getsize(output_file)
                        file_size = float(size_bytes) / (1024.0 * 1024.0)
                        print("Check {}: File size = {:.3f} MB ({} bytes)".format(
                            check_attempt + 1, file_size, size_bytes))

                        # An archive holding real geometry lands far above this
                        # floor, which only rejects an empty or header-only
                        # file. A light character over a short shot is a
                        # legitimately small cache, not a failure.
                        if size_bytes > MIN_VALID_ABC_BYTES:
                            print("✓ Export successful: {} ({:.3f} MB)".format(output_file, file_size))
                            # Emit a compact result line for GUI parsing
                            try:
                                print("RESULT: SUCCESS | FILE: {} | OBJECTS: {}".format(os.path.basename(output_file), len(valid_objects)))
                            except Exception:
                                pass
                            if progress_cb:
                                try:
                                    progress_cb(100)
                                except Exception:
                                    pass
                            return True
                        elif check_attempt < 4:  # Wait and check again
                            print("File too small, waiting and checking again...")
                            import time
                            time.sleep(1)
                            if progress_cb:
                                try:
                                    progress_cb(85 + check_attempt * 3)
                                except Exception:
                                    pass
                    else:
                        print("Check {}: File not found yet".format(check_attempt + 1))
                        if check_attempt < 4:
                            import time
                            time.sleep(1)
                            if progress_cb:
                                try:
                                    progress_cb(82 + check_attempt * 3)
                                except Exception:
                                    pass
                
                print("⚠ File is missing or too small to be a valid Alembic "
                      "archive (under {} bytes)".format(MIN_VALID_ABC_BYTES))
                
            except Exception as export_error:
                print("⚠ Simple export failed: {}".format(export_error))
                return False  # Don't try other methods if this one fails
            
            # If we get here, the export didn't work properly
            print("✗ Export failed to create proper file")
            return False
                
        except Exception as e:
            print("✗ Export failed: {}".format(e))
            return False
    
    def export_alembic_standard(self, objects, output_file):
        """
        Standard Alembic export method as fallback.
        """
        try:
            # Build the root parameter for Alembic export
            root_param = ""
            for obj in objects:
                if cmds.objExists(obj):
                    root_param += " -root {}".format(obj)
            
            if not root_param:
                print("✗ No valid objects found for export")
                return False
            
            # Build Alembic export command with supported flags only
            start_frame, end_frame = self.frame_range
            
            abc_export_cmd = (
                "-frameRange {} {} "
                "-step {} "
                "-dataFormat {} ".format(start_frame, end_frame, self.alembic_settings['step'], self.alembic_settings['dataFormat'])
            )
            
            # Add only supported flags
            if self.alembic_settings['writeVisibility']:
                abc_export_cmd += "-writeVisibility "
            if self.alembic_settings.get('writeUVs', True):  # Enable UV export by default
                abc_export_cmd += "-uvWrite "
            if self.alembic_settings['writeColorSets']:
                abc_export_cmd += "-writeColorSets "
            if self.alembic_settings['writeFaceSets']:
                abc_export_cmd += "-writeFaceSets "
            if self.alembic_settings['wholeFrameGeo']:
                abc_export_cmd += "-wholeFrameGeo "
            if self.alembic_settings['worldSpace']:
                abc_export_cmd += "-worldSpace "
            if self.alembic_settings['stripNamespaces']:
                abc_export_cmd += "-stripNamespaces "
            
            # Add root objects and output file
            abc_export_cmd += root_param
            abc_export_cmd += " -file \"{}\"".format(output_file)
            
            print("Exporting: {}".format(', '.join(objects)))
            print("Command: AbcExport -j \"{}\"".format(abc_export_cmd))
            
            # Execute the export using different methods
            try:
                # Method 1: Direct AbcExport command
                cmds.AbcExport(j=abc_export_cmd)
            except AttributeError:
                # Method 2: Use MEL command if Python command fails
                mel_cmd = 'AbcExport -j "{}"'.format(
                    abc_export_cmd.replace('"', '\\"'))
                mel.eval(mel_cmd)
            except Exception as export_error:
                print("Export command failed: {}".format(export_error))
                raise
            
            if os.path.exists(output_file):
                file_size = float(os.path.getsize(output_file)) / (1024.0 * 1024.0)
                print("✓ Export successful: {} ({:.3f} MB)".format(output_file, file_size))
                return True
            else:
                print("✗ Export failed: File not created")
                return False
                
        except Exception as e:
            print("✗ Standard export failed: {}".format(e))
            return False
    
    def process_maya_file_multi_character(self, maya_file, character_list):
        """
        Process a single Maya file and export multiple characters from it efficiently.
        Opens the file once and exports all characters while file is open.
        
        Args:
            maya_file (str): Path to Maya file
            character_list (list): List of character names to export
        
        Returns:
            dict: Results with success count and individual character results
        """
        print("\n{}".format('='*60))
        print("Processing: {}".format(os.path.basename(maya_file)))
        print("Characters: {}".format(', '.join(character_list)))
        print("{}".format('='*60))
        
        results = {
            'success_count': 0,
            'total_count': len(character_list),
            'character_results': []
        }
        
        try:
            # Open Maya file once for all characters
            print("Opening Maya file: {}".format(maya_file))
            
            # Store original frame range
            original_range = self.frame_range
            
            try:
                # Primary method: Direct file opening with error handling
                import maya.cmds as cmds
                import maya.mel as mel
                
                # Apply security settings before file operations
                print("✓ Security settings applied for file opening")
                
                # Print debug info
                print("Maya cmds module available: {}".format(hasattr(cmds, 'file')))
                print("File command available: {}".format(hasattr(cmds, 'file')))
                print("Maya version: {}".format(cmds.about(version=True)))
                
                # Force new scene first to avoid conflicts
                cmds.file(new=True, force=True)
                
                # Try opening the file with force and ignore version
                cmds.file(maya_file, open=True, force=True, ignoreVersion=True)
                print("✓ Opened Maya file: {}".format(maya_file))
                
            except Exception as open_error:
                try:
                    print("⚠ Primary open method failed: {}".format(open_error))
                    # Method 2: Try with MEL commands
                    print("Trying MEL file command...")
                    mel.eval('file -new -force')
                    # Allow Python functions before opening
                    mel.eval('optionVar -intValue "securityAllowPythonCalls" 1')
                    mel.eval('file -open -force -ignoreVersion "{}"'.format(maya_file))
                    print("✓ Opened Maya file with MEL: {}".format(maya_file))
                except Exception as mel_error:
                    print("⚠ MEL file command failed: {}".format(mel_error))
                    # Method 3: Try importing the file instead
                    try:
                        print("Trying file import...")
                        mel.eval('file -new -force')
                        # Allow Python functions before importing
                        mel.eval('optionVar -intValue "securityAllowPythonCalls" 1')
                        mel.eval('file -import "{}"'.format(maya_file))
                        print("✓ Imported Maya file: {}".format(maya_file))
                    except Exception as import_error:
                        print("✗ All file opening methods failed: {}".format(import_error))
                        return results
            except Exception as open_error:
                print("⚠ Warning during file open: {}".format(open_error))
                print("Attempting alternative file opening method...")
                try:
                    # Try using MEL as backup
                    mel.eval('file -new -force')
                    mel.eval('file -open -force "{}"'.format(maya_file))
                    print("✓ Opened Maya file with MEL backup: {}".format(maya_file))
                except Exception as alt_error:
                    print("✗ Alternative file opening failed: {}".format(alt_error))
                    return results
            
            print("✓ Successfully opened Maya file: {}".format(maya_file))
            # Reset scene name index for this opened file
            self._scene_name_index = None
            
            # Detect timeline once for all characters
            detected_range = None
            if getattr(self, 'use_timeline_range', True):
                detected_range = self.detect_timeline_range()
                if detected_range:
                    detected_start, detected_end = detected_range
                    print("✓ Detected timeline range: {} to {}".format(detected_start, detected_end))
                    print("  - Playback range: {} to {}".format(detected_start, detected_end))
                    print("  - Animation range: {} to {}".format(detected_start, detected_end))
                    
                    # Apply timeline settings (same for all characters from this file)
                    final_start_frame = original_range[0]
                    final_end_frame = original_range[1]
                    
                    # Use detected start frame unless overridden
                    if not self.override_start_frame:
                        final_start_frame = detected_start
                        print("✓ Using detected start frame: {}".format(detected_start))
                    else:
                        print("✓ Overriding start frame: using configured {} instead of detected {}".format(original_range[0], detected_start))
                    
                    # Use detected end frame unless overridden  
                    if not self.override_end_frame:
                        final_end_frame = detected_end
                        print("✓ Using detected end frame: {}".format(detected_end))
                    else:
                        print("✓ Overriding end frame: using configured {} instead of detected {}".format(original_range[1], detected_end))
                    
                    self.frame_range = (final_start_frame, final_end_frame)
                    print("✓ Final frame range for this file: {} to {}".format(final_start_frame, final_end_frame))
                else:
                    print("✓ Timeline detection failed, using configured frame range: {} to {}".format(self.frame_range[0], self.frame_range[1]))
            else:
                print("✓ Timeline detection disabled, using configured frame range: {} to {}".format(self.frame_range[0], self.frame_range[1]))
            
            # Now export each character while file is open
            for character_name in character_list:
                print("\n  🎯 Exporting character: {}".format(character_name))
                
                character_success = self.export_character_from_open_file(maya_file, character_name)
                
                if character_success:
                    results['success_count'] += 1
                    results['character_results'].append({
                        'character': character_name,
                        'status': 'success'
                    })
                    print("  ✅ Character '{}' exported successfully".format(character_name))
                else:
                    results['character_results'].append({
                        'character': character_name,
                        'status': 'failed'
                    })
                    print("  ❌ Character '{}' export failed".format(character_name))
            
            # Restore original frame range
            if original_range != self.frame_range:
                print("✓ Restoring original frame range: {} to {}".format(original_range[0], original_range[1]))
                self.frame_range = original_range
            
            return results
            
        except Exception as e:
            print("✗ Failed to process {}: {}".format(maya_file, e))
            return results

    def export_character_from_open_file(self, maya_file, character_name):
        """
        Export a specific character from an already opened Maya file.
        
        Args:
            maya_file (str): Path to Maya file (for filename generation)
            character_name (str): Character name to export
        
        Returns:
            bool: Success status
        """
        try:
            import maya.cmds as cmds
            
            # Determine objects to export based on character selection
            objects_to_export = []
            
            # Use per-file character selection if provided
            if character_name and character_name != "Auto-Detect":
                if character_name in self.character_definitions:
                    char_definition = self.character_definitions[character_name]
                    specific_objects = list(char_definition.get("objects", []))
                    props = self.props_for(maya_file, character_name)
                    if props:
                        print("    \u2713 Props for this shot: {}".format(
                            ", ".join(props)))
                        specific_objects = specific_objects + props
                    
                    print("    ✓ Using character definition for '{}'".format(character_name))
                    print("    ✓ Character objects: {}".format(specific_objects))
                    
                    # A definition is transcribed from a shelf button, so a
                    # missing piece means this shot is not the shot it was
                    # written for -- most often the character is simply not in
                    # it. Exporting the remainder looks like a success and is
                    # not one, so stop here rather than fall through to
                    # auto-detection.
                    if self.require_complete_character and self.name_matching_mode == 'exact':
                        absent = [o for o in specific_objects if not cmds.objExists(o)]
                        if absent:
                            print("    \u2717 '{}' is incomplete in this scene - "
                                  "{} of {} objects missing:".format(
                                      character_name, len(absent),
                                      len(specific_objects)))
                            for name in absent:
                                print("        {}".format(name))
                            if len(absent) == len(specific_objects):
                                print("    \u2192 The character is not in this shot. "
                                      "Remove it from FILE_CHARACTER_MAPPING for "
                                      "this file.")
                            else:
                                print("    \u2192 Exporting the rest would ship a "
                                      "partial cache that still passes every "
                                      "check. Refusing.")
                            return False

                    # Resolve with configured name matching
                    objects_to_export = self.resolve_objects_with_matching(specific_objects, character_name)

                    # Existing is not the same as selected: resolution can drop
                    # an object that is plainly there. Check what came back.
                    if self.require_complete_character and self.name_matching_mode == 'exact':
                        returned = set(objects_to_export)
                        dropped = [o for o in specific_objects
                                   if o not in returned
                                   and o.split("|")[-1] not in
                                   set(r.split("|")[-1] for r in returned)]
                        if dropped:
                            print("    ✗ '{}' resolved to {} of {} objects. "
                                  "Dropped:".format(character_name,
                                                    len(objects_to_export),
                                                    len(specific_objects)))
                            for name in dropped:
                                print("        {}".format(name))
                            return False

                    if objects_to_export:
                        print("    ✓ Selected {} objects for character '{}' (matching mode: {})".format(len(objects_to_export), character_name, self.name_matching_mode))
                    else:
                        print("    ⚠ No objects found for character '{}' after {} matching, falling back to auto-detection".format(character_name, self.name_matching_mode))
                else:
                    print("    ⚠ Character definition '{}' not found, falling back to auto-detection".format(character_name))
            
            # Auto-detect character hierarchy if no specific objects provided or found
            if not objects_to_export:
                try:
                    character_roots = self.auto_detect_character_hierarchy()
                    if character_roots:
                        print("    ✓ Auto-detected character roots: {}".format(character_roots))
                        objects_to_export = []
                        for root in character_roots:
                            try:
                                objects_to_export.extend(self.find_character_objects(root))
                            except Exception as char_error:
                                print("    ⚠ Warning detecting objects for {}: {}".format(root, char_error))
                                continue
                    else:
                        print("    ⚠ No character hierarchy detected, using all transforms")
                        try:
                            objects_to_export = cmds.ls(type='transform')
                            # Filter out cameras, lights, and other non-geometry objects
                            filtered_objects = []
                            for obj in objects_to_export:
                                try:
                                    if cmds.objExists(obj) and not cmds.camera(obj, query=True, exists=True) and not cmds.light(obj, query=True, exists=True):
                                        filtered_objects.append(obj)
                                except:
                                    # Skip objects that cause errors
                                    continue
                            objects_to_export = filtered_objects
                        except Exception as list_error:
                            print("    ⚠ Error listing scene objects: {}".format(list_error))
                            objects_to_export = []
                except Exception as detect_error:
                    print("    ⚠ Error during character detection: {}".format(detect_error))
                    objects_to_export = []
            
            # Final fallback to global objects if nothing else worked
            if not objects_to_export and hasattr(self, 'objects_to_export') and self.objects_to_export:
                print("    ⚠ Using fallback global objects")
                objects_to_export = self.objects_to_export
            
            if not objects_to_export:
                print("    ✗ No objects found to export")
                return False
            
            # Generate output filename using character name
            end_frame = self.frame_range[1]
            output_file = self.generate_output_filename(maya_file, end_frame, character_name)
            
            # Export to Alembic using selection-based method
            # Structured progress reporting
            self.print_progress(maya_file, character_name, 0)
            # Early progress after determining objects
            try:
                self.print_progress(maya_file, character_name, 20)
            except Exception:
                pass

            # Export with progress callback to surface granular updates to GUI
            success = self.export_alembic_with_selection(
                objects_to_export,
                output_file,
                progress_cb=lambda p: self.print_progress(maya_file, character_name, p)
            )

            # Do not print an extra final progress line here; export_alembic_with_selection
            # reports 100% on success, and GUI relies on RESULT markers to set terminal state.
            
            return success
            
        except Exception as e:
            print("    ✗ Failed to export character {}: {}".format(character_name, e))
            return False

    def process_maya_file(self, maya_file, character_name=None):
        """
        Process a single Maya file and export its animation.
        
        Args:
            maya_file (str): Path to Maya file
        
        Returns:
            bool: Success status
        """
        print("\n{}".format('='*60))
        print("Processing: {}".format(os.path.basename(maya_file)))
        print("{}".format('='*60))
        
        try:
            # Open Maya file with error handling and ignore references
            print("Opening Maya file: {}".format(maya_file))
            
            # Set security preferences before opening file
            try:
                cmds.optionVar(intValue=('securityDebuggingPrompt', 0))
                cmds.optionVar(intValue=('securityAllowPythonCalls', 1))
                print("✓ Security settings applied for file opening")
            except:
                pass
            
            # Debug: Check if we have proper Maya commands
            try:
                print("Maya cmds module available: {}".format(hasattr(cmds, 'ls')))
                print("File command available: {}".format(hasattr(cmds, 'file')))
                if hasattr(cmds, 'about'):
                    print("Maya version: {}".format(cmds.about(version=True)))
            except:
                print("Could not get Maya environment info")
            
            # Set Maya to ignore errors and references and open file
            try:
                # Method 1: Standard Maya file opening with security handling
                cmds.file(new=True, force=True)  # Clear scene first
                # Disable security prompts temporarily
                mel.eval('scriptEditorInfo -suppressWarnings true -suppressInfo true -suppressErrors false')
                cmds.file(maya_file, open=True, force=True, ignoreVersion=True, prompt=False, loadAllReferences=False)
                print("✓ Opened Maya file: {}".format(maya_file))
            except AttributeError as attr_error:
                print("⚠ Maya cmds.file not available: {}".format(attr_error))
                # Method 2: Try using MEL commands instead
                try:
                    print("Trying MEL file commands...")
                    mel.eval('file -new -force')
                    # Set security options via MEL
                    mel.eval('optionVar -intValue "securityDebuggingPrompt" 0')
                    mel.eval('optionVar -intValue "securityAllowPythonCalls" 1')
                    mel.eval('scriptEditorInfo -suppressWarnings true -suppressInfo true')
                    mel_cmd = 'file -open -force -ignoreVersion -prompt false -loadAllReferences false "{}"'.format(maya_file)
                    mel.eval(mel_cmd)
                    print("✓ Opened Maya file with MEL: {}".format(maya_file))
                    # Reset scene name index for this opened file
                    self._scene_name_index = None
                except Exception as mel_error:
                    print("⚠ MEL file command failed: {}".format(mel_error))
                    # Method 3: Try importing the file instead
                    try:
                        print("Trying file import...")
                        mel.eval('file -new -force')
                        # Allow Python functions before importing
                        mel.eval('optionVar -intValue "securityAllowPythonCalls" 1')
                        mel.eval('file -import "{}"'.format(maya_file))
                        print("✓ Imported Maya file: {}".format(maya_file))
                        # Reset scene name index for this opened file
                        self._scene_name_index = None
                    except Exception as import_error:
                        print("✗ All file opening methods failed: {}".format(import_error))
                        return False
            except Exception as open_error:
                print("⚠ Warning during file open: {}".format(open_error))
                print("Attempting alternative file opening method...")
                try:
                    # Try using MEL as backup
                    mel.eval('file -new -force')
                    mel.eval('file -open -force "{}"'.format(maya_file))
                    print("✓ Opened Maya file with MEL backup: {}".format(maya_file))
                    # Reset scene name index for this opened file
                    self._scene_name_index = None
                except Exception as alt_error:
                    print("✗ Failed to open Maya file: {}".format(alt_error))
                    return False
            
            print("✓ Successfully opened Maya file: {}".format(maya_file))
            
            # Detect timeline range from this specific Maya file (if enabled)
            original_range = self.frame_range
            final_start_frame = original_range[0]
            final_end_frame = original_range[1]
            
            if self.use_timeline_range:
                detected_range = self.detect_timeline_range()
                if detected_range:
                    detected_start, detected_end = detected_range
                    
                    # Use detected start frame unless overridden
                    if not self.override_start_frame:
                        final_start_frame = detected_start
                        print("✓ Using detected start frame: {}".format(detected_start))
                    else:
                        print("✓ Overriding start frame: using configured {} instead of detected {}".format(original_range[0], detected_start))
                    
                    # Use detected end frame unless overridden  
                    if not self.override_end_frame:
                        final_end_frame = detected_end
                        print("✓ Using detected end frame: {}".format(detected_end))
                    else:
                        print("✓ Overriding end frame: using configured {} instead of detected {}".format(original_range[1], detected_end))
                    
                    self.frame_range = (final_start_frame, final_end_frame)
                    print("✓ Final frame range for this file: {} to {}".format(final_start_frame, final_end_frame))
                else:
                    print("✓ Timeline detection failed, using configured frame range: {} to {}".format(self.frame_range[0], self.frame_range[1]))
            else:
                print("✓ Timeline detection disabled, using configured frame range: {} to {}".format(self.frame_range[0], self.frame_range[1]))
            
            # Determine objects to export based on character selection
            objects_to_export = []
            
            # Use per-file character selection if provided
            if character_name and character_name != "Auto-Detect":
                if character_name in self.character_definitions:
                    char_definition = self.character_definitions[character_name]
                    specific_objects = list(char_definition.get("objects", []))
                    props = self.props_for(maya_file, character_name)
                    if props:
                        print("    \u2713 Props for this shot: {}".format(
                            ", ".join(props)))
                        specific_objects = specific_objects + props
                    
                    print("✓ Using character definition for '{}'".format(character_name))
                    print("✓ Character objects: {}".format(specific_objects))
                    
                    # A definition is transcribed from a shelf button, so a
                    # missing piece means this shot is not the shot it was
                    # written for -- most often the character is simply not in
                    # it. Exporting the remainder looks like a success and is
                    # not one, so stop here rather than fall through to
                    # auto-detection.
                    if self.require_complete_character and self.name_matching_mode == 'exact':
                        absent = [o for o in specific_objects if not cmds.objExists(o)]
                        if absent:
                            print("    \u2717 '{}' is incomplete in this scene - "
                                  "{} of {} objects missing:".format(
                                      character_name, len(absent),
                                      len(specific_objects)))
                            for name in absent:
                                print("        {}".format(name))
                            if len(absent) == len(specific_objects):
                                print("    \u2192 The character is not in this shot. "
                                      "Remove it from FILE_CHARACTER_MAPPING for "
                                      "this file.")
                            else:
                                print("    \u2192 Exporting the rest would ship a "
                                      "partial cache that still passes every "
                                      "check. Refusing.")
                            return False

                    # Resolve with configured name matching
                    objects_to_export = self.resolve_objects_with_matching(specific_objects, character_name)

                    # Existing is not the same as selected: resolution can drop
                    # an object that is plainly there. Check what came back.
                    if self.require_complete_character and self.name_matching_mode == 'exact':
                        returned = set(objects_to_export)
                        dropped = [o for o in specific_objects
                                   if o not in returned
                                   and o.split("|")[-1] not in
                                   set(r.split("|")[-1] for r in returned)]
                        if dropped:
                            print("    ✗ '{}' resolved to {} of {} objects. "
                                  "Dropped:".format(character_name,
                                                    len(objects_to_export),
                                                    len(specific_objects)))
                            for name in dropped:
                                print("        {}".format(name))
                            return False

                    if objects_to_export:
                        print("✓ Selected {} objects for character '{}' (matching mode: {})".format(len(objects_to_export), character_name, self.name_matching_mode))
                    else:
                        print("⚠ No objects found for character '{}' after {} matching, falling back to auto-detection".format(character_name, self.name_matching_mode))
                else:
                    print("⚠ Character definition '{}' not found, falling back to auto-detection".format(character_name))
            
            # Auto-detect character hierarchy if no specific objects provided or found
            if not objects_to_export:
                try:
                    character_roots = self.auto_detect_character_hierarchy()
                    if character_roots:
                        print("✓ Auto-detected character roots: {}".format(character_roots))
                        objects_to_export = []
                        for root in character_roots:
                            try:
                                objects_to_export.extend(self.find_character_objects(root))
                            except Exception as char_error:
                                print("⚠ Warning detecting objects for {}: {}".format(root, char_error))
                                continue
                    else:
                        print("⚠ No character hierarchy detected, using all transforms")
                        try:
                            objects_to_export = cmds.ls(type='transform')
                            # Filter out cameras, lights, and other non-geometry objects
                            filtered_objects = []
                            for obj in objects_to_export:
                                try:
                                    if cmds.objExists(obj) and not cmds.camera(obj, query=True, exists=True) and not cmds.light(obj, query=True, exists=True):
                                        filtered_objects.append(obj)
                                except:
                                    # Skip objects that cause errors
                                    continue
                            objects_to_export = filtered_objects
                        except Exception as list_error:
                            print("⚠ Error listing scene objects: {}".format(list_error))
                            objects_to_export = []
                except Exception as detect_error:
                    print("⚠ Error during character detection: {}".format(detect_error))
                    objects_to_export = []
            
            # Final fallback to global objects if nothing else worked
            if not objects_to_export and hasattr(self, 'objects_to_export') and self.objects_to_export:
                print("⚠ Using fallback global objects")
                objects_to_export = self.objects_to_export
            
            if not objects_to_export:
                print("✗ No objects found to export")
                return False
            
            # Generate output filename using new naming convention
            # Get the end frame from current frame range (after timeline detection)
            end_frame = self.frame_range[1]
            
            # Use provided character name or default
            if character_name is None:
                character_name = getattr(self, 'character_name', 'Character')
            
            # Generate output file path (includes full path with folder structure)
            output_file = self.generate_output_filename(maya_file, end_frame, character_name)
            
            # Export to Alembic using selection-based method (like your MEL script)
            success = self.export_alembic_with_selection(objects_to_export, output_file)
            
            # Restore original frame range for next file (if it was changed)
            if original_range != self.frame_range:
                print("✓ Restoring original frame range: {} to {}".format(original_range[0], original_range[1]))
                self.frame_range = original_range
            
            return success
            
        except Exception as e:
            print("✗ Failed to process {}: {}".format(maya_file, e))
            return False
    
    def batch_export(self):
        """
        Process all Maya files in the source directory.
        
        Returns:
            dict: Summary of export results
        """
        if not self.source_directory:
            print("✗ Source directory not set")
            return {'success': 0, 'failed': 0, 'files': []}
        
        # Decide which files to process
        maya_files = []
        # Honor PROCESS_ONLY_MAPPED_FILES if present in config (default True when launched from GUI)
        process_only_mapped = True
        try:
            import config as _cfg
            if hasattr(_cfg, 'PROCESS_ONLY_MAPPED_FILES'):
                process_only_mapped = bool(getattr(_cfg, 'PROCESS_ONLY_MAPPED_FILES'))
        except Exception:
            pass

        if (hasattr(self, 'file_character_mapping') and self.file_character_mapping) or process_only_mapped:
            # Respect explicit list from GUI/config: only process mapped files
            print("Using per-file character mapping to determine files to process…")
            mapped_files = list(self.file_character_mapping.keys())
            # Normalize and filter to existing files, warn on missing
            for f in mapped_files:
                nf = os.path.normpath(f)
                if os.path.exists(nf):
                    maya_files.append(nf)
                else:
                    print("⚠ Mapped file not found, skipping: {}".format(nf))
            # Sort for stability
            maya_files = sorted(list(set(maya_files)))
            print("Mapped files to process: {}".format(len(maya_files)))
            for f in maya_files:
                print("  • {}".format(f))
        if not maya_files and not process_only_mapped:
            # Find Maya files (including subdirectories if enabled)
            recursive_search = getattr(self, 'recursive_search', True)  # Default to recursive
            print("Searching for Maya files in: {}".format(self.source_directory))
            print("Recursive search: {}".format('enabled' if recursive_search else 'disabled'))

            # Search for Maya files
            for ext in ['*.ma', '*.mb']:
                if recursive_search:
                    # Recursive subdirectory search
                    recursive_pattern = os.path.join(self.source_directory, '**', ext)
                    nested_files = glob.glob(recursive_pattern, recursive=True)
                    maya_files.extend(nested_files)
                else:
                    # Root directory only
                    pattern = os.path.join(self.source_directory, ext)
                    root_files = glob.glob(pattern)
                    maya_files.extend(root_files)

            # Remove duplicates and sort
            maya_files = sorted(list(set(maya_files)))
        
        if not maya_files:
            print("✗ No Maya files found in: {} (including subdirectories)".format(self.source_directory))
            return {'success': 0, 'failed': 0, 'files': []}
        
        # Group files by directory for better organization
        files_by_dir = {}
        for file_path in maya_files:
            dir_name = os.path.dirname(file_path)
            rel_dir = os.path.relpath(dir_name, self.source_directory)
            if rel_dir == '.':
                rel_dir = 'root'
            
            if rel_dir not in files_by_dir:
                files_by_dir[rel_dir] = []
            files_by_dir[rel_dir].append(os.path.basename(file_path))
        
        print("Found {} Maya files in {} directories:".format(len(maya_files), len(files_by_dir)))
        for dir_name, files in files_by_dir.items():
            print("  📁 {}: {} files ({})".format(dir_name, len(files), ', '.join(files)))
        
        print("Processing {} Maya files total".format(len(maya_files)))
        
        # Load Alembic plugin
        if not self.load_alembic_plugin():
            return {'success': 0, 'failed': len(maya_files), 'files': []}
        
        # Process each file
        results = {'success': 0, 'failed': 0, 'files': []}
        
        for maya_file in maya_files:
            try:
                # Normalize file path for consistent lookup
                normalized_file = os.path.normpath(maya_file)
                
                # Get characters for this specific file (now a list)
                file_characters = self.file_character_mapping.get(normalized_file, ["Not Selected"])
                if not isinstance(file_characters, list):
                    file_characters = [file_characters]  # Handle legacy single character format
                
                # Skip files with "Not Selected" characters
                if all(char == "Not Selected" for char in file_characters):
                    print("\n📄 Skipping file: {}".format(os.path.basename(maya_file)))
                    print("🚫 Reason: No character selected - file marked as 'Not Selected'")
                    results['skipped'] = results.get('skipped', 0) + 1
                    continue
                
                # Filter out "Not Selected" characters and only process selected ones
                selected_characters = [char for char in file_characters if char != "Not Selected"]
                if not selected_characters:
                    print("\n📄 Skipping file: {}".format(os.path.basename(maya_file)))
                    print("🚫 Reason: No valid characters selected for export")
                    results['skipped'] = results.get('skipped', 0) + 1
                    continue
                
                print("\n📄 Processing file: {}".format(os.path.basename(maya_file)))
                print("🎭 Characters to export: {}".format(', '.join(selected_characters)))
                
                file_success_count = 0
                file_total_count = len(selected_characters)
                
                # Process each character for this file
                # Use efficient multi-character processing (open file once)
                file_results = self.process_maya_file_multi_character(maya_file, selected_characters)
                
                file_success_count = file_results['success_count']
                file_total_count = file_results['total_count']
                
                # Add individual character results
                for char_result in file_results['character_results']:
                    if char_result['status'] == 'success':
                        results['files'].append({
                            'file': maya_file, 
                            'status': 'success', 
                            'character': char_result['character'],
                            'export_type': 'multi-character' if len(selected_characters) > 1 else 'single-character'
                        })
                    else:
                        results['files'].append({
                            'file': maya_file, 
                            'status': 'failed', 
                            'character': char_result['character'],
                            'export_type': 'multi-character' if len(selected_characters) > 1 else 'single-character'
                        })
                
                # Update overall success/failed counts
                if file_success_count == file_total_count:
                    results['success'] += 1
                    print("✅ File completed successfully: {}/{} characters exported".format(file_success_count, file_total_count))
                elif file_success_count > 0:
                    results['success'] += 1  # Partial success still counts as file processed
                    print("⚠️ File partially completed: {}/{} characters exported".format(file_success_count, file_total_count))
                else:
                    results['failed'] += 1
                    print("❌ File failed: 0/{} characters exported".format(file_total_count))
                    
            except Exception as e:
                # Normalize file path for consistent lookup
                normalized_file = os.path.normpath(maya_file)
                file_characters = self.file_character_mapping.get(normalized_file, ["Not Selected"])
                print("✗ Unexpected error processing {}: {}".format(maya_file, e))
                results['failed'] += 1
                for character in file_characters:
                    if character != "Not Selected":  # Only record errors for selected characters
                        results['files'].append({'file': maya_file, 'status': 'error', 'error': str(e), 'character': character})
        
        return results
    
    def print_summary(self, results):
        """
        Print a summary of the export process.
        
        Args:
            results (dict): Results from batch_export
        """
        print("\n{}".format('='*60))
        print("EXPORT SUMMARY")
        print("{}".format('='*60))
        total_processed = results['success'] + results['failed']
        skipped_count = results.get('skipped', 0)
        print("Total files processed: {}".format(total_processed))
        print("Successful exports: {}".format(results['success']))
        print("Failed exports: {}".format(results['failed']))
        if skipped_count > 0:
            print("Skipped files (Not Selected): {}".format(skipped_count))
        
        if results['files']:
            print("\nDetailed Results:")
            for file_result in results['files']:
                status_icon = "✓" if file_result['status'] == 'success' else "✗"
                file_name = os.path.basename(file_result['file'])
                print("  {} {} - {}".format(status_icon, file_name, file_result['status']))
                if 'error' in file_result:
                    print("    Error: {}".format(file_result['error']))


def main():
    """Main function to run the Alembic exporter."""
    print("Maya Alembic Animation Exporter")
    print("=" * 50)
    print("Script started at: {}".format(datetime.now()))
    print("Current working directory: {}".format(os.getcwd()))
    print("Script file location: {}".format(__file__))
    
    # Check if config.py exists
    config_path = os.path.join(os.path.dirname(__file__), 'config.py')
    print("Looking for config at: {}".format(config_path))
    print("Config file exists: {}".format(os.path.exists(config_path)))
    
    # Import configuration
    try:
        import config
        print("✓ Configuration loaded from config.py")
        print("Source directory: {}".format(getattr(config, 'SOURCE_DIRECTORY', 'NOT SET')))
        print("Output directory: {}".format(getattr(config, 'OUTPUT_DIRECTORY', 'NOT SET')))
    except ImportError as e:
        print("✗ Could not import config.py: {}".format(e))
        print("Using default settings")
        # Fallback to default settings
        class config:
            SOURCE_DIRECTORY = r"C:\path\to\your\maya\files"
            OUTPUT_DIRECTORY = r"C:\path\to\your\alembic\output"
            START_FRAME = 1
            END_FRAME = 100
            CHARACTER_ROOT_PATTERNS = ["*Character*", "*Rig*"]
            SPECIFIC_OBJECTS = []
            ALEMBIC_SETTINGS = {}
    
    # Initialize exporter
    exporter = MayaAlembicExporter()
    
    # Apply configuration from config.py
    exporter.set_directories(config.SOURCE_DIRECTORY, config.OUTPUT_DIRECTORY)
    exporter.set_frame_range(config.START_FRAME, config.END_FRAME)
    
    # Apply timeline detection settings
    if hasattr(config, 'USE_TIMELINE_RANGE'):
        exporter.use_timeline_range = config.USE_TIMELINE_RANGE
    
    # Apply recursive search setting
    if hasattr(config, 'RECURSIVE_SEARCH'):
        exporter.recursive_search = config.RECURSIVE_SEARCH
        print("✓ Recursive search: {}".format('enabled' if config.RECURSIVE_SEARCH else 'disabled'))
    else:
        exporter.recursive_search = True  # Default to recursive search
        print("✓ Recursive search: enabled (default)")
    
    # Handle both new separate override controls and legacy single control
    if hasattr(config, 'OVERRIDE_START_FRAME') and hasattr(config, 'OVERRIDE_END_FRAME'):
        exporter.override_start_frame = config.OVERRIDE_START_FRAME
        exporter.override_end_frame = config.OVERRIDE_END_FRAME
        print("✓ Separate frame overrides - Start: {}, End: {}".format(config.OVERRIDE_START_FRAME, config.OVERRIDE_END_FRAME))
    elif hasattr(config, 'OVERRIDE_TIMELINE'):
        # Legacy support - apply to both start and end
        exporter.override_start_frame = config.OVERRIDE_TIMELINE
        exporter.override_end_frame = config.OVERRIDE_TIMELINE
        print("✓ Legacy timeline override: {} (applied to both start and end)".format(config.OVERRIDE_TIMELINE))
    else:
        print("✓ No timeline override settings found, using defaults")
    
    # Apply character name
    if hasattr(config, 'CHARACTER_NAME'):
        exporter.character_name = config.CHARACTER_NAME
    else:
        exporter.character_name = 'Character'  # Default character name
    
    # Apply Alembic settings if available
    if hasattr(config, 'ALEMBIC_SETTINGS') and config.ALEMBIC_SETTINGS:
        exporter.alembic_settings.update(config.ALEMBIC_SETTINGS)

    # Apply name matching settings if available
    try:
        if hasattr(config, 'NAME_MATCHING_MODE'):
            exporter.name_matching_mode = str(config.NAME_MATCHING_MODE)
            print("✓ Name matching mode: {}".format(exporter.name_matching_mode))
        if hasattr(config, 'FUZZY_MATCH_THRESHOLD'):
            exporter.fuzzy_threshold = float(config.FUZZY_MATCH_THRESHOLD)
            print("✓ Fuzzy match threshold: {}".format(exporter.fuzzy_threshold))
        # Cross-character search: when enabled, disable scoping to character hierarchy
        if hasattr(config, 'CROSS_CHARACTER_SEARCH'):
            cross = bool(getattr(config, 'CROSS_CHARACTER_SEARCH'))
            exporter.scope_match_to_character = not cross
            print("✓ Cross-character search: {} (scoping {})".format('enabled' if cross else 'disabled', 'off' if cross else 'on'))
    except Exception as e:
        print("⚠ Failed to apply name matching settings: {}".format(e))
    
    # Apply per-file character mapping if available
    if hasattr(config, 'FILE_CHARACTER_MAPPING'):
        # Normalize paths to handle Windows backslash vs forward slash differences
        normalized_mapping = {}
        for file_path, characters in config.FILE_CHARACTER_MAPPING.items():
            # Normalize path separators for consistent comparison
            normalized_path = os.path.normpath(file_path)
            normalized_mapping[normalized_path] = characters
        # Partition work if running with multiple workers
        try:
            worker_id = int(os.environ.get('EXPORT_WORKER_ID', '1'))
            workers_total = int(os.environ.get('EXPORT_WORKERS_COUNT', '1'))
        except Exception:
            worker_id, workers_total = 1, 1

        if workers_total > 1:
            # Stable order for consistent sharding
            keys = sorted(normalized_mapping.keys())
            sharded = {}
            # Use 1-based worker ids; distribute by index mod workers_total
            for idx, k in enumerate(keys):
                if (idx % workers_total) + 1 == worker_id:
                    sharded[k] = normalized_mapping[k]
            exporter.file_character_mapping = sharded
            print("✓ Worker {}/{}: assigned {}/{} files".format(worker_id, workers_total, len(sharded), len(keys)))
        else:
            exporter.file_character_mapping = normalized_mapping
            print("✓ Per-file character mapping loaded with {} entries".format(len(config.FILE_CHARACTER_MAPPING)))

        # Limit the run to part of the cast, without editing the mapping.
        wanted = os.environ.get('EXPORT_CHARACTERS', '').strip()
        if wanted:
            keep = set(name.strip() for name in wanted.split(',') if name.strip())
            filtered = {}
            for file_path, characters in exporter.file_character_mapping.items():
                chosen = [c for c in characters if c in keep]
                if chosen:
                    filtered[file_path] = chosen
            exporter.file_character_mapping = filtered
            print("✓ Limited to {}: {} file(s), {} export(s)".format(
                ", ".join(sorted(keep)), len(filtered),
                sum(len(v) for v in filtered.values())))
    else:
        exporter.file_character_mapping = {}
        print("✓ No per-file character mapping found, using global character settings")
    
    # Per-file props, for anything worn whose owner changes between shots
    if hasattr(config, 'FILE_CHARACTER_PROPS'):
        exporter.file_character_props = config.FILE_CHARACTER_PROPS
        print("✓ Per-file props loaded for {} file(s)".format(
            len(config.FILE_CHARACTER_PROPS)))

    # Apply character definitions if available
    if hasattr(config, 'CHARACTER_DEFINITIONS'):
        exporter.character_definitions = config.CHARACTER_DEFINITIONS
        print("✓ Character definitions loaded: {}".format(list(config.CHARACTER_DEFINITIONS.keys())))
    else:
        exporter.character_definitions = {}
        print("✓ No character definitions found, using auto-detection")
    
    # Set specific objects if configured
    if hasattr(config, 'CHARACTER_OBJECTS') and config.CHARACTER_OBJECTS:
        exporter.objects_to_export = config.CHARACTER_OBJECTS
        print("✓ Using character-specific objects: {}".format(config.CHARACTER_OBJECTS))
    elif hasattr(config, 'SPECIFIC_OBJECTS') and config.SPECIFIC_OBJECTS:
        exporter.objects_to_export = config.SPECIFIC_OBJECTS
        print("✓ Using legacy specific objects: {}".format(config.SPECIFIC_OBJECTS))
    else:
        print("✓ No specific objects configured, will use auto-detection")
    
    print("Source directory: {}".format(config.SOURCE_DIRECTORY))
    print("Output directory: {}".format(config.OUTPUT_DIRECTORY))
    print("Frame range: {} - {}".format(config.START_FRAME, config.END_FRAME))
    
    # Run batch export
    results = exporter.batch_export()
    
    # Print summary
    exporter.print_summary(results)
    
    print("\nExport completed at: {}".format(datetime.now().strftime('%Y-%m-%d %H:%M:%S')))


if __name__ == "__main__":
    # Check if running in Maya
    try:
        import maya.cmds as cmds
        main()
        
        # Cleanup Maya standalone if it was initialized
        try:
            import maya.standalone
            maya.standalone.uninitialize()
            print("✓ Maya standalone cleaned up")
        except:
            pass
            
    except ImportError:
        print("This script must be run from within Maya or Maya Python.")
        print("Please run this script using Maya's Python interpreter:")
        print("mayapy.exe maya_alembic_exporter.py")
        sys.exit(1)
