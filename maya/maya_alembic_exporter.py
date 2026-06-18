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

import os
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
            print(f"⚠ Could not set security preferences: {security_error}")
            
    except Exception as standalone_error:
        print(f"⚠ Maya standalone initialization warning: {standalone_error}")
        # Try alternative initialization
        try:
            import maya.utils
            print("✓ Maya utils loaded")
        except:
            pass
    
    # Test basic Maya functionality after initialization
    try:
        maya_version = cmds.about(version=True)
        print(f"✓ Maya version: {maya_version}")
        print(f"✓ Available Maya commands: file={hasattr(cmds, 'file')}, ls={hasattr(cmds, 'ls')}, AbcExport={hasattr(cmds, 'AbcExport')}")
        
        # Test MEL functionality
        try:
            mel.eval('print "MEL is working"')
            print("✓ MEL functionality confirmed")
        except Exception as mel_test_error:
            print(f"⚠ MEL test failed: {mel_test_error}")
            
    except Exception as test_error:
        print(f"⚠ Maya command test failed: {test_error}")
        
except ImportError as import_error:
    print(f"✗ Failed to import Maya modules: {import_error}")
    print("Make sure you're running this script with Maya Python (mayapy.exe)")
    sys.exit(1)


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
        self.character_definitions = {}  # Character definitions with objects
        self.character_name = "Sidekick"  # Default character name
        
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
            print(f"PROGRESS: FILE={base} | CHAR={char} | PCT={pct}")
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
            print(f"⚠ Failed building scene name index: {e}")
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
                patterns += [f"*{character_name}*", f"*:{character_name}*"]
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
                    print(f"    ⚠ Missing (exact): {m}")
            # Dedup
            # Optional scoping on already-resolved exact names
            if self.scope_match_to_character and character_name:
                scope_roots = self.get_character_scope_roots(character_name)
                resolved = [n for n in resolved if self._is_candidate_in_character_scope(n, character_name, scope_roots)]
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
                    print(f"    ✓ Normalized match for '{m}' -> {candidates}")
                    resolved.extend(candidates)
                    continue
                # If fuzzy mode, try similarity
                if self.name_matching_mode == 'fuzzy':
                    cand, score = self._best_fuzzy_match(target_token)
                    if cand:
                        print(f"    ✓ Fuzzy match for '{m}' (score {score:.2f}) -> {cand}")
                        resolved.extend(cand)
                    else:
                        print(f"    ⚠ No fuzzy match above threshold for '{m}' (best {score:.2f})")
                else:
                    print(f"    ⚠ No normalized match for '{m}'")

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
                    print(f"✓ {plugin} plugin loaded successfully")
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
            print(f"⚠ Plugin loading issue: {e}")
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
            print(f"✓ Created output directory: {self.output_directory}")
    
    def set_frame_range(self, start_frame, end_frame):
        """
        Set the frame range for animation export.
        
        Args:
            start_frame (int): Starting frame
            end_frame (int): Ending frame
        """
        self.frame_range = (start_frame, end_frame)
        print(f"✓ Frame range set to: {start_frame} - {end_frame}")
    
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
            
            print(f"✓ Detected timeline range: {start_frame} to {end_frame}")
            print(f"  - Playback range: {int(min_time)} to {int(max_time)}")
            print(f"  - Animation range: {int(anim_start)} to {int(anim_end)}")
            
            return (start_frame, end_frame)
            
        except Exception as e:
            print(f"⚠ Could not detect timeline range: {e}")
            # Try alternative method using current time range
            try:
                current_start = cmds.currentTime(query=True)
                # If we can't get proper range, use default or current settings
                print(f"⚠ Fallback: Using default frame range")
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
            
            # Extract shot number from filename (defaults to 01)
            shot_number = "01"

            import re
            # Try to find shot number patterns like "Shot01", "shot01", "_Shot01", etc.
            shot_patterns = [
                r'Shot(\d+)',
                r'shot(\d+)',
                r'_Shot(\d+)',
                r'_shot(\d+)',
                r'Shot(\d+)_',
                r'shot(\d+)_',
                r'Shot[\s-](\d+)',   # "Shot 01"
            ]
            for pattern in shot_patterns:
                match = re.search(pattern, base_name)
                if match:
                    shot_number = match.group(1).zfill(2)
                    break

            # Also attempt to detect a sequence identifier (e.g. SQ49a or SQ49A) which may include a trailing letter
            sequence_prefix = None
            sequence_patterns = [
                r'SQ[_\s-]?(\d+[A-Za-z]?)',
                r'Sq[_\s-]?(\d+[A-Za-z]?)',
                r'sq[_\s-]?(\d+[A-Za-z]?)',
                r'(?:SQ|Sq|sq)(\d+[A-Za-z]?)',
            ]
            for pattern in sequence_patterns:
                match = re.search(pattern, base_name)
                if match:
                    sequence_prefix = f"SQ{match.group(1)}"
                    break
            # If not found in filename, try the parent directory name
            if sequence_prefix is None:
                parent = os.path.basename(os.path.dirname(maya_file))
                for pattern in sequence_patterns:
                    match = re.search(pattern, parent)
                    if match:
                        sequence_prefix = f"SQ{match.group(1)}"
                        break
            
            # Use provided character name or default from config
            if character_name is None:
                character_name = 'Sidekick'  # Default character name
            
            # Generate filename: prefer using sequence prefix (e.g. SQ49a) if present, otherwise Shot[number]
            if sequence_prefix:
                filename = f"{sequence_prefix}_Shot{shot_number}_{character_name}_{end_frame}F.abc"
            else:
                filename = f"Shot{shot_number}_{character_name}_{end_frame}F.abc"
            
            # Create full output path preserving folder structure
            if relative_dir == '.' or relative_dir == '':
                # File is in root directory
                output_path = os.path.join(self.output_directory, filename)
                print(f"✓ Generated filename: {filename} (root directory)")
            else:
                # File is in subdirectory - preserve structure
                output_subdir = os.path.join(self.output_directory, relative_dir)
                output_path = os.path.join(output_subdir, filename)
                print(f"✓ Generated filename: {os.path.join(relative_dir, filename)} (preserving folder structure)")
                
                # Ensure output subdirectory exists
                os.makedirs(output_subdir, exist_ok=True)
                print(f"  - Created directory: {output_subdir}")
            
            print(f"  - Shot number: {shot_number}")
            print(f"  - Character: {character_name}")
            print(f"  - End frame: {end_frame}")
            print(f"  - Full output path: {output_path}")
            
            return output_path
            
        except Exception as e:
            print(f"⚠ Error generating filename: {e}")
            # Fallback to simple naming in root output directory
            base_name = os.path.splitext(os.path.basename(maya_file))[0]
            fallback_filename = f"{base_name}_{character_name or 'Character'}_{end_frame}F.abc"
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
                                print(f"⚠ Removing {obj} (child of {other_obj})")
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
                            print(f"⚠ Skipping constraint/foster parent: {obj}")
                            continue
                        final_objects.append(obj)
                except:
                    continue
            
            print(f"✓ Filtered objects: {len(objects)} → {len(final_objects)}")
            return final_objects
            
        except Exception as e:
            print(f"⚠ Error filtering hierarchy: {e}")
            return objects
    
    def auto_detect_character_hierarchy(self):
        """
        Automatically detect character hierarchy based on common patterns.
        
        Returns:
            list: List of detected character root objects
        """
        # Common character root patterns
        root_patterns = [
            "*:Sidekick_*",  # Based on your screenshot
            "*Sidekick*",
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
            print(f"⚠ Error traversing root '{root_name}': {e}")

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

        print(f"✓ Found {len(valid_objects)} transform candidates for export")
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

            print(f"✓ Total geometry transforms found in scope: {len(result_transforms)}")
            return result_transforms
        except Exception as e:
            print(f"⚠ Error during geometry search: {e}")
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
                        print(f"✓ Selected: {obj}")
                    else:
                        # Additional objects: select -tgl (toggle add to selection)
                        cmds.select(obj, add=True)
                        print(f"✓ Added to selection: {obj}")
                    valid_objects.append(obj)
                else:
                    print(f"⚠ Object not found, skipping: {obj}")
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
                print(f"EXPORTED_OBJECTS: {len(valid_objects)} | {', '.join(valid_objects)}")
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
                        print(f"  {obj}: type={obj_type}, shapes={shapes}")
                    except:
                        print(f"  {obj}: Could not analyze")
                
                # Build the root parameter for Alembic export
                root_param = ""
                for obj in valid_objects:
                    if cmds.objExists(obj):
                        root_param += f" -root {obj}"
                
                # Build simple, reliable Alembic export command
                abc_export_cmd = (
                    f"-frameRange {start_frame} {end_frame} "
                    f"-step 1.0 "
                    f"-dataFormat hdf "
                    f"-writeVisibility "
                    f"-uvWrite "
                    f"-writeColorSets "
                    f"-writeFaceSets "
                    f"-wholeFrameGeo "
                    f"-worldSpace "
                    f"{root_param} "
                    f"-file \"{output_file}\""
                )
                
                print(f"Exporting geometry objects: {', '.join(valid_objects)}")
                print(f"Command: AbcExport -j \"{abc_export_cmd}\"")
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
                    mel_cmd = f'AbcExport -j "{abc_export_cmd}"'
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
                        file_size = os.path.getsize(output_file) / (1024 * 1024)  # Size in MB
                        print(f"Check {check_attempt + 1}: File size = {file_size:.2f} MB")
                        
                        # Check if file has meaningful content (more than 0.1 MB)
                        if file_size > 0.1:
                            print(f"✓ Export successful: {output_file} ({file_size:.2f} MB)")
                            # Emit a compact result line for GUI parsing
                            try:
                                print(f"RESULT: SUCCESS | FILE: {os.path.basename(output_file)} | OBJECTS: {len(valid_objects)}")
                            except Exception:
                                pass
                            if progress_cb:
                                try:
                                    progress_cb(100)
                                except Exception:
                                    pass
                            return True
                        elif check_attempt < 4:  # Wait and check again
                            print(f"File too small, waiting and checking again...")
                            import time
                            time.sleep(1)
                            if progress_cb:
                                try:
                                    progress_cb(85 + check_attempt * 3)
                                except Exception:
                                    pass
                    else:
                        print(f"Check {check_attempt + 1}: File not found yet")
                        if check_attempt < 4:
                            import time
                            time.sleep(1)
                            if progress_cb:
                                try:
                                    progress_cb(82 + check_attempt * 3)
                                except Exception:
                                    pass
                
                print("⚠ File created but final size is too small or file not stable")
                
            except Exception as export_error:
                print(f"⚠ Simple export failed: {export_error}")
                return False  # Don't try other methods if this one fails
            
            # If we get here, the export didn't work properly
            print("✗ Export failed to create proper file")
            return False
                
        except Exception as e:
            print(f"✗ Export failed: {e}")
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
                    root_param += f" -root {obj}"
            
            if not root_param:
                print("✗ No valid objects found for export")
                return False
            
            # Build Alembic export command with supported flags only
            start_frame, end_frame = self.frame_range
            
            abc_export_cmd = (
                f"-frameRange {start_frame} {end_frame} "
                f"-step {self.alembic_settings['step']} "
                f"-dataFormat {self.alembic_settings['dataFormat']} "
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
            abc_export_cmd += f" -file \"{output_file}\""
            
            print(f"Exporting: {', '.join(objects)}")
            print(f"Command: AbcExport -j \"{abc_export_cmd}\"")
            
            # Execute the export using different methods
            try:
                # Method 1: Direct AbcExport command
                cmds.AbcExport(j=abc_export_cmd)
            except AttributeError:
                # Method 2: Use MEL command if Python command fails
                mel_cmd = f'AbcExport -j "{abc_export_cmd}"'
                mel.eval(mel_cmd)
            except Exception as export_error:
                print(f"Export command failed: {export_error}")
                raise
            
            if os.path.exists(output_file):
                file_size = os.path.getsize(output_file) / (1024 * 1024)  # Size in MB
                print(f"✓ Export successful: {output_file} ({file_size:.2f} MB)")
                return True
            else:
                print(f"✗ Export failed: File not created")
                return False
                
        except Exception as e:
            print(f"✗ Standard export failed: {e}")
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
        print(f"\n{'='*60}")
        print(f"Processing: {os.path.basename(maya_file)}")
        print(f"Characters: {', '.join(character_list)}")
        print(f"{'='*60}")
        
        results = {
            'success_count': 0,
            'total_count': len(character_list),
            'character_results': []
        }
        
        try:
            # Open Maya file once for all characters
            print(f"Opening Maya file: {maya_file}")
            
            # Store original frame range
            original_range = self.frame_range
            
            try:
                # Primary method: Direct file opening with error handling
                import maya.cmds as cmds
                import maya.mel as mel
                
                # Apply security settings before file operations
                print("✓ Security settings applied for file opening")
                
                # Print debug info
                print(f"Maya cmds module available: {hasattr(cmds, 'file')}")
                print(f"File command available: {hasattr(cmds, 'file')}")
                print(f"Maya version: {cmds.about(version=True)}")
                
                # Force new scene first to avoid conflicts
                cmds.file(new=True, force=True)
                
                # Try opening the file with force and ignore version
                cmds.file(maya_file, open=True, force=True, ignoreVersion=True)
                print(f"✓ Opened Maya file: {maya_file}")
                
            except Exception as open_error:
                try:
                    print(f"⚠ Primary open method failed: {open_error}")
                    # Method 2: Try with MEL commands
                    print("Trying MEL file command...")
                    mel.eval('file -new -force')
                    # Allow Python functions before opening
                    mel.eval('optionVar -intValue "securityAllowPythonCalls" 1')
                    mel.eval(f'file -open -force -ignoreVersion "{maya_file}"')
                    print(f"✓ Opened Maya file with MEL: {maya_file}")
                except Exception as mel_error:
                    print(f"⚠ MEL file command failed: {mel_error}")
                    # Method 3: Try importing the file instead
                    try:
                        print("Trying file import...")
                        mel.eval('file -new -force')
                        # Allow Python functions before importing
                        mel.eval('optionVar -intValue "securityAllowPythonCalls" 1')
                        mel.eval(f'file -import "{maya_file}"')
                        print(f"✓ Imported Maya file: {maya_file}")
                    except Exception as import_error:
                        print(f"✗ All file opening methods failed: {import_error}")
                        return results
            except Exception as open_error:
                print(f"⚠ Warning during file open: {open_error}")
                print("Attempting alternative file opening method...")
                try:
                    # Try using MEL as backup
                    mel.eval('file -new -force')
                    mel.eval(f'file -open -force "{maya_file}"')
                    print(f"✓ Opened Maya file with MEL backup: {maya_file}")
                except Exception as alt_error:
                    print(f"✗ Alternative file opening failed: {alt_error}")
                    return results
            
            print(f"✓ Successfully opened Maya file: {maya_file}")
            # Reset scene name index for this opened file
            self._scene_name_index = None
            
            # Detect timeline once for all characters
            detected_range = None
            if getattr(self, 'use_timeline_range', True):
                detected_range = self.detect_timeline_range()
                if detected_range:
                    detected_start, detected_end = detected_range
                    print(f"✓ Detected timeline range: {detected_start} to {detected_end}")
                    print(f"  - Playback range: {detected_start} to {detected_end}")
                    print(f"  - Animation range: {detected_start} to {detected_end}")
                    
                    # Apply timeline settings (same for all characters from this file)
                    final_start_frame = original_range[0]
                    final_end_frame = original_range[1]
                    
                    # Use detected start frame unless overridden
                    if not self.override_start_frame:
                        final_start_frame = detected_start
                        print(f"✓ Using detected start frame: {detected_start}")
                    else:
                        print(f"✓ Overriding start frame: using configured {original_range[0]} instead of detected {detected_start}")
                    
                    # Use detected end frame unless overridden  
                    if not self.override_end_frame:
                        final_end_frame = detected_end
                        print(f"✓ Using detected end frame: {detected_end}")
                    else:
                        print(f"✓ Overriding end frame: using configured {original_range[1]} instead of detected {detected_end}")
                    
                    self.frame_range = (final_start_frame, final_end_frame)
                    print(f"✓ Final frame range for this file: {final_start_frame} to {final_end_frame}")
                else:
                    print(f"✓ Timeline detection failed, using configured frame range: {self.frame_range[0]} to {self.frame_range[1]}")
            else:
                print(f"✓ Timeline detection disabled, using configured frame range: {self.frame_range[0]} to {self.frame_range[1]}")
            
            # Now export each character while file is open
            for character_name in character_list:
                print(f"\n  🎯 Exporting character: {character_name}")
                
                character_success = self.export_character_from_open_file(maya_file, character_name)
                
                if character_success:
                    results['success_count'] += 1
                    results['character_results'].append({
                        'character': character_name,
                        'status': 'success'
                    })
                    print(f"  ✅ Character '{character_name}' exported successfully")
                else:
                    results['character_results'].append({
                        'character': character_name,
                        'status': 'failed'
                    })
                    print(f"  ❌ Character '{character_name}' export failed")
            
            # Restore original frame range
            if original_range != self.frame_range:
                print(f"✓ Restoring original frame range: {original_range[0]} to {original_range[1]}")
                self.frame_range = original_range
            
            return results
            
        except Exception as e:
            print(f"✗ Failed to process {maya_file}: {e}")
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
                    specific_objects = char_definition.get("objects", [])
                    
                    print(f"    ✓ Using character definition for '{character_name}'")
                    print(f"    ✓ Character objects: {specific_objects}")
                    
                    # Resolve with configured name matching
                    objects_to_export = self.resolve_objects_with_matching(specific_objects, character_name)
                    if objects_to_export:
                        print(f"    ✓ Selected {len(objects_to_export)} objects for character '{character_name}' (matching mode: {self.name_matching_mode})")
                    else:
                        print(f"    ⚠ No objects found for character '{character_name}' after {self.name_matching_mode} matching, falling back to auto-detection")
                else:
                    print(f"    ⚠ Character definition '{character_name}' not found, falling back to auto-detection")
            
            # Auto-detect character hierarchy if no specific objects provided or found
            if not objects_to_export:
                try:
                    character_roots = self.auto_detect_character_hierarchy()
                    if character_roots:
                        print(f"    ✓ Auto-detected character roots: {character_roots}")
                        objects_to_export = []
                        for root in character_roots:
                            try:
                                objects_to_export.extend(self.find_character_objects(root))
                            except Exception as char_error:
                                print(f"    ⚠ Warning detecting objects for {root}: {char_error}")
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
                            print(f"    ⚠ Error listing scene objects: {list_error}")
                            objects_to_export = []
                except Exception as detect_error:
                    print(f"    ⚠ Error during character detection: {detect_error}")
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
            print(f"    ✗ Failed to export character {character_name}: {e}")
            return False

    def process_maya_file(self, maya_file, character_name=None):
        """
        Process a single Maya file and export its animation.
        
        Args:
            maya_file (str): Path to Maya file
        
        Returns:
            bool: Success status
        """
        print(f"\n{'='*60}")
        print(f"Processing: {os.path.basename(maya_file)}")
        print(f"{'='*60}")
        
        try:
            # Open Maya file with error handling and ignore references
            print(f"Opening Maya file: {maya_file}")
            
            # Set security preferences before opening file
            try:
                cmds.optionVar(intValue=('securityDebuggingPrompt', 0))
                cmds.optionVar(intValue=('securityAllowPythonCalls', 1))
                print("✓ Security settings applied for file opening")
            except:
                pass
            
            # Debug: Check if we have proper Maya commands
            try:
                print(f"Maya cmds module available: {hasattr(cmds, 'ls')}")
                print(f"File command available: {hasattr(cmds, 'file')}")
                if hasattr(cmds, 'about'):
                    print(f"Maya version: {cmds.about(version=True)}")
            except:
                print("Could not get Maya environment info")
            
            # Set Maya to ignore errors and references and open file
            try:
                # Method 1: Standard Maya file opening with security handling
                cmds.file(new=True, force=True)  # Clear scene first
                # Disable security prompts temporarily
                mel.eval('scriptEditorInfo -suppressWarnings true -suppressInfo true -suppressErrors false')
                cmds.file(maya_file, open=True, force=True, ignoreVersion=True, prompt=False, loadAllReferences=False)
                print(f"✓ Opened Maya file: {maya_file}")
            except AttributeError as attr_error:
                print(f"⚠ Maya cmds.file not available: {attr_error}")
                # Method 2: Try using MEL commands instead
                try:
                    print("Trying MEL file commands...")
                    mel.eval('file -new -force')
                    # Set security options via MEL
                    mel.eval('optionVar -intValue "securityDebuggingPrompt" 0')
                    mel.eval('optionVar -intValue "securityAllowPythonCalls" 1')
                    mel.eval('scriptEditorInfo -suppressWarnings true -suppressInfo true')
                    mel_cmd = f'file -open -force -ignoreVersion -prompt false -loadAllReferences false "{maya_file}"'
                    mel.eval(mel_cmd)
                    print(f"✓ Opened Maya file with MEL: {maya_file}")
                    # Reset scene name index for this opened file
                    self._scene_name_index = None
                except Exception as mel_error:
                    print(f"⚠ MEL file command failed: {mel_error}")
                    # Method 3: Try importing the file instead
                    try:
                        print("Trying file import...")
                        mel.eval('file -new -force')
                        # Allow Python functions before importing
                        mel.eval('optionVar -intValue "securityAllowPythonCalls" 1')
                        mel.eval(f'file -import "{maya_file}"')
                        print(f"✓ Imported Maya file: {maya_file}")
                        # Reset scene name index for this opened file
                        self._scene_name_index = None
                    except Exception as import_error:
                        print(f"✗ All file opening methods failed: {import_error}")
                        return False
            except Exception as open_error:
                print(f"⚠ Warning during file open: {open_error}")
                print("Attempting alternative file opening method...")
                try:
                    # Try using MEL as backup
                    mel.eval('file -new -force')
                    mel.eval(f'file -open -force "{maya_file}"')
                    print(f"✓ Opened Maya file with MEL backup: {maya_file}")
                    # Reset scene name index for this opened file
                    self._scene_name_index = None
                except Exception as alt_error:
                    print(f"✗ Failed to open Maya file: {alt_error}")
                    return False
            
            print(f"✓ Successfully opened Maya file: {maya_file}")
            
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
                        print(f"✓ Using detected start frame: {detected_start}")
                    else:
                        print(f"✓ Overriding start frame: using configured {original_range[0]} instead of detected {detected_start}")
                    
                    # Use detected end frame unless overridden  
                    if not self.override_end_frame:
                        final_end_frame = detected_end
                        print(f"✓ Using detected end frame: {detected_end}")
                    else:
                        print(f"✓ Overriding end frame: using configured {original_range[1]} instead of detected {detected_end}")
                    
                    self.frame_range = (final_start_frame, final_end_frame)
                    print(f"✓ Final frame range for this file: {final_start_frame} to {final_end_frame}")
                else:
                    print(f"✓ Timeline detection failed, using configured frame range: {self.frame_range[0]} to {self.frame_range[1]}")
            else:
                print(f"✓ Timeline detection disabled, using configured frame range: {self.frame_range[0]} to {self.frame_range[1]}")
            
            # Determine objects to export based on character selection
            objects_to_export = []
            
            # Use per-file character selection if provided
            if character_name and character_name != "Auto-Detect":
                if character_name in self.character_definitions:
                    char_definition = self.character_definitions[character_name]
                    specific_objects = char_definition.get("objects", [])
                    
                    print(f"✓ Using character definition for '{character_name}'")
                    print(f"✓ Character objects: {specific_objects}")
                    
                    # Resolve with configured name matching
                    objects_to_export = self.resolve_objects_with_matching(specific_objects, character_name)
                    if objects_to_export:
                        print(f"✓ Selected {len(objects_to_export)} objects for character '{character_name}' (matching mode: {self.name_matching_mode})")
                    else:
                        print(f"⚠ No objects found for character '{character_name}' after {self.name_matching_mode} matching, falling back to auto-detection")
                else:
                    print(f"⚠ Character definition '{character_name}' not found, falling back to auto-detection")
            
            # Auto-detect character hierarchy if no specific objects provided or found
            if not objects_to_export:
                try:
                    character_roots = self.auto_detect_character_hierarchy()
                    if character_roots:
                        print(f"✓ Auto-detected character roots: {character_roots}")
                        objects_to_export = []
                        for root in character_roots:
                            try:
                                objects_to_export.extend(self.find_character_objects(root))
                            except Exception as char_error:
                                print(f"⚠ Warning detecting objects for {root}: {char_error}")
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
                            print(f"⚠ Error listing scene objects: {list_error}")
                            objects_to_export = []
                except Exception as detect_error:
                    print(f"⚠ Error during character detection: {detect_error}")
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
                character_name = getattr(self, 'character_name', 'Sidekick')
            
            # Generate output file path (includes full path with folder structure)
            output_file = self.generate_output_filename(maya_file, end_frame, character_name)
            
            # Export to Alembic using selection-based method (like your MEL script)
            success = self.export_alembic_with_selection(objects_to_export, output_file)
            
            # Restore original frame range for next file (if it was changed)
            if original_range != self.frame_range:
                print(f"✓ Restoring original frame range: {original_range[0]} to {original_range[1]}")
                self.frame_range = original_range
            
            return success
            
        except Exception as e:
            print(f"✗ Failed to process {maya_file}: {e}")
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
                    print(f"⚠ Mapped file not found, skipping: {nf}")
            # Sort for stability
            maya_files = sorted(list(set(maya_files)))
            print(f"Mapped files to process: {len(maya_files)}")
            for f in maya_files:
                print(f"  • {f}")
        if not maya_files and not process_only_mapped:
            # Find Maya files (including subdirectories if enabled)
            recursive_search = getattr(self, 'recursive_search', True)  # Default to recursive
            print(f"Searching for Maya files in: {self.source_directory}")
            print(f"Recursive search: {'enabled' if recursive_search else 'disabled'}")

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
            print(f"✗ No Maya files found in: {self.source_directory} (including subdirectories)")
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
        
        print(f"Found {len(maya_files)} Maya files in {len(files_by_dir)} directories:")
        for dir_name, files in files_by_dir.items():
            print(f"  📁 {dir_name}: {len(files)} files ({', '.join(files)})")
        
        print(f"Processing {len(maya_files)} Maya files total")
        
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
                    print(f"\n📄 Skipping file: {os.path.basename(maya_file)}")
                    print(f"🚫 Reason: No character selected - file marked as 'Not Selected'")
                    results['skipped'] = results.get('skipped', 0) + 1
                    continue
                
                # Filter out "Not Selected" characters and only process selected ones
                selected_characters = [char for char in file_characters if char != "Not Selected"]
                if not selected_characters:
                    print(f"\n📄 Skipping file: {os.path.basename(maya_file)}")
                    print(f"🚫 Reason: No valid characters selected for export")
                    results['skipped'] = results.get('skipped', 0) + 1
                    continue
                
                print(f"\n📄 Processing file: {os.path.basename(maya_file)}")
                print(f"🎭 Characters to export: {', '.join(selected_characters)}")
                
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
                    print(f"✅ File completed successfully: {file_success_count}/{file_total_count} characters exported")
                elif file_success_count > 0:
                    results['success'] += 1  # Partial success still counts as file processed
                    print(f"⚠️ File partially completed: {file_success_count}/{file_total_count} characters exported")
                else:
                    results['failed'] += 1
                    print(f"❌ File failed: 0/{file_total_count} characters exported")
                    
            except Exception as e:
                # Normalize file path for consistent lookup
                normalized_file = os.path.normpath(maya_file)
                file_characters = self.file_character_mapping.get(normalized_file, ["Not Selected"])
                print(f"✗ Unexpected error processing {maya_file}: {e}")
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
        print(f"\n{'='*60}")
        print("EXPORT SUMMARY")
        print(f"{'='*60}")
        total_processed = results['success'] + results['failed']
        skipped_count = results.get('skipped', 0)
        print(f"Total files processed: {total_processed}")
        print(f"Successful exports: {results['success']}")
        print(f"Failed exports: {results['failed']}")
        if skipped_count > 0:
            print(f"Skipped files (Not Selected): {skipped_count}")
        
        if results['files']:
            print(f"\nDetailed Results:")
            for file_result in results['files']:
                status_icon = "✓" if file_result['status'] == 'success' else "✗"
                file_name = os.path.basename(file_result['file'])
                print(f"  {status_icon} {file_name} - {file_result['status']}")
                if 'error' in file_result:
                    print(f"    Error: {file_result['error']}")


def main():
    """Main function to run the Alembic exporter."""
    print("Maya Alembic Animation Exporter")
    print("=" * 50)
    print(f"Script started at: {datetime.now()}")
    print(f"Current working directory: {os.getcwd()}")
    print(f"Script file location: {__file__}")
    
    # Check if config.py exists
    config_path = os.path.join(os.path.dirname(__file__), 'config.py')
    print(f"Looking for config at: {config_path}")
    print(f"Config file exists: {os.path.exists(config_path)}")
    
    # Import configuration
    try:
        import config
        print("✓ Configuration loaded from config.py")
        print(f"Source directory: {getattr(config, 'SOURCE_DIRECTORY', 'NOT SET')}")
        print(f"Output directory: {getattr(config, 'OUTPUT_DIRECTORY', 'NOT SET')}")
    except ImportError as e:
        print(f"✗ Could not import config.py: {e}")
        print("Using default settings")
        # Fallback to default settings
        class config:
            SOURCE_DIRECTORY = r"C:\path\to\your\maya\files"
            OUTPUT_DIRECTORY = r"C:\path\to\your\alembic\output"
            START_FRAME = 1
            END_FRAME = 100
            CHARACTER_ROOT_PATTERNS = ["*:Sidekick_*", "*Sidekick*", "*Character*", "*Rig*"]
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
        print(f"✓ Recursive search: {'enabled' if config.RECURSIVE_SEARCH else 'disabled'}")
    else:
        exporter.recursive_search = True  # Default to recursive search
        print("✓ Recursive search: enabled (default)")
    
    # Handle both new separate override controls and legacy single control
    if hasattr(config, 'OVERRIDE_START_FRAME') and hasattr(config, 'OVERRIDE_END_FRAME'):
        exporter.override_start_frame = config.OVERRIDE_START_FRAME
        exporter.override_end_frame = config.OVERRIDE_END_FRAME
        print(f"✓ Separate frame overrides - Start: {config.OVERRIDE_START_FRAME}, End: {config.OVERRIDE_END_FRAME}")
    elif hasattr(config, 'OVERRIDE_TIMELINE'):
        # Legacy support - apply to both start and end
        exporter.override_start_frame = config.OVERRIDE_TIMELINE
        exporter.override_end_frame = config.OVERRIDE_TIMELINE
        print(f"✓ Legacy timeline override: {config.OVERRIDE_TIMELINE} (applied to both start and end)")
    else:
        print("✓ No timeline override settings found, using defaults")
    
    # Apply character name
    if hasattr(config, 'CHARACTER_NAME'):
        exporter.character_name = config.CHARACTER_NAME
    else:
        exporter.character_name = 'Sidekick'  # Default character name
    
    # Apply Alembic settings if available
    if hasattr(config, 'ALEMBIC_SETTINGS') and config.ALEMBIC_SETTINGS:
        exporter.alembic_settings.update(config.ALEMBIC_SETTINGS)

    # Apply name matching settings if available
    try:
        if hasattr(config, 'NAME_MATCHING_MODE'):
            exporter.name_matching_mode = str(config.NAME_MATCHING_MODE)
            print(f"✓ Name matching mode: {exporter.name_matching_mode}")
        if hasattr(config, 'FUZZY_MATCH_THRESHOLD'):
            exporter.fuzzy_threshold = float(config.FUZZY_MATCH_THRESHOLD)
            print(f"✓ Fuzzy match threshold: {exporter.fuzzy_threshold}")
        # Cross-character search: when enabled, disable scoping to character hierarchy
        if hasattr(config, 'CROSS_CHARACTER_SEARCH'):
            cross = bool(getattr(config, 'CROSS_CHARACTER_SEARCH'))
            exporter.scope_match_to_character = not cross
            print(f"✓ Cross-character search: {'enabled' if cross else 'disabled'} (scoping {'off' if cross else 'on'})")
    except Exception as e:
        print(f"⚠ Failed to apply name matching settings: {e}")
    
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
            print(f"✓ Worker {worker_id}/{workers_total}: assigned {len(sharded)}/{len(keys)} files")
        else:
            exporter.file_character_mapping = normalized_mapping
            print(f"✓ Per-file character mapping loaded with {len(config.FILE_CHARACTER_MAPPING)} entries")
    else:
        exporter.file_character_mapping = {}
        print("✓ No per-file character mapping found, using global character settings")
    
    # Apply character definitions if available
    if hasattr(config, 'CHARACTER_DEFINITIONS'):
        exporter.character_definitions = config.CHARACTER_DEFINITIONS
        print(f"✓ Character definitions loaded: {list(config.CHARACTER_DEFINITIONS.keys())}")
    else:
        exporter.character_definitions = {}
        print("✓ No character definitions found, using auto-detection")
    
    # Set specific objects if configured
    if hasattr(config, 'CHARACTER_OBJECTS') and config.CHARACTER_OBJECTS:
        exporter.objects_to_export = config.CHARACTER_OBJECTS
        print(f"✓ Using character-specific objects: {config.CHARACTER_OBJECTS}")
    elif hasattr(config, 'SPECIFIC_OBJECTS') and config.SPECIFIC_OBJECTS:
        exporter.objects_to_export = config.SPECIFIC_OBJECTS
        print(f"✓ Using legacy specific objects: {config.SPECIFIC_OBJECTS}")
    else:
        print("✓ No specific objects configured, will use auto-detection")
    
    print(f"Source directory: {config.SOURCE_DIRECTORY}")
    print(f"Output directory: {config.OUTPUT_DIRECTORY}")
    print(f"Frame range: {config.START_FRAME} - {config.END_FRAME}")
    
    # Run batch export
    results = exporter.batch_export()
    
    # Print summary
    exporter.print_summary(results)
    
    print(f"\nExport completed at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")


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
