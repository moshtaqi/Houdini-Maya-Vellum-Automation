"""
Maya Alembic Exporter GUI
=========================

A user-friendly GUI interface for the Maya Alembic Exporter.
Allows easy configuration of export settings and batch processing.

Requirements:
- PyQt6
- Maya 2018 or later (with Alembic plugin)
- Python 3.x
"""

import sys
import os
import json
import tempfile
from datetime import datetime
from pathlib import Path
import subprocess
import time

MAYA_PATH_OVERRIDE = os.environ.get("MAYA_PATH")
DEFAULT_MAYA_BIN = MAYA_PATH_OVERRIDE or r"C:\Program Files\Autodesk\Maya2020\bin"

try:
    from PyQt6.QtWidgets import (
        QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
        QGridLayout, QLabel, QLineEdit, QPushButton, QTextEdit, QCheckBox,
        QSpinBox, QGroupBox, QFileDialog, QProgressBar, QTabWidget,
    QListWidget, QListWidgetItem, QMessageBox, QComboBox, QFrame,
    QInputDialog, QTableWidget, QTableWidgetItem, QAbstractItemView,
    QHeaderView, QMenu, QScrollArea, QDialog, QDialogButtonBox, QSplitter
    )
    from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer, QEvent, QObject
    from PyQt6.QtWidgets import QAbstractSpinBox
    from PyQt6.QtGui import QFont
except ImportError:
    print("Error: PyQt6 not found. Please install PyQt6:")
    print("pip install PyQt6")
    sys.exit(1)

# The shared design system lives at the repository root. Appearance is defined
# there and only there: this file names its widgets and never colours them.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ui import theme as T  # noqa: E402
from ui.widgets import (  # noqa: E402
    Tag,
    attach_empty_state,
    configure_table,
    fixed_column,
    hrule,
    status_cell,
)

PAGE_MARGIN = T.PAGE_MARGIN
GAP = T.SPACE_3
LABEL_COLUMN = 118


def field_label(text, tip=""):
    """A right-hand-column form label."""
    label = QLabel(text)
    label.setObjectName("fieldLabel")
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    if tip:
        label.setToolTip(tip)
    return label


def path_edit(placeholder=""):
    """A line edit for a filesystem path.

    Mono, because these are read token by token when a share is wrong, and
    self-tooltipping, because a production path is longer than any field it
    will ever fit in.
    """
    edit = QLineEdit()
    edit.setProperty("role", "path")
    edit.setPlaceholderText(placeholder)
    edit.textChanged.connect(lambda value, e=edit: e.setToolTip(value or e.placeholderText()))
    return edit


def field_hint(text):
    """A caption that explains a control without repeating its label."""
    label = QLabel(text)
    label.setObjectName("hint")
    label.setWordWrap(True)
    return label


def cell_tag(table, row, column):
    """The :class:`Tag` inside a status cell, or ``None``."""
    holder = table.cellWidget(row, column)
    return getattr(holder, "tag", None)


def cell_tone(table, row, column):
    """The tone of a status cell -- ``ok``, ``danger``, ``running``, ..."""
    tag = cell_tag(table, row, column)
    return tag.property("tone") if tag is not None else None

class ExportWorker(QThread):
    """Worker thread for running the Maya export process using run_exporter.bat"""
    
    progress_updated = pyqtSignal(str)
    export_finished = pyqtSignal(bool, str)
    file_processed = pyqtSignal(str, bool, str)
    # Structured per-file details for table population
    detailed_result = pyqtSignal(object)
    # Progress updates for percentage tracking
    progress_changed = pyqtSignal(str, str, int)  # file, character, percentage
    
    def __init__(self, gui_instance, worker_id: int = 1, extra_env: dict | None = None):
        super().__init__()
        self.gui = gui_instance
        self.worker_id = worker_id
        self.extra_env = extra_env or {}
        # Track context for richer Results entries
        self._current_file = None
        self._current_character = None
        # Snapshot of file at the moment a character export starts; used for the next RESULT
        self._file_for_pending_result = None
        self._last_objects_line = None  # raw list line
        self._last_objects_count = None
        self._current_output_file = None
        
    def run(self):
        """Run the export process by calling run_exporter.bat"""
        try:
            # First, save current GUI settings to config.py
            self.progress_updated.emit("Saving settings to config.py...")
            self.gui.save_settings_sync()  # Save settings synchronously
            
            # Get the batch file path
            batch_file = os.path.join(os.path.dirname(__file__), 'run_exporter.bat')
            
            if not os.path.exists(batch_file):
                self.export_finished.emit(False, f"Batch file not found: {batch_file}")
                return
                
            self.progress_updated.emit(f"[W{self.worker_id}] Starting Maya export process via run_exporter.bat...")
            self.progress_updated.emit(f"[W{self.worker_id}] A command window will open to show Maya's progress...")
            
            # Run the batch file with visible command window
            import subprocess
            env = os.environ.copy()
            if self.extra_env:
                env.update(self.extra_env)
            process = subprocess.Popen(
                batch_file,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,  # Combine stderr with stdout
                text=True,
                encoding='utf-8',
                errors='replace',
                cwd=os.path.dirname(__file__),
                shell=True,
                creationflags=subprocess.CREATE_NEW_CONSOLE if hasattr(subprocess, 'CREATE_NEW_CONSOLE') else 0,
                env=env,
            )
            
            # Monitor output from the hidden process
            saw_completion = False
            last_output_ts = time.time()
            while True:
                output = process.stdout.readline()
                if output == '' and process.poll() is not None:
                    break
                if output:
                    line = output.strip()
                    if line:  # Only emit non-empty lines
                        self.progress_updated.emit(f"[W{self.worker_id}] {line}")
                        last_output_ts = time.time()

                        # Track file and character context from exporter banners
                        if line.startswith("Processing: "):
                            # Example: Processing: SQ11_A_Shot01_01.mb
                            self._current_file = line.replace("Processing: ", "").strip()
                        elif line.strip().startswith("🎯 Exporting character:") or "Exporting character:" in line:
                            # Handles both emoji and plain text
                            parts = line.split(":", 1)
                            if len(parts) > 1:
                                self._current_character = parts[1].strip()
                                # Snapshot the file at the time this export begins
                                self._file_for_pending_result = self._current_file
                                # Reset last objects tracking for clean per-character parse
                                self._last_objects_line = None
                                self._last_objects_count = None
                        
                        # Parse progress updates
                        elif line.startswith("PROGRESS: "):
                            # Format: PROGRESS: FILE=<basename> | CHAR=<name> | PCT=<0-100>
                            try:
                                parts = line.replace("PROGRESS: ", "").split(" | ")
                                file_part = next((p for p in parts if p.startswith("FILE=")), "")
                                char_part = next((p for p in parts if p.startswith("CHAR=")), "")
                                pct_part = next((p for p in parts if p.startswith("PCT=")), "")
                                
                                file_name = file_part.replace("FILE=", "").strip()
                                char_name = char_part.replace("CHAR=", "").strip()
                                percentage = int(pct_part.replace("PCT=", "").strip())
                                
                                self.progress_changed.emit(file_name, char_name, percentage)
                            except Exception:
                                pass

                        # Capture concise exported objects summary
                        if line.startswith("EXPORTED_OBJECTS:"):
                            try:
                                # Format: EXPORTED_OBJECTS: <count> | obj1, obj2, ...
                                payload = line.split(":", 1)[1].strip()
                                count_str, list_str = payload.split("|", 1)
                                self._last_objects_count = int(count_str.strip())
                                self._last_objects_line = list_str.strip()
                            except Exception:
                                self._last_objects_line = None
                                self._last_objects_count = None

                        # Final result marker
                        if line.startswith("RESULT: "):
                            # RESULT: SUCCESS | FILE: name.abc | OBJECTS: N
                            success = "SUCCESS" in line
                            # Extract output file from RESULT line
                            self._current_output_file = None
                            try:
                                parts = [p.strip() for p in line.replace("RESULT:", "").split("|")]
                                for p in parts:
                                    if p.strip().startswith("FILE:"):
                                        self._current_output_file = p.split(":", 1)[1].strip()
                                        break
                            except Exception:
                                self._current_output_file = None
                            # Assemble a descriptive message for Results tab
                            # Prefer the snapshot taken when export started, fall back to current
                            file_disp = self._file_for_pending_result or self._current_file or "Unknown file"
                            char_disp = self._current_character or "Character"
                            count_disp = self._last_objects_count if self._last_objects_count is not None else "?"
                            # Emit a composed message
                            if self._last_objects_line:
                                msg = f"{file_disp} | {char_disp} | Exported {count_disp} objects | Objects: {self._last_objects_line}"
                            else:
                                msg = f"{file_disp} | {char_disp} | Exported {count_disp} objects"
                            self.file_processed.emit(file_disp, success, f"[W{self.worker_id}] {msg}")
                            # Also add a concise per-character success line to the console/list
                            if success:
                                short = self._current_output_file or "(no file)"
                                self.file_processed.emit(file_disp, True, f"[W{self.worker_id}] {char_disp} \u2013 {short}")
                            # Also emit structured payload for table consumers
                            try:
                                objects_list = []
                                if self._last_objects_line:
                                    objects_list = [s.strip() for s in self._last_objects_line.split(",") if s.strip()]
                                payload = {
                                    "maya_file": file_disp,
                                    "character": char_disp,
                                    "object_count": self._last_objects_count if isinstance(self._last_objects_count, int) else None,
                                    "objects": objects_list,
                                    "success": success,
                                    "output_file": self._current_output_file,
                                    "worker": f"W{self.worker_id}",
                                }
                                self.detailed_result.emit(payload)
                            except Exception:
                                # Non-fatal if structured emit fails
                                pass
                            finally:
                                # Clear snapshot once consumed
                                self._file_for_pending_result = None
                                # Also clear last objects tracking after emitting a row
                                self._last_objects_line = None
                                self._last_objects_count = None
                        # Detect exporter completion banners to avoid dangling console windows
                        if "EXPORT SUMMARY" in line or line.startswith("Export completed at:") or "Export process completed successfully" in line:
                            saw_completion = True
                            
                            # If we see the final success message, break immediately
                            if "Export process completed successfully" in line:
                                break
                else:
                        # No output line; if we've seen completion marker and it's been quiet for a bit, break
                        if saw_completion and (time.time() - last_output_ts) > 1.0:
                            break                        # Parse file processing results
                        if "✓ Export successful:" in line:
                            # We'll emit a richer entry on RESULT marker; skip to avoid duplicates
                            pass
                        elif "✗" in line and ("export" in line.lower() or "failed" in line.lower()):
                            self.file_processed.emit("Unknown", False, line)
                        elif "- success" in line:
                            # Skip; wait for RESULT marker which carries object details
                            pass
                        elif "- failed" in line or "✗" in line:
                            filename = line.split(" - ")[0].replace("✗ ", "")
                            error_msg = line.split(" - ", 1)[1] if " - " in line else "Export failed"
                            self.file_processed.emit(filename, False, error_msg)
                            
            # Ensure process terminates; if exporter summary seen but process still running, force close politely
            try:
                if process.poll() is None:
                    if saw_completion:
                        # Give it a moment to exit cleanly
                        try:
                            process.wait(timeout=5)
                        except Exception:
                            try:
                                process.terminate()
                            except Exception:
                                pass
                            try:
                                process.wait(timeout=3)
                            except Exception:
                                pass
                    else:
                        # No summary; wait briefly for normal exit
                        process.wait(timeout=2)
            except Exception:
                pass

            # Get final result
            return_code = process.poll()
            
            # Check for successful completion indicators in output
            success = return_code == 0
            
            # If return code suggests failure, check if we actually saw success markers
            if not success and saw_completion:
                # If we saw completion markers like "Export process completed successfully", 
                # treat it as success regardless of return code
                success = True

            # Don't block on the extra debug console; it exits on its own (/c)
            
            if success:
                self.export_finished.emit(True, "Export completed successfully!")
            else:
                error_msg = "Export process finished with errors or was terminated; see console for details"
                self.export_finished.emit(False, error_msg)
                
        except Exception as e:
            print(f"[WORKER-{self.worker_id}] Exception in run: {e}")
            self.export_finished.emit(False, f"Error during export: {str(e)}")

class MayaAlembicExporterGUI(QMainWindow):
    """Main GUI application for Maya Alembic Exporter"""
    
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Maya Alembic Exporter")
        self.setGeometry(100, 100, 900, 700)
        
        # Load current config
        self.config_data = self.load_config()

        # Small helper: event filter to disable mouse wheel changing values on spin widgets
        class _NoWheelFilter(QObject):
            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.Wheel:
                    return True  # block wheel
                return False

        self._no_wheel_filter = _NoWheelFilter()

        self.init_ui()
        self.load_settings()
        
    def init_ui(self):
        """Build the three-step workspace.

        The Command Deck shell embeds this widget and supplies the page title,
        the run controls and the step switcher, so nothing here draws chrome of
        its own. Run standalone it still works: the tab bar is visible and the
        status line sits at the foot of the window.
        """
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        tab_widget = QTabWidget()
        tab_widget.setObjectName("workspaceTabs")
        main_layout.addWidget(tab_widget, 1)

        tab_widget.addTab(self.create_settings_tab(), "Configure")
        tab_widget.addTab(self.create_export_tab(), "Shot queue")
        tab_widget.addTab(self.create_results_tab(), "Results")

        # Live feedback. The shell lifts this into its guide bar; standalone it
        # stays here as the window's status line.
        self.status_label = QLabel("Scan for Maya files to begin.")
        self.status_label.setObjectName("hint")
        self.status_label.setContentsMargins(PAGE_MARGIN, 6, PAGE_MARGIN, 6)
        main_layout.addWidget(self.status_label)

    def create_settings_tab(self):
        """Everything that has to be true before a shot can be exported.

        Two columns rather than one long stack: the left column is the run
        configuration a TD sets once per show, the right column is the
        character library they edit per shot. On a 1080p workstation both fit
        without scrolling, which is the point.
        """
        tab = QWidget()

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        scroll_widget = QWidget()
        columns = QHBoxLayout(scroll_widget)
        columns.setContentsMargins(PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
        columns.setSpacing(GAP)

        left = QVBoxLayout()
        left.setSpacing(GAP)
        left.addWidget(self.create_directories_group())
        left.addWidget(self.create_maya_settings_group())
        left.addWidget(self.create_timeline_settings_group())
        left.addWidget(self.create_alembic_settings_group())
        left.addLayout(self.create_settings_buttons())
        left.addStretch(1)

        right = QVBoxLayout()
        right.setSpacing(GAP)
        right.addWidget(self.create_character_settings_group(), 1)
        right.addWidget(self.create_object_matching_group())

        columns.addLayout(left, 3)
        columns.addLayout(right, 2)

        scroll_area.setWidget(scroll_widget)

        main_layout = QVBoxLayout(tab)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(scroll_area)

        return tab

    @staticmethod
    def _group(title):
        """A section container with the shared form metrics."""
        group = QGroupBox(title)
        group.setObjectName("settingsGroup")
        layout = QGridLayout(group)
        layout.setSpacing(GAP)
        layout.setContentsMargins(T.CARD_PADDING, T.SPACE_3, T.CARD_PADDING, T.CARD_PADDING)
        layout.setColumnMinimumWidth(0, LABEL_COLUMN)
        layout.setColumnStretch(0, 0)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(2, 0)
        return group, layout

    def create_directories_group(self):
        """Where scenes are read from and where caches are written to."""
        group, layout = self._group("Directories")

        layout.addWidget(field_label("Source folder"), 0, 0)
        self.source_dir_edit = path_edit("Folder containing the shot .ma / .mb files")
        layout.addWidget(self.source_dir_edit, 0, 1)
        source_browse_btn = QPushButton("Browse")
        source_browse_btn.clicked.connect(self.browse_source_dir)
        layout.addWidget(source_browse_btn, 0, 2)

        layout.addWidget(field_label("Output folder"), 1, 0)
        self.output_dir_edit = path_edit("Folder to write the extracted .abc files into")
        layout.addWidget(self.output_dir_edit, 1, 1)
        output_browse_btn = QPushButton("Browse")
        output_browse_btn.clicked.connect(self.browse_output_dir)
        layout.addWidget(output_browse_btn, 1, 2)

        layout.addWidget(
            field_hint("The output folder is what the Houdini stage reads as its Alembic input."),
            2, 1, 1, 2,
        )

        self.recursive_search_check = QCheckBox("Search subfolders")
        self.recursive_search_check.setChecked(True)
        self.recursive_search_check.setToolTip(
            "Look for Maya files in every subfolder (shot01, shot02, ...) "
            "rather than the top level only"
        )
        self.recursive_search_check.stateChanged.connect(self.on_recursive_search_changed)
        layout.addWidget(self.recursive_search_check, 3, 1, 1, 2)

        return group
    def create_maya_settings_group(self):
        """Which Maya install the export workers are launched from."""
        group, layout = self._group("Maya runtime")

        layout.addWidget(field_label("Installation"), 0, 0)
        self.maya_path_edit = path_edit()
        self.maya_path_edit.setText(DEFAULT_MAYA_BIN)
        layout.addWidget(self.maya_path_edit, 0, 1)
        maya_browse_btn = QPushButton("Browse")
        maya_browse_btn.clicked.connect(self.browse_maya_path)
        layout.addWidget(maya_browse_btn, 0, 2)

        layout.addWidget(
            field_hint(
                "The bin folder holding mayapy.exe. Every export worker starts from here, "
                "so changing it changes the Maya version that runs."
            ),
            1, 1, 1, 2,
        )

        return group
    def create_timeline_settings_group(self):
        """Which frame range each shot is exported over."""
        group, layout = self._group("Timeline")
        layout.setColumnMinimumWidth(0, LABEL_COLUMN)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(2, 0)
        layout.setColumnStretch(3, 1)

        self.use_timeline_check = QCheckBox("Read the frame range from each Maya file")
        self.use_timeline_check.setChecked(True)
        self.use_timeline_check.toggled.connect(self.on_timeline_toggle)
        layout.addWidget(self.use_timeline_check, 0, 0, 1, 4)

        layout.addWidget(
            field_hint("Turn this off to export every shot over the manual range below."),
            1, 0, 1, 4,
        )

        layout.addWidget(field_label("Start frame"), 2, 0)
        self.start_frame_spin = QSpinBox()
        self.start_frame_spin.setRange(-10000, 10000)
        self.start_frame_spin.setValue(1)
        self.start_frame_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.start_frame_spin.installEventFilter(self._no_wheel_filter)
        layout.addWidget(self.start_frame_spin, 2, 1)

        end_label = field_label("End frame")
        end_label.setContentsMargins(T.SPACE_3, 0, 0, 0)
        layout.addWidget(end_label, 2, 2)
        self.end_frame_spin = QSpinBox()
        self.end_frame_spin.setRange(-10000, 10000)
        self.end_frame_spin.setValue(100)
        self.end_frame_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.end_frame_spin.installEventFilter(self._no_wheel_filter)
        layout.addWidget(self.end_frame_spin, 2, 3)

        overrides = QHBoxLayout()
        overrides.setSpacing(T.SPACE_5)
        self.override_start_frame_check = QCheckBox("Override start")
        self.override_start_frame_check.setToolTip(
            "Use the manual start frame even when the range is detected"
        )
        self.override_start_frame_check.toggled.connect(self.on_frame_override_toggle)
        self.override_end_frame_check = QCheckBox("Override end")
        self.override_end_frame_check.setToolTip(
            "Use the manual end frame even when the range is detected"
        )
        self.override_end_frame_check.toggled.connect(self.on_frame_override_toggle)
        overrides.addWidget(self.override_start_frame_check)
        overrides.addWidget(self.override_end_frame_check)
        overrides.addStretch(1)
        layout.addLayout(overrides, 3, 0, 1, 4)

        return group
    def create_character_settings_group(self):
        """The character library: who exists, and which meshes each one owns.

        This is the panel a TD actually lives in, so it gets its own column and
        the object list gets the vertical space. The object names are shown in
        the mono face because they are Maya node paths, read one token at a
        time when a namespace is wrong.
        """
        group, layout = self._group("Character library")
        layout.setColumnMinimumWidth(0, 0)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 0)

        picker = QHBoxLayout()
        picker.setSpacing(T.SPACE_2)
        self.character_combo = QComboBox()
        self.character_combo.setToolTip("Pick the character to inspect or edit")
        self.populate_character_dropdown()
        self.character_combo.currentTextChanged.connect(self.on_character_changed)
        picker.addWidget(self.character_combo, 1)

        self.delete_character_btn = QPushButton("Delete")
        self.delete_character_btn.setObjectName("quietDanger")
        self.delete_character_btn.setToolTip("Delete the selected custom character")
        self.delete_character_btn.clicked.connect(self.delete_custom_character)
        picker.addWidget(self.delete_character_btn)
        layout.addLayout(picker, 0, 0, 1, 2)

        layout.addWidget(hrule(), 1, 0, 1, 2)

        name_row = QHBoxLayout()
        name_row.setSpacing(T.SPACE_2)
        name_row.addWidget(field_label("Name"))
        self.character_name_edit = QLineEdit()
        self.character_name_edit.setText("Sidekick")
        self.character_name_edit.setToolTip(
            "Also the HIP template name Houdini will look for: Name.hip"
        )
        name_row.addWidget(self.character_name_edit, 1)
        self.save_character_btn = QPushButton("Save")
        self.save_character_btn.setObjectName("primary")
        self.save_character_btn.setToolTip("Write this character into maya/config.py")
        self.save_character_btn.clicked.connect(self.save_custom_character)
        name_row.addWidget(self.save_character_btn)
        layout.addLayout(name_row, 2, 0, 1, 2)

        layout.addWidget(
            field_hint(
                "The name is the handoff key: Houdini matches it against "
                "Templates/Name.hip, case-insensitively."
            ),
            3, 0, 1, 2,
        )

        objects_head = QHBoxLayout()
        objects_head.setSpacing(T.SPACE_2)
        objects_head.addWidget(field_label("Objects to export"))
        self.character_objects_count = QLabel("")
        self.character_objects_count.setObjectName("muted")
        objects_head.addWidget(self.character_objects_count)
        objects_head.addStretch(1)

        self.add_object_btn = QPushButton("Add")
        self.add_object_btn.setToolTip("Add a Maya object to this character")
        self.add_object_btn.clicked.connect(self.add_character_object)
        objects_head.addWidget(self.add_object_btn)

        self.edit_object_btn = QPushButton("Edit")
        self.edit_object_btn.setToolTip("Rename the selected object")
        self.edit_object_btn.clicked.connect(self.edit_selected_object)
        objects_head.addWidget(self.edit_object_btn)

        self.remove_object_btn = QPushButton("Remove")
        self.remove_object_btn.setToolTip("Remove the selected object")
        self.remove_object_btn.clicked.connect(self.remove_character_object)
        objects_head.addWidget(self.remove_object_btn)

        self.clear_objects_btn = QPushButton("Clear")
        self.clear_objects_btn.setToolTip("Remove every object from this character")
        self.clear_objects_btn.clicked.connect(self.clear_character_objects)
        objects_head.addWidget(self.clear_objects_btn)
        layout.addLayout(objects_head, 4, 0, 1, 2)

        self.character_objects_list = QListWidget()
        self.character_objects_list.setProperty("role", "mono")
        self.character_objects_list.setMinimumHeight(170)
        self.character_objects_list.setMaximumHeight(330)
        self.character_objects_list.itemDoubleClicked.connect(self.edit_character_object)
        self.character_objects_list.currentRowChanged.connect(
            lambda _: self.update_character_toolbar_state()
        )
        self.character_objects_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.character_objects_list.customContextMenuRequested.connect(
            self.show_character_list_context_menu
        )
        self.character_objects_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.character_objects_list.setUniformItemSizes(True)
        layout.addWidget(self.character_objects_list, 5, 0, 1, 2)
        layout.setRowStretch(5, 1)

        self.update_character_toolbar_state()

        return group

    def create_object_matching_group(self):
        """How a character's object names are resolved against a scene.

        Separate from the library because these are show-wide rules, not part
        of any one character -- and because burying them under a long object
        list is how they end up never being looked at.
        """
        group, layout = self._group("Object matching")
        layout.setColumnMinimumWidth(0, 0)
        layout.setColumnStretch(0, 1)

        self.auto_detect_check = QCheckBox("Auto-detect objects in the scene")
        self.auto_detect_check.setChecked(True)
        self.auto_detect_check.setToolTip(
            "Find the character's meshes by name rather than relying only on the saved list"
        )
        layout.addWidget(self.auto_detect_check, 0, 0)

        match_row = QHBoxLayout()
        match_row.setSpacing(T.SPACE_2)
        match_row.addWidget(field_label("Match mode"))
        self.name_matching_combo = QComboBox()
        self.name_matching_combo.addItems(["exact", "normalized", "fuzzy"])
        self.name_matching_combo.setCurrentText("exact")
        self.name_matching_combo.setToolTip(
            "exact: names must match verbatim\n"
            "normalized: ignore case, separators and namespace noise\n"
            "fuzzy: accept the closest name above the threshold"
        )
        match_row.addWidget(self.name_matching_combo, 1)

        match_row.addSpacing(T.SPACE_3)
        match_row.addWidget(field_label("Fuzzy threshold"))
        self.fuzzy_threshold_spin = QSpinBox()
        self.fuzzy_threshold_spin.setRange(0, 100)
        self.fuzzy_threshold_spin.setValue(80)
        self.fuzzy_threshold_spin.setSuffix(" %")
        self.fuzzy_threshold_spin.setFixedWidth(84)
        self.fuzzy_threshold_spin.setToolTip("How close a fuzzy match has to be to count")
        self.fuzzy_threshold_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.fuzzy_threshold_spin.installEventFilter(self._no_wheel_filter)
        match_row.addWidget(self.fuzzy_threshold_spin)
        layout.addLayout(match_row, 1, 0)

        self.cross_character_check = QCheckBox("Allow matches outside the selected character")
        self.cross_character_check.setToolTip(
            "On, name matching may pick nodes from another character's hierarchy.\n"
            "Off, matches stay scoped to the selected character, which avoids leakage."
        )
        layout.addWidget(self.cross_character_check, 2, 0)

        layout.addWidget(
            field_hint(
                "Leave cross-character matching off unless a prop lives outside the "
                "character namespace; it is the usual cause of a shot exporting "
                "someone else's geometry."
            ),
            3, 0,
        )

        return group
    def create_alembic_settings_group(self):
        """Flags passed straight through to AbcExport."""
        group, layout = self._group("Alembic export")
        layout.setColumnMinimumWidth(0, 0)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(2, 0)

        self.write_visibility_check = QCheckBox("Write visibility")
        self.write_visibility_check.setChecked(True)
        layout.addWidget(self.write_visibility_check, 0, 0)

        self.write_colors_check = QCheckBox("Write colour sets")
        self.write_colors_check.setChecked(True)
        layout.addWidget(self.write_colors_check, 0, 1)

        self.write_facesets_check = QCheckBox("Write face sets")
        self.write_facesets_check.setChecked(True)
        layout.addWidget(self.write_facesets_check, 1, 0)

        self.write_uvs_check = QCheckBox("Write UVs")
        self.write_uvs_check.setChecked(True)
        layout.addWidget(self.write_uvs_check, 1, 1)

        self.whole_frame_geo_check = QCheckBox("Whole frame geometry")
        self.whole_frame_geo_check.setChecked(True)
        layout.addWidget(self.whole_frame_geo_check, 2, 0)

        self.world_space_check = QCheckBox("World space")
        self.world_space_check.setChecked(True)
        layout.addWidget(self.world_space_check, 2, 1)

        layout.addWidget(hrule(), 3, 0, 1, 3)

        step_row = QHBoxLayout()
        step_row.setSpacing(T.SPACE_2)
        step_row.addWidget(field_label("Sample step"))
        self.step_size_spin = QSpinBox()
        self.step_size_spin.setRange(1, 10)
        self.step_size_spin.setValue(1)
        self.step_size_spin.setFixedWidth(72)
        self.step_size_spin.setToolTip("Frames between Alembic samples; 1 writes every frame")
        self.step_size_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.step_size_spin.installEventFilter(self._no_wheel_filter)
        step_row.addWidget(self.step_size_spin)
        step_row.addStretch(1)
        layout.addLayout(step_row, 4, 0, 1, 3)

        return group
    def create_settings_buttons(self):
        """Persist, reload, or reset the whole configuration."""
        button_layout = QHBoxLayout()
        button_layout.setSpacing(T.SPACE_2)
        button_layout.setContentsMargins(0, T.SPACE_1, 0, 0)

        save_btn = QPushButton("Save settings")
        save_btn.setObjectName("primary")
        save_btn.setToolTip("Write the current configuration to maya/config.py")
        save_btn.clicked.connect(self.save_settings)
        button_layout.addWidget(save_btn)

        load_btn = QPushButton("Reload")
        load_btn.setToolTip("Discard unsaved edits and reload maya/config.py")
        load_btn.clicked.connect(self.load_settings)
        button_layout.addWidget(load_btn)

        reset_btn = QPushButton("Reset to defaults")
        reset_btn.clicked.connect(self.reset_settings)
        button_layout.addWidget(reset_btn)

        button_layout.addStretch(1)
        return button_layout
    def create_export_tab(self):
        """The shot queue: one row per Maya file, with its character assignments."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
        layout.setSpacing(T.SPACE_2)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(T.SPACE_2)

        scan_btn = QPushButton("Scan for Maya files")
        scan_btn.setToolTip("Rebuild the queue from the source folder")
        scan_btn.clicked.connect(self.scan_maya_files)
        toolbar.addWidget(scan_btn)

        self.import_list_btn = QPushButton("Import assignments")
        self.import_list_btn.clicked.connect(self.import_character_list)
        self.import_list_btn.setToolTip(
            "Read character assignments from a text file\n"
            "Format: Shot11:Sidekick, or Shot26:Hero,Sidekick"
        )
        toolbar.addWidget(self.import_list_btn)

        self.export_list_btn = QPushButton("Export assignments")
        self.export_list_btn.clicked.connect(self.export_character_list)
        self.export_list_btn.setToolTip("Write the current assignments out to a text file")
        toolbar.addWidget(self.export_list_btn)

        toolbar.addStretch(1)

        self.delete_selected_btn = QPushButton("Remove selected")
        self.delete_selected_btn.clicked.connect(self.delete_selected_files)
        self.delete_selected_btn.setEnabled(False)
        self.delete_selected_btn.setShortcut("Delete")
        self.delete_selected_btn.setToolTip("Drop the selected shots from the queue (Delete)")
        toolbar.addWidget(self.delete_selected_btn)

        self.clear_files_btn = QPushButton("Clear queue")
        self.clear_files_btn.setObjectName("quietDanger")
        self.clear_files_btn.clicked.connect(self.clear_all_files)
        self.clear_files_btn.setEnabled(False)
        self.clear_files_btn.setShortcut("Ctrl+Delete")
        self.clear_files_btn.setToolTip("Empty the queue (Ctrl+Delete)")
        toolbar.addWidget(self.clear_files_btn)
        layout.addLayout(toolbar)

        self.file_table = QTableWidget()
        self.file_table.setColumnCount(3)
        self.file_table.setHorizontalHeaderLabels(["Shot", "Characters to export", "Status"])
        configure_table(self.file_table, T.ROW_HEIGHT_RICH)
        self.file_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_table.customContextMenuRequested.connect(self.show_file_context_menu)

        header = self.file_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        fixed_column(self.file_table, 2, 104)
        layout.addWidget(self.file_table, 1)

        attach_empty_state(
            self.file_table,
            "The shot queue is empty",
            "Set a source folder on Configure, then scan. Every .ma and .mb file found "
            "becomes a row here.",
        )

        self.file_table.selectionModel().selectionChanged.connect(self.update_file_button_states)

        # The run controls. The Command Deck shell lifts these into its page
        # header so they stay reachable from any step; standalone they sit here.
        self.export_control_group = QGroupBox("Export control")
        self.export_control_group.setObjectName("exportControlGroup")
        export_layout = QHBoxLayout(self.export_control_group)
        export_layout.setContentsMargins(T.CARD_PADDING, T.SPACE_3, T.CARD_PADDING, T.CARD_PADDING)
        export_layout.setSpacing(T.SPACE_2)

        export_layout.addWidget(field_label("Parallel workers"))
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 8)
        self.workers_spin.setValue(1)
        self.workers_spin.setFixedWidth(72)
        self.workers_spin.setToolTip("Number of simultaneous Maya export processes")
        try:
            self.workers_spin.installEventFilter(self._no_wheel_filter)
            self.workers_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
        except Exception:
            pass
        export_layout.addWidget(self.workers_spin)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setMinimumWidth(200)
        export_layout.addWidget(self.progress_bar, 1)

        self.stop_btn = QPushButton("Stop export")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.clicked.connect(self.stop_export)
        self.stop_btn.setEnabled(False)
        export_layout.addWidget(self.stop_btn)

        self.export_btn = QPushButton("Start export")
        self.export_btn.setObjectName("primary")
        self.export_btn.clicked.connect(self.start_export)
        self.export_btn.setEnabled(False)  # until at least one row has a character
        export_layout.addWidget(self.export_btn)

        layout.addWidget(self.export_control_group)

        return tab
    def create_results_tab(self):
        """Per-character export results above, raw process output below."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
        layout.setSpacing(T.SPACE_2)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter)

        # ---- results ------------------------------------------------------
        results_group = QGroupBox("Export results")
        results_layout = QVBoxLayout(results_group)
        results_layout.setContentsMargins(T.CARD_PADDING, T.SPACE_3, T.CARD_PADDING, T.CARD_PADDING)
        results_layout.setSpacing(T.SPACE_2)

        summary_row = QHBoxLayout()
        summary_row.setSpacing(T.SPACE_2)

        # Kept for callers that still read it; the chips carry the same numbers.
        self.results_summary_label = QLabel("No results yet")
        self.results_summary_label.setObjectName("muted")
        self.results_summary_label.setVisible(False)
        summary_row.addWidget(self.results_summary_label)

        self.summary_processed_chip = Tag("Processed 0", "neutral")
        self.summary_success_chip = Tag("Succeeded 0", "neutral")
        self.summary_failed_chip = Tag("Failed 0", "neutral")
        summary_row.addWidget(self.summary_processed_chip)
        summary_row.addWidget(self.summary_success_chip)
        summary_row.addWidget(self.summary_failed_chip)
        summary_row.addStretch(1)

        clear_btn = QPushButton("Clear results")
        clear_btn.clicked.connect(self.clear_results)
        summary_row.addWidget(clear_btn)
        results_layout.addLayout(summary_row)

        self.results_table = QTableWidget(0, 7)
        self.results_table.setHorizontalHeaderLabels(
            ["Worker", "Shot", "Character", "Objects", "Detail", "Status", "Output file"]
        )
        configure_table(self.results_table, T.ROW_HEIGHT_RICH, stretch_last=True)
        hdr = self.results_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        hdr.setMinimumSectionSize(64)
        fixed_column(self.results_table, 4, 74)
        fixed_column(self.results_table, 5, 134)
        self.results_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.results_table.setSortingEnabled(True)
        results_layout.addWidget(self.results_table, 1)

        attach_empty_state(
            self.results_table,
            "No export runs yet",
            "Each character of each shot gets a row here as soon as its worker starts.",
        )

        # A flat log of the same events, kept for quick scanning. Off by default.
        legacy_row = QHBoxLayout()
        self.show_legacy_list_check = QCheckBox("Show the flat result log")
        self.show_legacy_list_check.setChecked(False)
        legacy_row.addWidget(self.show_legacy_list_check)
        legacy_row.addStretch(1)
        results_layout.addLayout(legacy_row)

        self.results_list = QListWidget()
        self.results_list.setMaximumHeight(90)
        self.results_list.setVisible(False)
        self.show_legacy_list_check.toggled.connect(self.results_list.setVisible)
        results_layout.addWidget(self.results_list)

        splitter.addWidget(results_group)

        # ---- console ------------------------------------------------------
        console_group = QGroupBox("Process output")
        console_layout = QVBoxLayout(console_group)
        console_layout.setContentsMargins(T.CARD_PADDING, T.SPACE_3, T.CARD_PADDING, T.CARD_PADDING)
        console_layout.setSpacing(T.SPACE_2)

        self.console_output = QTextEdit()
        self.console_output.setReadOnly(True)
        self.console_output.setObjectName("console")
        self.console_output.setPlaceholderText("mayapy output appears here once an export starts.")
        console_layout.addWidget(self.console_output, 1)

        console_actions = QHBoxLayout()
        console_actions.setSpacing(T.SPACE_2)
        self.console_autoscroll = QCheckBox("Follow output")
        self.console_autoscroll.setChecked(True)
        console_actions.addWidget(self.console_autoscroll)
        console_actions.addStretch(1)
        clear_console_btn = QPushButton("Clear output")
        clear_console_btn.clicked.connect(self.clear_console)
        console_actions.addWidget(clear_console_btn)
        console_layout.addLayout(console_actions)

        splitter.addWidget(console_group)
        splitter.setSizes([460, 240])

        return tab
    def add_result_row(self, payload: dict):
        """Add or update the row for one character of one shot."""
        try:
            # Sorting has to be off while cells are written, or the row moves
            # out from under us and the cells land misaligned.
            hdr = self.results_table.horizontalHeader()
            was_sorting = self.results_table.isSortingEnabled()
            sort_col = hdr.sortIndicatorSection() if was_sorting else 0
            sort_order = hdr.sortIndicatorOrder() if was_sorting else Qt.SortOrder.AscendingOrder
            if was_sorting:
                self.results_table.setSortingEnabled(False)

            worker = payload.get("worker") or ""
            maya_file = payload.get("maya_file") or ""
            character = payload.get("character") or ""
            obj_count = payload.get("object_count")
            objects = payload.get("objects") or []
            success = payload.get("success")
            output_file = payload.get("output_file") or ""

            row = self.find_result_row(maya_file, character)
            if row == -1:
                row = self.results_table.rowCount()
                self.results_table.insertRow(row)

            worker_item = QTableWidgetItem(str(worker))
            worker_item.setFont(T.mono_font())
            self.results_table.setItem(row, 0, worker_item)
            self.results_table.setItem(row, 1, QTableWidgetItem(str(maya_file)))
            self.results_table.setItem(row, 2, QTableWidgetItem(str(character)))

            count_item = QTableWidgetItem(str(obj_count if obj_count is not None else ""))
            count_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.results_table.setItem(row, 3, count_item)

            # Detail cell: a way into the exact object list. The count already
            # lives in the Objects column, so it is not repeated here.
            items_widget = QWidget()
            hl = QHBoxLayout(items_widget)
            hl.setContentsMargins(10, 0, 10, 0)
            hl.setSpacing(0)
            if objects:
                view_btn = QPushButton("View")
                view_btn.setObjectName("link")
                view_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                view_btn.setToolTip(f"List the {len(objects)} objects this export wrote")
                view_btn.setProperty("objects", objects)
                view_btn.setProperty("title", f"{maya_file} - {character}")
                view_btn.clicked.connect(
                    lambda _, b=view_btn: self.show_items_dialog(
                        b.property("title"), b.property("objects") or []
                    )
                )
                hl.addWidget(view_btn)
            else:
                empty = QLabel("--")
                empty.setObjectName("monoValue")
                hl.addWidget(empty)
            hl.addStretch(1)
            self.results_table.setCellWidget(row, 4, items_widget)

            self.results_table.setCellWidget(
                row, 5,
                status_cell("Succeeded", "ok") if success else status_cell("Failed", "danger"),
            )

            output_item = QTableWidgetItem(str(output_file))
            output_item.setFont(T.mono_font())
            output_item.setToolTip(str(output_file))
            self.results_table.setItem(row, 6, output_item)

            self.update_results_summary()

            if was_sorting:
                self.results_table.setSortingEnabled(True)
                try:
                    self.results_table.sortItems(sort_col, sort_order)
                except Exception:
                    pass
        except Exception as e:
            # Non-fatal; the same event is still in the flat log and console.
            self.console_output.append(f"Warning: failed to add row to results table: {e}")

    def find_result_row(self, maya_file, character):
        """Row index for this shot/character pair, or -1 if it has none yet."""
        wanted = f"{maya_file}|{character}"
        for row in range(self.results_table.rowCount()):
            file_item = self.results_table.item(row, 1)
            character_item = self.results_table.item(row, 2)
            if file_item and character_item:
                if f"{file_item.text()}|{character_item.text()}" == wanted:
                    return row
        return -1
    def show_items_dialog(self, title: str, items_list: list):
        """List exactly which Maya objects an export wrote."""
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Exported objects - {title}")
        v = QVBoxLayout(dlg)
        v.setContentsMargins(T.CARD_PADDING, T.CARD_PADDING, T.CARD_PADDING, T.CARD_PADDING)
        v.setSpacing(T.SPACE_3)

        info = QLabel(f"{len(items_list)} object(s)")
        info.setObjectName("muted")
        v.addWidget(info)

        lw = QListWidget()
        lw.setProperty("role", "mono")
        for it in items_list:
            lw.addItem(it)
        v.addWidget(lw, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(dlg.reject)
        btns.accepted.connect(dlg.accept)
        v.addWidget(btns)
        dlg.resize(560, 420)
        dlg.exec()
    def update_results_summary(self):
        """Recount the result chips from the table itself."""
        total = self.results_table.rowCount()
        succeeded, failed = self.result_counts()

        self.results_summary_label.setText(
            f"Processed: {total} - Succeeded: {succeeded} - Failed: {failed}"
        )
        if hasattr(self, "summary_processed_chip"):
            self.summary_processed_chip.set_state(f"Processed {total}", "neutral")
        if hasattr(self, "summary_success_chip"):
            self.summary_success_chip.set_state(
                f"Succeeded {succeeded}", "ok" if succeeded else "neutral"
            )
        if hasattr(self, "summary_failed_chip"):
            self.summary_failed_chip.set_state(
                f"Failed {failed}", "danger" if failed else "neutral"
            )

    def result_counts(self):
        """(succeeded, failed) across the results table."""
        succeeded = 0
        failed = 0
        for row in range(self.results_table.rowCount()):
            tone = cell_tone(self.results_table, row, 5)
            if tone == "ok":
                succeeded += 1
            elif tone == "danger":
                failed += 1
        return succeeded, failed

    def export_result_rows(self):
        """The results table flattened for the shell's delivery view.

        Yields ``(shot, character, status, tone, output)`` so the Review page
        can mirror this table without reaching into its cell widgets.
        """
        rows = []
        for row in range(self.results_table.rowCount()):
            shot_item = self.results_table.item(row, 1)
            character_item = self.results_table.item(row, 2)
            output_item = self.results_table.item(row, 6)
            tag = cell_tag(self.results_table, row, 5)
            rows.append((
                shot_item.text() if shot_item else "",
                character_item.text() if character_item else "",
                tag.text() if tag else "Pending",
                (tag.property("tone") if tag else "neutral") or "neutral",
                output_item.text() if output_item else "",
            ))
        return rows

    def assigned_row_count(self):
        """How many queued shots have at least one real character assigned."""
        assigned = 0
        for row in range(self.file_table.rowCount()):
            characters = self.row_characters(row)
            if any(name != "Not Selected" for name in characters):
                assigned += 1
        return assigned

    def row_characters(self, row):
        """The character names currently shown on a queue row."""
        characters = []
        characters_widget = self.file_table.cellWidget(row, 1)
        if not characters_widget:
            return characters
        layout = characters_widget.layout()
        if not layout:
            return characters
        for index in range(layout.count()):
            widget = layout.itemAt(index).widget()
            if not widget or widget.objectName() == "characterAddButton":
                continue
            child_layout = widget.layout()
            if child_layout and child_layout.count() > 0:
                label = child_layout.itemAt(0).widget()
                if isinstance(label, QLabel):
                    characters.append(label.text())
        return characters
    def on_timeline_toggle(self, checked):
        """Handle timeline detection toggle"""
        # When auto-detect is OFF, both manual frames are used
        if not checked:
            self.start_frame_spin.setEnabled(True)
            self.end_frame_spin.setEnabled(True)
            self.override_start_frame_check.setEnabled(False)
            self.override_end_frame_check.setEnabled(False)
        else:
            # When auto-detect is ON, enable override options
            self.override_start_frame_check.setEnabled(True)
            self.override_end_frame_check.setEnabled(True)
            # Update frame controls based on current override settings
            self.on_frame_override_toggle()
    
    def on_frame_override_toggle(self):
        """Handle individual frame override toggles"""
        if hasattr(self, 'use_timeline_check') and self.use_timeline_check.isChecked():
            # Auto-detect is ON - individual override controls determine manual vs auto
            self.start_frame_spin.setEnabled(self.override_start_frame_check.isChecked())
            self.end_frame_spin.setEnabled(self.override_end_frame_check.isChecked())
        else:
            # Auto-detect is OFF - both manual frames are used
            self.start_frame_spin.setEnabled(True)
            self.end_frame_spin.setEnabled(True)
        
    def browse_source_dir(self):
        """Browse for source directory"""
        dir_path = QFileDialog.getExistingDirectory(self, "Select Source Directory")
        if dir_path:
            self.source_dir_edit.setText(dir_path)
            
    def browse_output_dir(self):
        """Browse for output directory"""
        dir_path = QFileDialog.getExistingDirectory(self, "Select Output Directory")
        if dir_path:
            self.output_dir_edit.setText(dir_path)
            
    def browse_maya_path(self):
        """Browse for Maya installation directory"""
        dir_path = QFileDialog.getExistingDirectory(self, "Select Maya Installation Directory")
        if dir_path:
            self.maya_path_edit.setText(dir_path)
    
    def on_character_changed(self, character_name):
        """Handle character selection change"""
        self.load_character_objects(character_name)
        
        # Update character name field
        if character_name != "Custom":
            self.character_name_edit.setText(character_name if character_name != "Not Selected" else "Sidekick")
        
        # Enable/disable controls based on selection
        is_not_selected = character_name == "Not Selected"
        
        # Enable object management buttons for all characters except Not Selected
        self.add_object_btn.setEnabled(not is_not_selected)
        self.edit_object_btn.setEnabled(not is_not_selected)
        self.remove_object_btn.setEnabled(not is_not_selected)
        self.clear_objects_btn.setEnabled(not is_not_selected)
        self.character_objects_list.setEnabled(not is_not_selected)
        self.auto_detect_check.setEnabled(is_not_selected)

        # Update toolbar button states based on current selection
        self.update_character_toolbar_state()
        
        # Auto-save the character selection change
        if character_name not in ["Not Selected", "Custom"]:
            try:
                self.update_selected_character_in_config(character_name)
                self.status_label.setText(f"Selected character: {character_name}")
                QTimer.singleShot(2000, lambda: self.status_label.setText("Ready"))
            except Exception as e:
                print(f"Failed to update selected character: {e}")
    
    def on_recursive_search_changed(self):
        """Handle recursive search checkbox change"""
        # If source directory is set and has been scanned before, automatically rescan
        if (self.source_dir_edit.text() and 
            os.path.exists(self.source_dir_edit.text()) and 
            self.file_table.rowCount() > 0):
            self.scan_maya_files()
    
    def load_character_objects(self, character_name):
        """Load objects for selected character"""
        self.character_objects_list.clear()
        
        # Predefined character object lists
        character_objects = {
            "Sidekick": [
                "Sidekick_With_Bag_Rig_FN:Pants",
                "Sidekick_With_Bag_Rig_FN:Sidekick_Shirt2", 
                "Sidekick_With_Bag_Rig_FN:Sidekick_Vest",
                "Sidekick_With_Bag_Rig_FN:bodyKif_geo",
                "Sidekick_With_Bag_Rig_FN:band_geo",
                "Sidekick_With_Bag_Rig_FN:Body_Geo",
                "Sidekick_With_Bag_Rig_FN:Sidekick_Shoes"
            ],
            "Rival": [
                "Rival_With_Bag_Rig_FN:Pants", 
                "Rival_With_Bag_Rig_FN:Rival_Shirt2",
                "Rival_With_Bag_Rig_FN:Rival_Vest",
                "Rival_With_Bag_Rig_FN:bodyKif_geo",
                "Rival_With_Bag_Rig_FN:band_geo",
                "Rival_With_Bag_Rig_FN:Body_Geo",
                "Rival_With_Bag_Rig_FN:Rival_Shoes"
            ],
            "Hero": [
                "Hero_With_Bag_Rig_FN:Pants",
                "Hero_With_Bag_Rig_FN:Hero_Shirt2",
                "Hero_With_Bag_Rig_FN:Hero_Vest", 
                "Hero_With_Bag_Rig_FN:bodyKif_geo",
                "Hero_With_Bag_Rig_FN:band_geo",
                "Hero_With_Bag_Rig_FN:Body_Geo",
                "Hero_With_Bag_Rig_FN:Hero_Shoes"
            ]
        }
        
        # Check if it's a predefined character first in config file, then fallback to hard-coded
        config_loaded = False
        
        # Try to load from config CHARACTER_DEFINITIONS first
        try:
            import importlib
            if 'config' in sys.modules:
                importlib.reload(sys.modules['config'])
            import config
            
            character_definitions = getattr(config, 'CHARACTER_DEFINITIONS', {})
            if character_name in character_definitions:
                objects = character_definitions[character_name].get('objects', [])
                for obj in objects:
                    self.character_objects_list.addItem(obj)
                config_loaded = True
                print(f"Loaded {character_name} objects from config file")
        except Exception as e:
            print(f"Could not load from config: {e}")
        
        # If not loaded from config, use hard-coded definitions as fallback
        if not config_loaded and character_name in character_objects:
            for obj in character_objects[character_name]:
                self.character_objects_list.addItem(obj)
            print(f"Loaded {character_name} objects from hard-coded definitions")
        elif not config_loaded and character_name == "Not Selected":
            # Show message for not selected files
            item = QListWidgetItem("No character selected - file will be skipped during export")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.character_objects_list.addItem(item)
        elif character_name == "Custom":
            # Custom mode - start with empty list or load from current config
            if hasattr(self, 'config_data') and self.config_data:
                custom_objects = self.config_data.get('CHARACTER_OBJECTS', [])
                for obj in custom_objects:
                    self.character_objects_list.addItem(obj)
        elif not config_loaded:
            # Character not found in config or hard-coded definitions
            print(f"Character '{character_name}' not found in any definitions")
    
    def add_character_object(self):
        """Add a new object to the character objects list"""
        text, ok = QInputDialog.getText(self, 'Add Character Object', 'Enter object name:')
        if ok and text.strip():
            self.character_objects_list.addItem(text.strip())
            # Auto-save changes to config
            self.auto_save_character_changes()
            self.update_character_toolbar_state()
    
    def edit_character_object(self, item):
        """Edit an object in the character objects list (double-click handler)"""
        current_text = item.text()
        new_text, ok = QInputDialog.getText(self, 'Edit Character Object', 'Edit object name:', text=current_text)
        if ok and new_text.strip() and new_text.strip() != current_text:
            item.setText(new_text.strip())
            # Auto-save changes to config
            self.auto_save_character_changes()
            self.update_character_toolbar_state()
    
    def edit_selected_object(self):
        """Edit the selected object in the character objects list (button handler)"""
        current_item = self.character_objects_list.currentItem()
        if current_item:
            self.edit_character_object(current_item)
        else:
            QMessageBox.information(self, "No Selection", "Please select an object to edit.")
    
    def remove_character_object(self):
        """Remove selected object from the character objects list"""
        current_row = self.character_objects_list.currentRow()
        if current_row >= 0:
            item = self.character_objects_list.item(current_row)
            object_name = item.text()
            reply = QMessageBox.question(self, 'Remove Object', 
                                       f'Are you sure you want to remove "{object_name}"?',
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                self.character_objects_list.takeItem(current_row)
                # Auto-save changes to config
                self.auto_save_character_changes()
                self.update_character_toolbar_state()
        else:
            QMessageBox.information(self, "No Selection", "Please select an object to remove.")
    
    def clear_character_objects(self):
        """Clear all objects from the character objects list"""
        reply = QMessageBox.question(self, 'Clear Objects', 
                                   'Are you sure you want to clear all character objects?',
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.character_objects_list.clear()
            # Auto-save changes to config
            self.auto_save_character_changes()
            self.update_character_toolbar_state()

    def update_character_toolbar_state(self):
        """Match the object toolbar and its count to the current selection."""
        count = self.character_objects_list.count()
        has_selection = self.character_objects_list.currentRow() >= 0
        self.edit_object_btn.setEnabled(has_selection)
        self.remove_object_btn.setEnabled(has_selection)
        self.clear_objects_btn.setEnabled(count > 0)
        if hasattr(self, "character_objects_count"):
            self.character_objects_count.setText(f"{count}" if count else "none yet")

    def show_character_list_context_menu(self, pos):
        """Context menu on the character objects list"""
        if not self.character_objects_list.isEnabled():
            return
        menu = QMenu(self)
        add_action = menu.addAction("Add object")
        edit_action = menu.addAction("Edit object")
        remove_action = menu.addAction("Remove")
        clear_action = menu.addAction("Clear")
        action = menu.exec(self.character_objects_list.mapToGlobal(pos))
        if action == add_action:
            self.add_character_object()
        elif action == edit_action:
            self.edit_selected_object()
        elif action == remove_action:
            self.remove_character_object()
        elif action == clear_action:
            self.clear_character_objects()
    
    def get_character_objects_list(self):
        """Get current list of character objects"""
        objects = []
        for i in range(self.character_objects_list.count()):
            item = self.character_objects_list.item(i)
            if item.flags() & Qt.ItemFlag.ItemIsSelectable:  # Skip non-selectable items
                objects.append(item.text())
        return objects
    
    def auto_save_character_changes(self):
        """Automatically save character object changes to config file"""
        try:
            current_character = self.character_combo.currentText()
            
            # Don't auto-save for Not Selected or Custom modes
            if current_character in ["Not Selected", "Custom"]:
                return
            
            # Get current objects from the list
            current_objects = self.get_character_objects_list()
            
            # Save to config file
            self.save_character_to_config(current_character, current_objects)
            
            # Update the SELECTED_CHARACTER in config to current character
            self.update_selected_character_in_config(current_character)
            
            # Show brief status message (optional)
            self.status_label.setText(f"Auto-saved changes for {current_character}")
            QTimer.singleShot(2000, lambda: self.status_label.setText("Ready"))
            
        except Exception as e:
            print(f"Auto-save failed: {e}")
            # Don't show error dialog for auto-save failures to avoid interrupting workflow
    
    def update_selected_character_in_config(self, character_name):
        """Update the SELECTED_CHARACTER setting in config file"""
        try:
            config_path = os.path.join(os.path.dirname(__file__), 'config.py')
            
            # Read current config
            with open(config_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Find and replace SELECTED_CHARACTER line
            lines = content.split('\n')
            for i, line in enumerate(lines):
                if line.strip().startswith('SELECTED_CHARACTER ='):
                    lines[i] = f'SELECTED_CHARACTER = "{character_name}"'
                    break
            
            # Write updated config
            with open(config_path, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines))
                
        except Exception as e:
            print(f"Failed to update SELECTED_CHARACTER: {e}")
    
    def populate_character_dropdown(self):
        """Populate character dropdown with built-in and custom characters"""
        # Clear existing items
        self.character_combo.clear()
        
        # Add built-in characters
        built_in_characters = ["Not Selected", "Sidekick", "Rival", "Hero"]
        self.character_combo.addItems(built_in_characters)
        
        # Add custom characters from config
        custom_characters = self.get_custom_characters()
        if custom_characters:
            for char_name in sorted(custom_characters):
                self.character_combo.addItem(char_name)
        
        # Always add "Custom" at the end
        self.character_combo.addItem("Custom")
    
    def save_custom_character(self):
        """Save current character and object list as a new character"""
        character_name = self.character_name_edit.text().strip()
        if not character_name:
            QMessageBox.warning(self, "Warning", "Please enter a character name.")
            return
            
        # Check if character already exists
        if character_name in ["Not Selected", "Custom"]:
            QMessageBox.warning(self, "Warning", f"'{character_name}' is a reserved name. Please choose a different name.")
            return
            
        objects = self.get_character_objects_list()
        if not objects:
            QMessageBox.warning(self, "Warning", "Please add at least one object to save this character.")
            return
            
        # Ask for confirmation if character already exists (including built-in characters)
        current_character = self.character_combo.currentText()
        if character_name != current_character or self.character_exists(character_name):
            if character_name in ["Sidekick", "Rival", "Hero"]:
                reply = QMessageBox.question(self, 'Update Built-in Character', 
                                           f"This will update the built-in character '{character_name}' with your custom objects. Do you want to continue?",
                                           QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            else:
                reply = QMessageBox.question(self, 'Character Exists', 
                                           f"Character '{character_name}' already exists. Do you want to overwrite it?",
                                           QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply != QMessageBox.StandardButton.Yes:
                return
        
        # Save character to config
        try:
            self.save_character_to_config(character_name, objects)
            
            # Update character dropdown if not already there
            if character_name not in [self.character_combo.itemText(i) for i in range(self.character_combo.count())]:
                # Insert before "Custom" (which should be last)
                custom_index = self.character_combo.findText("Custom")
                if custom_index >= 0:
                    self.character_combo.insertItem(custom_index, character_name)
                else:
                    self.character_combo.addItem(character_name)
            
            # Switch to the saved character
            self.character_combo.setCurrentText(character_name)
            
            QMessageBox.information(self, "Success", f"Character '{character_name}' saved successfully!")
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save character: {str(e)}")
    
    def character_exists(self, character_name):
        """Check if a character already exists in the definitions"""
        try:
            import importlib
            if 'config' in sys.modules:
                importlib.reload(sys.modules['config'])
            import config
            
            character_definitions = getattr(config, 'CHARACTER_DEFINITIONS', {})
            return character_name in character_definitions
        except:
            return False
    
    def delete_custom_character(self):
        """Delete the currently selected custom character"""
        character_name = self.character_combo.currentText()
        
        # Don't allow deletion of built-in characters
        built_in_characters = ["Auto-Detect", "Sidekick", "Rival", "Hero", "Custom"]
        if character_name in built_in_characters:
            QMessageBox.warning(self, "Warning", f"Cannot delete built-in character '{character_name}'.")
            return
            
        reply = QMessageBox.question(self, 'Delete Character', 
                                   f"Are you sure you want to delete character '{character_name}'?",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply != QMessageBox.StandardButton.Yes:
            return
            
        try:
            # Remove from config
            self.delete_character_from_config(character_name)
            
            # Remove from dropdown
            index = self.character_combo.findText(character_name)
            if index >= 0:
                self.character_combo.removeItem(index)
            
            # Switch to Auto-Detect
            self.character_combo.setCurrentText("Auto-Detect")
            
            QMessageBox.information(self, "Success", f"Character '{character_name}' deleted successfully!")
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to delete character: {str(e)}")
    
    def get_custom_characters(self):
        """Get list of custom characters from config"""
        try:
            # Load current config to get CHARACTER_DEFINITIONS
            import importlib
            if 'config' in sys.modules:
                importlib.reload(sys.modules['config'])
            import config
            
            character_definitions = getattr(config, 'CHARACTER_DEFINITIONS', {})
            # Return all characters except built-in ones
            built_in = ["Auto-Detect", "Sidekick", "Rival", "Hero", "Custom"]
            return [name for name in character_definitions.keys() if name not in built_in]
        except:
            return []
    
    def save_character_to_config(self, character_name, objects):
        """Save character definition to config file"""
        config_path = os.path.join(os.path.dirname(__file__), 'config.py')
        
        try:
            # Load current config to get existing structure
            import importlib
            if 'config' in sys.modules:
                importlib.reload(sys.modules['config'])
            import config
            
            # Get current CHARACTER_DEFINITIONS
            character_definitions = getattr(config, 'CHARACTER_DEFINITIONS', {})
            
            # Add or update the character
            character_definitions[character_name] = {
                "objects": objects,
                "patterns": [f"{character_name}:*", f"*{character_name}*"]
            }
            
            # Read current config file
            with open(config_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Find and replace the CHARACTER_DEFINITIONS section
            lines = content.split('\n')
            new_lines = []
            inside_definitions = False
            brace_count = 0
            definitions_start = -1
            
            for i, line in enumerate(lines):
                if 'CHARACTER_DEFINITIONS = {' in line:
                    inside_definitions = True
                    definitions_start = i
                    brace_count = line.count('{') - line.count('}')
                    continue
                elif inside_definitions:
                    brace_count += line.count('{') - line.count('}')
                    if brace_count <= 0:
                        # End of CHARACTER_DEFINITIONS, insert new structure here
                        new_lines.append(self.format_character_definitions(character_definitions))
                        inside_definitions = False
                        continue
                    else:
                        continue
                
                if not inside_definitions:
                    new_lines.append(line)
            
            # Write updated config
            with open(config_path, 'w', encoding='utf-8') as f:
                f.write('\n'.join(new_lines))
                
        except Exception as e:
            raise Exception(f"Failed to save character to config: {e}")
    
    def format_character_definitions(self, character_definitions):
        """Format CHARACTER_DEFINITIONS dictionary as properly formatted Python code"""
        lines = ['CHARACTER_DEFINITIONS = {']
        
        for char_name, char_data in character_definitions.items():
            lines.append(f'    "{char_name}": {{')
            
            # Format objects list
            objects = char_data.get('objects', [])
            if objects:
                lines.append('        "objects": [')
                for obj in objects:
                    lines.append(f'            "{obj}",')
                lines.append('        ],')
            else:
                lines.append('        "objects": [],')
            
            # Format patterns list
            patterns = char_data.get('patterns', [])
            if patterns:
                lines.append('        "detection_patterns": [')
                for pattern in patterns:
                    lines.append(f'            "{pattern}",')
                lines.append('        ]')
            else:
                lines.append('        "detection_patterns": []')
            
            lines.append('    },')
        
        lines.append('}')
        return '\n'.join(lines)
    
    def delete_character_from_config(self, character_name):
        """Delete character definition from config file"""
        config_path = os.path.join(os.path.dirname(__file__), 'config.py')
        
        # Read current config
        with open(config_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Find and remove the character definition
        lines = content.split('\n')
        new_lines = []
        skip_until_brace = False
        brace_depth = 0
        
        for line in lines:
            if f'"{character_name}":' in line and not skip_until_brace:
                skip_until_brace = True
                brace_depth = 0
                continue
            elif skip_until_brace:
                if '{' in line:
                    brace_depth += line.count('{')
                if '}' in line:
                    brace_depth -= line.count('}')
                    if brace_depth <= 0 and '}' in line:
                        skip_until_brace = False
                        continue
                continue
            else:
                new_lines.append(line)
        
        # Write updated config
        updated_content = '\n'.join(new_lines)
        with open(config_path, 'w', encoding='utf-8') as f:
            f.write(updated_content)
    
    def scan_maya_files(self):
        """Scan source directory for Maya files"""
        source_dir = self.source_dir_edit.text()
        if not source_dir or not os.path.exists(source_dir):
            QMessageBox.warning(self, "Warning", "Please select a valid source directory first.")
            return
            
        self.file_table.setRowCount(0)
        
        # Check if recursive search is enabled
        recursive_search = self.recursive_search_check.isChecked()
        
        # Find Maya files
        maya_files = []
        for ext in ['*.ma', '*.mb']:
            if recursive_search:
                # Use ** pattern for recursive search
                maya_files.extend(Path(source_dir).glob(f'**/{ext}'))
            else:
                # Only search current directory
                maya_files.extend(Path(source_dir).glob(ext))
            
        if not maya_files:
            search_type = "recursively" if recursive_search else "in the selected directory"
            QMessageBox.information(self, "No Files", f"No Maya files found {search_type}.")
            return
            
        # Get available characters from config
        try:
            import config
            available_characters = list(config.CHARACTER_DEFINITIONS.keys()) + ["Not Selected"]
        except:
            available_characters = ["Sidekick", "Rival", "Hero", "Not Selected"]
        
        # Populate table with files and character selection
        self.file_table.setRowCount(len(maya_files))
        
        for row in range(len(maya_files)):
            self.file_table.setRowHeight(row, T.ROW_HEIGHT_RICH)
        
        for row, file_path in enumerate(maya_files):
            # Show relative path from source directory for better organization
            try:
                relative_path = file_path.relative_to(Path(source_dir))
                display_name = str(relative_path)
            except ValueError:
                # Fallback to just filename if relative path fails
                display_name = str(file_path.name)
            
            # Column 0: File name
            file_item = QTableWidgetItem(display_name)
            file_item.setData(Qt.ItemDataRole.UserRole, str(file_path))  # full path
            file_item.setFlags(file_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            file_item.setFont(T.mono_font())
            file_item.setToolTip(str(file_path))
            self.file_table.setItem(row, 0, file_item)
            
            # Column 1: the character assignments for this shot
            characters_widget = QWidget()
            characters_layout = QHBoxLayout(characters_widget)
            characters_layout.setContentsMargins(8, 2, 8, 2)
            characters_layout.setSpacing(6)
            characters_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            
            # Create characters list for this file
            detected_character = self.detect_character_from_filename(display_name)
            # Always use the detected character as the sole initial character
            initial_characters = [detected_character]
            
            # Store file's characters data
            file_characters_data = {
                'file_path': str(file_path),
                'characters': initial_characters,
                'layout': characters_layout,
                'widget': characters_widget,
                'row': row,
            }
            
            # Create initial character labels
            self.update_character_display(file_characters_data)
            
            self.file_table.setCellWidget(row, 1, characters_widget)
            
            # Column 2: per-shot export state
            self.file_table.setCellWidget(row, 2, status_cell("Queued", "neutral"))
            
        search_info = " (recursive)" if recursive_search else ""
        self.status_label.setText(f"Found {len(maya_files)} Maya files{search_info}")
        
        # Update button states after scanning
        self.update_file_button_states()
        # And recompute eligibility
        self._update_export_eligibility()

    def _update_export_eligibility(self):
        """Compute eligible vs skipped rows and update Start button and banner."""
        total = self.file_table.rowCount()
        eligible = 0
        skipped = 0
        for row in range(total):
            characters_widget = self.file_table.cellWidget(row, 1)
            if not characters_widget:
                continue
            layout = characters_widget.layout()
            chars = []
            for i in range(layout.count()):
                char_widget = layout.itemAt(i).widget()
                if not char_widget:
                    continue
                char_layout = char_widget.layout()
                if char_layout and char_layout.count() > 0:
                    label = char_layout.itemAt(0).widget()
                    if isinstance(label, QLabel):
                        chars.append(label.text())
            if any(c != "Not Selected" for c in chars):
                eligible += 1
            else:
                skipped += 1

        # Enable Start only if at least one eligible row
        try:
            if hasattr(self, 'export_btn') and self.export_btn:
                self.export_btn.setEnabled(eligible > 0)
        except Exception:
            pass

        # Non-blocking banner message in the status label
        try:
            if total == 0:
                banner = "Scan for Maya files to begin."
            elif eligible == 0:
                banner = "0 files selected for export. Add characters to enable Start."
            else:
                banner = f"{eligible} file(s) ready for export; {skipped} will be skipped (Not Selected)."
            self.status_label.setText(banner)
        except Exception:
            pass
    
    def detect_character_from_filename(self, filename):
        """Guess which character a shot filename names.

        Driven by the character library rather than a hard-coded list, so a
        character added to config.py is detectable straight away. Matching is
        longest-name-first, which is what makes a show with both a base
        character and a variant resolve correctly: "SQ30_Shot01_HeroSoccer"
        has to pick HeroSoccer, not Hero.

        Separators are ignored on both sides so "Detective_Suit" is found in
        "SQ24_Shot013_DetectiveSuit_anim.ma" and vice versa.
        """
        def flatten(value):
            return "".join(ch for ch in value.lower() if ch.isalnum())

        haystack = flatten(filename)
        try:
            import config
            available = list(config.CHARACTER_DEFINITIONS.keys())
        except Exception:
            available = []

        for name in sorted(available, key=len, reverse=True):
            token = flatten(name)
            if token and token in haystack:
                return name
        return "Not Selected"
    
    def update_character_display(self, file_data):
        """Rebuild the chip row for one shot."""
        layout = file_data['layout']

        for i in reversed(range(layout.count())):
            child = layout.itemAt(i).widget()
            if child:
                child.setParent(None)

        characters = file_data['characters']
        only_placeholder = len(characters) == 1 and characters[0] == "Not Selected"
        for character in characters:
            chip = self.build_character_chip(
                character,
                removable=not (character == "Not Selected" and only_placeholder),
                on_remove=lambda char=character, host=file_data.get('widget'):
                    self.remove_character_from_file(self.find_character_widget_row(host), char),
            )
            layout.addWidget(chip)

        self.append_add_character_button(layout, file_data.get('row'), file_data.get('widget'))

    def build_character_chip(self, character, removable=True, on_remove=None):
        """One assignment chip: the character name and a way to drop it.

        The label text stays the raw character name -- including the literal
        "Not Selected" placeholder -- because the export queue reads these
        labels back to decide which shots are eligible.
        """
        removable = removable and on_remove is not None

        chip = QFrame()
        chip.setObjectName("chip")
        chip_layout = QHBoxLayout(chip)
        chip_layout.setContentsMargins(7, 1, 3 if removable else 7, 1)
        chip_layout.setSpacing(3)
        chip_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        # Index 0 has to stay the name label: the queue reads these back.
        label = QLabel(character)
        label.setObjectName("chipLabel")
        label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        chip_layout.addWidget(label)
        if character == "Not Selected":
            T.set_prop(chip, "tone", "unset")
            chip.setToolTip("This shot is skipped until a character is assigned")

        if removable:
            remove_btn = QPushButton("×")
            remove_btn.setObjectName("characterRemoveButton")
            remove_btn.setFixedSize(14, 14)
            remove_btn.setToolTip(f"Remove {character} from this shot")
            remove_btn.clicked.connect(lambda _checked=False: on_remove())
            chip_layout.addWidget(remove_btn)

        return chip
    def find_character_widget_row(self, characters_widget):
        """Resolve a character cell's current row after table rebuilds/deletions."""
        if characters_widget is None:
            return -1
        for row in range(self.file_table.rowCount()):
            if self.file_table.cellWidget(row, 1) is characters_widget:
                return row
        return -1

    def create_add_character_button(self, row, characters_widget=None):
        """The compact add affordance at the end of a shot's chip row."""
        button = QPushButton("+")
        button.setObjectName("characterAddButton")
        button.setFixedSize(18, 18)
        button.setToolTip("Assign another character to this shot")
        button.clicked.connect(
            lambda checked=False, fallback=row, host=characters_widget:
            self.add_character_to_file(
                self.find_character_widget_row(host) if host is not None else fallback
            )
        )
        return button
    def append_add_character_button(self, layout, row, characters_widget=None):
        layout.addWidget(self.create_add_character_button(row, characters_widget))
        layout.addStretch()
    
    def add_character_to_file(self, row):
        """Add a character to the specified file"""
        if not isinstance(row, int) or row < 0 or row >= self.file_table.rowCount():
            return
        # Get available characters
        try:
            import config
            available_characters = list(config.CHARACTER_DEFINITIONS.keys())
        except:
            available_characters = ["Sidekick", "Rival", "Hero"]
        
        # Get current characters for this file
        characters_widget = self.file_table.cellWidget(row, 1)
        if not characters_widget:
            return
            
        file_data = None
        # Find the file data (we need to store this better - will improve)
        file_item = self.file_table.item(row, 0)
        if file_item:
            file_path = file_item.data(Qt.ItemDataRole.UserRole)
            
            # Get current characters from display
            current_characters = []
            layout = characters_widget.layout()
            for i in range(layout.count()):
                char_widget = layout.itemAt(i).widget()
                if char_widget:
                    char_layout = char_widget.layout()
                    if char_layout and char_layout.count() > 0:
                        label = char_layout.itemAt(0).widget()
                        if isinstance(label, QLabel):
                            current_characters.append(label.text())
            
            file_data = {
                'file_path': file_path,
                'characters': current_characters,
                'layout': layout,
                'widget': characters_widget,
                'row': row,
            }
        
        if not file_data:
            return
        
        # Remove "Not Selected" placeholder if present when adding a real character
        if "Not Selected" in file_data['characters'] and len(available_characters) > 0:
            try:
                file_data['characters'].remove("Not Selected")
            except ValueError:
                pass
        
        # Show character selection dialog
        character, ok = QInputDialog.getItem(
            self, "Add Character", 
            "Select character to add:", 
            available_characters, 
            0, False
        )
        
        if ok and character and character not in file_data['characters']:
            file_data['characters'].append(character)
            self.update_character_display(file_data)
            # Refresh export eligibility
            self._update_export_eligibility()
    
    def remove_character_from_file(self, file_data, character):
        """Remove a character from a file"""
        if character in file_data['characters'] and len(file_data['characters']) > 1:
            file_data['characters'].remove(character)
            self.update_character_display(file_data)
            self._update_export_eligibility()
        elif len(file_data['characters']) == 1:
            # Replace last remaining with placeholder "Not Selected"
            file_data['characters'] = ["Not Selected"]
            self.update_character_display(file_data)
            self._update_export_eligibility()
    
    def update_file_button_states(self):
        """Update the enabled state of file management buttons"""
        has_files = self.file_table.rowCount() > 0
        has_selection = len(self.file_table.selectionModel().selectedRows()) > 0

        self.delete_selected_btn.setEnabled(has_files and has_selection)
        self.clear_files_btn.setEnabled(has_files)
        # Also update export eligibility state/banner
        self._update_export_eligibility()
    
    def delete_selected_files(self):
        """Delete selected files from the table"""
        selected_rows = self.file_table.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.information(self, "No Selection", "Please select files to delete.")
            return
        
        # Confirm deletion
        file_count = len(selected_rows)
        reply = QMessageBox.question(
            self, "Confirm Deletion", 
            f"Are you sure you want to remove {file_count} file(s) from the export list?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # Sort rows in descending order to avoid index issues when deleting
            rows_to_delete = sorted([index.row() for index in selected_rows], reverse=True)
            
            for row in rows_to_delete:
                self.file_table.removeRow(row)
            
            # Update status and button states
            remaining_files = self.file_table.rowCount()
            self.status_label.setText(f"Files list updated - {remaining_files} files remaining")
            self.update_file_button_states()
    
    def clear_all_files(self):
        """Clear all files from the table"""
        if self.file_table.rowCount() == 0:
            return
        
        # Confirm clearing
        reply = QMessageBox.question(
            self, "Confirm Clear", 
            "Are you sure you want to remove all files from the export list?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            self.file_table.setRowCount(0)
            self.status_label.setText("File list cleared")
            self.update_file_button_states()
    
    def create_character_widget(self, character, row):
        """A single assignment chip bound to a fixed row index."""
        return self.build_character_chip(
            character,
            removable=character != "Not Selected",
            on_remove=lambda: self.remove_character_from_file(row, character),
        )
    def remove_character_from_file(self, row, character):
        """Remove a character from a specific file row"""
        if not isinstance(row, int) or row < 0 or row >= self.file_table.rowCount():
            return
        characters_widget = self.file_table.cellWidget(row, 1)
        if not characters_widget:
            return

        current_characters = []
        layout = characters_widget.layout()
        for i in range(layout.count()):
            widget = layout.itemAt(i).widget()
            if not widget or widget.objectName() == "characterAddButton":
                continue
            char_layout = widget.layout()
            if char_layout and char_layout.count() > 0:
                label = char_layout.itemAt(0).widget()
                if isinstance(label, QLabel) and label.text() != character:
                    current_characters.append(label.text())

        self.set_file_characters(row, current_characters or ["Not Selected"])
        self._update_export_eligibility()

    def import_character_list(self):
        """Import character assignments from a text file"""
        # Open file dialog
        file_path, _ = QFileDialog.getOpenFileName(
            self, 
            "Import Character List", 
            "", 
            "Text files (*.txt);;All files (*.*)"
        )
        
        if not file_path:
            return
        
        try:
            # Read the text file
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Parse the content
            mappings = self.parse_character_list(content)
            
            if not mappings:
                QMessageBox.warning(
                    self, "No Valid Mappings", 
                    "No valid shot-character mappings found in the file.\n\n"
                    "Expected formats:\n"
                    "• Shot11:Sidekick\n"
                    "• Shot26:Hero\n"
                    "• Shot26:Sidekick\n"
                    "or\n"
                    "• Shot26:Hero,Sidekick"
                )
                return
            
            # Apply the mappings to current files
            applied_count = self.apply_character_mappings(mappings)
            
            # Show results
            if applied_count > 0:
                QMessageBox.information(
                    self, "Import Successful", 
                    f"Successfully applied character assignments to {applied_count} files.\n\n"
                    f"Parsed {len(mappings)} mappings from the text file."
                )
                self.status_label.setText(f"Imported character assignments for {applied_count} files")
            else:
                QMessageBox.warning(
                    self, "No Matches Found", 
                    f"Parsed {len(mappings)} mappings from the text file, but none matched "
                    "the current Maya files in your list.\n\n"
                    "Make sure the shot names in the text file match your Maya file names."
                )
                
        except Exception as e:
            QMessageBox.critical(
                self, "Import Error", 
                f"Failed to import character list:\n{str(e)}"
            )
    
    def export_character_list(self):
        """Export current character assignments to a text file"""
        if self.file_table.rowCount() == 0:
            QMessageBox.information(
                self, "No Files", 
                "No files in the export list to export character assignments from."
            )
            return
        
        # Get save file dialog
        file_path, _ = QFileDialog.getSaveFileName(
            self, 
            "Export Character List", 
            "character_assignments.txt", 
            "Text files (*.txt);;All files (*.*)"
        )
        
        if not file_path:
            return
        
        try:
            # Collect current character assignments
            assignments = []
            
            for row in range(self.file_table.rowCount()):
                file_item = self.file_table.item(row, 0)
                if not file_item:
                    continue
                    
                file_path_item = file_item.data(Qt.ItemDataRole.UserRole)
                display_name = file_item.text()
                
                # Extract shot name
                shot_name = self.extract_shot_name(file_path_item, display_name)
                
                if shot_name:
                    # Get characters for this file
                    characters_widget = self.file_table.cellWidget(row, 1)
                    if characters_widget:
                        characters = []
                        layout = characters_widget.layout()
                        for i in range(layout.count()):
                            char_widget = layout.itemAt(i).widget()
                            if char_widget:
                                char_layout = char_widget.layout()
                                if char_layout and char_layout.count() > 0:
                                    label = char_layout.itemAt(0).widget()
                                    if isinstance(label, QLabel) and label.text() != "Not Selected":
                                        characters.append(label.text())
                        
                        if characters:
                            # Format: Shot11:Sidekick,Hero
                            char_str = ",".join(characters)
                            assignments.append(f"{shot_name.title()}:{char_str}")
            
            if not assignments:
                QMessageBox.information(
                    self, "No Assignments", 
                    "No character assignments found to export. Files must have characters other than 'Not Selected'."
                )
                return
            
            # Write to file
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write("# Character Assignment List\n")
                f.write("# Generated by Maya Alembic Exporter\n")
                f.write("# Format: ShotNumber:Character1,Character2\n\n")
                
                for assignment in sorted(assignments):
                    f.write(f"{assignment}\n")
            
            QMessageBox.information(
                self, "Export Successful", 
                f"Successfully exported {len(assignments)} character assignments to:\n{file_path}"
            )
            self.status_label.setText(f"Exported {len(assignments)} character assignments")
            
        except Exception as e:
            QMessageBox.critical(
                self, "Export Error", 
                f"Failed to export character list:\n{str(e)}"
            )
    
    def parse_character_list(self, content):
        """Parse character list text into shot-character mappings"""
        mappings = {}
        
        # Split into lines and process each one
        lines = content.strip().split('\n')
        
        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            if not line or line.startswith('#'):  # Skip empty lines and comments
                continue
            
            try:
                # Support multiple formats:
                # Shot11:Sidekick
                # Shot11: Sidekick
                # Shot26:Hero
                # Shot26:Sidekick  (multiple lines for same shot)
                # Shot11:Sidekick,Hero (comma-separated - still supported)
                if ':' in line:
                    shot_part, char_part = line.split(':', 1)
                    shot_name = shot_part.strip().lower()
                    
                    # Parse characters (comma-separated or single)
                    char_names = [c.strip() for c in char_part.split(',') if c.strip()]
                    
                    if shot_name and char_names:
                        # If shot already exists, append characters to existing list
                        if shot_name in mappings:
                            # Avoid duplicates
                            existing_chars = set(mappings[shot_name])
                            for char in char_names:
                                if char not in existing_chars:
                                    mappings[shot_name].append(char)
                        else:
                            # New shot, create new list
                            mappings[shot_name] = char_names
                        
            except Exception as e:
                print(f"Warning: Could not parse line {line_num}: '{line}' - {e}")
                continue
        
        return mappings
    
    def apply_character_mappings(self, mappings):
        """Apply character mappings to the current file table"""
        applied_count = 0
        
        # Go through each row in the file table
        for row in range(self.file_table.rowCount()):
            file_item = self.file_table.item(row, 0)
            if not file_item:
                continue
                
            file_path = file_item.data(Qt.ItemDataRole.UserRole)
            display_name = file_item.text()
            
            # Extract shot name from file path/name
            shot_name = self.extract_shot_name(file_path, display_name)
            
            if shot_name and shot_name in mappings:
                characters = mappings[shot_name]
                
                # Apply the character assignment to this row
                self.set_file_characters(row, characters)
                applied_count += 1
        
        return applied_count
    
    def extract_shot_name(self, file_path, display_name):
        """Extract shot name from file path or display name"""
        import re
        
        # Try to extract shot name from different patterns
        # Look for patterns like: Shot11, shot11, SQ39_Shot11, etc.
        patterns = [
            r'shot(\d+)',       # shot11, shot26 (case insensitive)
            r'Shot(\d+)',       # Shot11, Shot26 
            r'_Shot(\d+)',      # SQ39_Shot11, SQ39_Shot26
            r'_shot(\d+)',      # SQ39_shot11, SQ39_shot26
            r'[Ss]hot(\d+)',    # any case combination
        ]
        
        # Try the display name first, then the full path
        for text in [display_name, file_path]:
            for pattern in patterns:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    shot_num = match.group(1)
                    return f"shot{shot_num}"
        
        return None
    
    def set_file_characters(self, row, characters):
        """Set the characters for a specific file table row"""
        # Get the characters widget for this row
        characters_widget = self.file_table.cellWidget(row, 1)
        if not characters_widget:
            return
        
        # Clear existing characters
        layout = characters_widget.layout()
        while layout.count():
            child = layout.takeAt(0)
            widget = child.widget()
            if widget:
                widget.setParent(None)
                widget.deleteLater()
        
        # Add new characters
        for char_name in characters:
            if char_name and char_name != "Not Selected":
                char_widget = self.create_character_widget(char_name, row)
                layout.addWidget(char_widget)
        
        # If no valid characters, add "Not Selected"
        if not characters or all(c == "Not Selected" for c in characters):
            not_selected_widget = self.create_character_widget("Not Selected", row)
            layout.addWidget(not_selected_widget)

        self.append_add_character_button(layout, row)
        
        # Force layout update
        characters_widget.updateGeometry()
        characters_widget.update()
    
    def show_file_context_menu(self, position):
        """Show context menu for file table"""
        if self.file_table.rowCount() == 0:
            return
        
        context_menu = QMenu(self)
        
        # Get item at cursor position
        item = self.file_table.itemAt(position)
        has_selection = len(self.file_table.selectionModel().selectedRows()) > 0
        
        if has_selection:
            delete_action = context_menu.addAction("🗑️ Delete Selected Files")
            delete_action.triggered.connect(self.delete_selected_files)
        
        if self.file_table.rowCount() > 0:
            context_menu.addSeparator()
            
            # Character list import/export
            import_action = context_menu.addAction("Import assignments")
            import_action.triggered.connect(self.import_character_list)
            
            export_action = context_menu.addAction("Export assignments") 
            export_action.triggered.connect(self.export_character_list)
            
            context_menu.addSeparator()
            clear_action = context_menu.addAction("🧹 Clear All Files")
            clear_action.triggered.connect(self.clear_all_files)
            
            context_menu.addSeparator()
            rescan_action = context_menu.addAction("Rescan source folder")
            rescan_action.triggered.connect(self.scan_maya_files)
        
        if not context_menu.isEmpty():
            context_menu.exec(self.file_table.mapToGlobal(position))
    
    def get_file_character_mapping(self):
        """Extract file-character mapping from the table"""
        mapping = {}
        for row in range(self.file_table.rowCount()):
            # Get file path from column 0
            file_item = self.file_table.item(row, 0)
            if file_item:
                file_path = file_item.data(Qt.ItemDataRole.UserRole)
                
                # Get characters from column 1 (multiple characters widget)
                characters_widget = self.file_table.cellWidget(row, 1)
                if characters_widget:
                    characters = []
                    layout = characters_widget.layout()
                    for i in range(layout.count()):
                        char_widget = layout.itemAt(i).widget()
                        if char_widget:
                            char_layout = char_widget.layout()
                            if char_layout and char_layout.count() > 0:
                                label = char_layout.itemAt(0).widget()
                                if isinstance(label, QLabel):
                                    characters.append(label.text())
                    
                    # Store as list of characters for this file
                    mapping[file_path] = characters if characters else ["Not Selected"]
        return mapping
    
    def start_export(self):
        """Start the export process"""
        # Validate settings
        # Ensure there's at least one eligible row
        eligible, skipped = 0, 0
        try:
            # Temporarily compute counts using the helper; do not touch UI text
            total = self.file_table.rowCount()
            for row in range(total):
                characters_widget = self.file_table.cellWidget(row, 1)
                if not characters_widget:
                    continue
                layout = characters_widget.layout()
                has_real = False
                for i in range(layout.count()):
                    char_widget = layout.itemAt(i).widget()
                    if not char_widget:
                        continue
                    char_layout = char_widget.layout()
                    if char_layout and char_layout.count() > 0:
                        label = char_layout.itemAt(0).widget()
                        if isinstance(label, QLabel) and label.text() != "Not Selected":
                            has_real = True
                            break
                if has_real:
                    eligible += 1
                else:
                    skipped += 1
        except Exception:
            pass
        if eligible == 0:
            QMessageBox.information(self, "No Eligible Files", "0 files selected for export. Add characters to enable Start.")
            return
        if not self.source_dir_edit.text():
            QMessageBox.warning(self, "Error", "Please select a source directory.")
            return
        
        if not self.output_dir_edit.text():
            QMessageBox.warning(self, "Error", "Please select an output directory.")
            return
        
        if self.file_table.rowCount() == 0:
            QMessageBox.warning(self, "Error", "Please scan for Maya files first.")
            return

        # Determine parallel workers (default 1)
        workers_count = getattr(self, 'workers_spin', None).value() if hasattr(self, 'workers_spin') else 1
        workers_count = max(1, int(workers_count))

        # Prepare per-worker temp config paths to avoid contentions if needed later
        self._active_workers = []
        self._tmp_configs = []
        self._running_workers_count = workers_count
        self._worker_failures = 0
        self._done_workers = set()
        self._progress_rows = {}  # Track progress rows by file|character key
        # Save settings once to config.py (shared); exporters also read environment if provided
        self.save_settings_sync()
        for wid in range(1, workers_count + 1):
            # Create a small JSON plan file with a worker id (reserved for future file partitioning)
            plan = {"worker_id": wid}
            fd, tmp_path = tempfile.mkstemp(prefix=f"export_plan_w{wid}_", suffix=".json")
            try:
                os.close(fd)
            except Exception:
                pass
            try:
                with open(tmp_path, 'w', encoding='utf-8') as f:
                    json.dump(plan, f)
            except Exception:
                pass
            self._tmp_configs.append(tmp_path)
            env = {
                "EXPORT_WORKER_ID": str(wid),
                "EXPORT_WORKERS_COUNT": str(workers_count),
                "EXPORT_PLAN_JSON": tmp_path,
                "MAYA_PATH": self.maya_path_edit.text().strip() or DEFAULT_MAYA_BIN,
            }
            w = ExportWorker(self, worker_id=wid, extra_env=env)
            w.progress_updated.connect(self.update_progress)
            w.export_finished.connect(self.on_worker_finished)
            w.file_processed.connect(self.file_processed)
            w.detailed_result.connect(self.add_result_row)
            w.progress_changed.connect(self.on_progress_changed)
            # Also connect thread finished for belt-and-suspenders finalization
            w.finished.connect(self.on_worker_thread_done)
            self._active_workers.append(w)

        # UI state
        self.export_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)  # Indeterminate

        # Clear console and results
        self.console_output.clear()
        self.clear_results()

    # Start workers
        for w in self._active_workers:
            w.start()

        # Inform about skipped files in a non-blocking way
        if skipped > 0:
            self.status_label.setText(f"Export in progress... ({skipped} file(s) will be skipped: Not Selected)")
        else:
            self.status_label.setText("Export in progress...")
        
        # Start a fallback timer to check for completion in case signals are missed
        self._completion_timer = QTimer()
        self._completion_timer.timeout.connect(self._check_completion_fallback)
        self._completion_timer.start(3000)  # Check every 3 seconds

    def _cleanup_tmp_plans(self):
        try:
            if hasattr(self, '_tmp_configs'):
                for p in self._tmp_configs:
                    try:
                        if p and os.path.exists(p):
                            os.remove(p)
                    except Exception:
                        pass
                self._tmp_configs = []
        except Exception:
            pass
    
    def stop_export(self):
        """Stop the export process"""
        if hasattr(self, '_active_workers'):
            for w in self._active_workers:
                if w.isRunning():
                    w.terminate()
                    w.wait()
            self._active_workers = []
            self._running_workers_count = 0
            self._cleanup_tmp_plans()
            
        # Stop completion timer if running
        if hasattr(self, '_completion_timer') and self._completion_timer.isActive():
            self._completion_timer.stop()
            
        self.export_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.status_label.setText("Export stopped")

    def on_worker_finished(self, success, message):
        """Handle export worker completion."""
        # Use sender to avoid double-counting across signals
        sender = self.sender()
        wid = getattr(sender, 'worker_id', None)
        
        if wid is not None and wid in getattr(self, '_done_workers', set()):
            # Already accounted for via finished or previous call
            return
        if wid is not None:
            self._done_workers.add(wid)
            
        try:
            if not success:
                self._worker_failures = getattr(self, '_worker_failures', 0) + 1
            self._running_workers_count = max(0, getattr(self, '_running_workers_count', 1) - 1)
        except Exception:
            self._running_workers_count = 0
            
        if self._running_workers_count > 0:
            # Still running others; show progress note
            self.update_progress(f"[GUI] A worker finished: {message}")
            return
            
        # All done
        self._finalize_export_ui(show_dialogs=True)

    def on_worker_thread_done(self):
        """Handle worker thread completion (fallback)."""
        sender = self.sender()
        wid = getattr(sender, 'worker_id', None)
        
        if wid is not None and wid in getattr(self, '_done_workers', set()):
            return
        if wid is not None:
            self._done_workers.add(wid)
            
        # Decrement running count safely
        try:
            self._running_workers_count = max(0, getattr(self, '_running_workers_count', 1) - 1)
        except Exception:
            self._running_workers_count = 0
            
        if self._running_workers_count == 0:
            # Do not show messagebox here to avoid duplicates
            self._finalize_export_ui(show_dialogs=False)

    def _finalize_export_ui(self, show_dialogs: bool):
        """Clean up temp plans and reset UI to idle."""
        self._cleanup_tmp_plans()
        
        # Clean up empty rows in results table
        self._cleanup_empty_result_rows()
        
        # Stop completion timer if running
        if hasattr(self, '_completion_timer') and self._completion_timer.isActive():
            self._completion_timer.stop()
            
        self.export_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        
        # Update status and optional dialogs
        if getattr(self, '_worker_failures', 0) == 0:
            self.status_label.setText("Export completed successfully!")
            if show_dialogs:
                QMessageBox.information(self, "Export Complete", "All workers completed successfully.")
        else:
            self.status_label.setText("Export completed with errors")
            if show_dialogs:
                QMessageBox.warning(self, "Export Complete", f"Completed with {self._worker_failures} worker error(s). Check console for details.")

    def _cleanup_empty_result_rows(self):
        """Remove empty or incomplete rows from the results table."""
        rows_to_remove = []
        
        for row in range(self.results_table.rowCount()):
            # Check if row has meaningful data
            maya_file_item = self.results_table.item(row, 1)
            character_item = self.results_table.item(row, 2)
            
            # Remove row if it's missing essential data or if it's still in "Processing..." state
            if not maya_file_item or not character_item or not maya_file_item.text() or not character_item.text():
                rows_to_remove.append(row)
                continue
                
            # Check status widget
            status_widget = self.results_table.cellWidget(row, 5)
            if status_widget and hasattr(status_widget, 'text'):
                status_text = status_widget.text()
                if "Processing..." in status_text or "Exporting" in status_text:
                    # This row is still showing progress, check if it should be finalized
                    # For now, keep it but this could be enhanced to check completion
                    pass
        
        # Remove rows in reverse order to maintain indices
        for row in reversed(rows_to_remove):
            self.results_table.removeRow(row)
    
    def _check_completion_fallback(self):
        """Fallback check: if all workers are done but UI wasn't reset, force finalization."""
        try:
            if hasattr(self, '_active_workers') and self._active_workers:
                running_count = sum(1 for w in self._active_workers if w.isRunning())
                all_done = running_count == 0
                
                if all_done and getattr(self, '_running_workers_count', 0) != 0:
                    self._running_workers_count = 0
                    self._finalize_export_ui(show_dialogs=False)
                elif all_done:
                    if hasattr(self, '_completion_timer'):
                        self._completion_timer.stop()
            else:
                # No workers, but timer still running - stop it
                if hasattr(self, '_completion_timer'):
                    self._completion_timer.stop()
        except Exception as e:
            pass

    def on_progress_changed(self, file_name, character_name, percentage):
        """Show live per-character progress in the results table."""
        if not file_name or not character_name:
            return

        row_index = self.find_result_row(file_name, character_name)

        if row_index == -1:
            row_index = self.results_table.rowCount()
            self.results_table.insertRow(row_index)

            sender_worker = self.sender()
            worker_id = "W?"
            if hasattr(sender_worker, 'worker_id'):
                worker_id = f"W{sender_worker.worker_id}"

            worker_item = QTableWidgetItem(worker_id)
            worker_item.setFont(T.mono_font())
            self.results_table.setItem(row_index, 0, worker_item)
            self.results_table.setItem(row_index, 1, QTableWidgetItem(file_name))
            self.results_table.setItem(row_index, 2, QTableWidgetItem(character_name))
            self.results_table.setItem(row_index, 3, QTableWidgetItem(""))

            items_widget = QWidget()
            hl = QHBoxLayout(items_widget)
            hl.setContentsMargins(10, 0, 10, 0)
            placeholder = QLabel("--")
            placeholder.setObjectName("monoValue")
            hl.addWidget(placeholder)
            hl.addStretch(1)
            self.results_table.setCellWidget(row_index, 4, items_widget)

            self.results_table.setItem(row_index, 6, QTableWidgetItem(""))

        if percentage < 100:
            cell = status_cell(f"Exporting {percentage}%", "running")
        else:
            cell = status_cell("Writing cache", "running")
        self.results_table.setCellWidget(row_index, 5, cell)
    def update_progress(self, message):
        """Update progress display"""
        self.console_output.append(message)
        # Auto-scroll to bottom if enabled
        try:
            if getattr(self, 'console_autoscroll', None) is None or self.console_autoscroll.isChecked():
                scrollbar = self.console_output.verticalScrollBar()
                scrollbar.setValue(scrollbar.maximum())
        except Exception:
            scrollbar = self.console_output.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())
    
    def file_processed(self, filename, success, message):
        """Handle file processing result"""
        # Update results list (on Results tab)
        item = QListWidgetItem()
        item.setText(f"{'OK  ' if success else 'FAIL'}  {filename} - {message}")
        self.results_list.addItem(item)
        
        # Update status in file table (on Export tab)
        for row in range(self.file_table.rowCount()):
            file_item = self.file_table.item(row, 0)
            if file_item:
                file_path = file_item.data(Qt.ItemDataRole.UserRole)
                if file_path and os.path.basename(file_path) == filename:
                    self.file_table.setCellWidget(
                        row, 2,
                        status_cell("Exported", "ok") if success else status_cell("Failed", "danger"),
                    )
                    break
    
    def export_finished(self, success, message):
        """Handle export completion"""
        self.export_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        
        if success:
            self.status_label.setText("Export completed successfully!")
            QMessageBox.information(self, "Export Complete", message)
        else:
            self.status_label.setText("Export failed!")
            QMessageBox.critical(self, "Export Failed", message)
    
    def clear_results(self):
        """Clear the results list"""
        if hasattr(self, 'results_list'):
            self.results_list.clear()
        if hasattr(self, 'results_table'):
            self.results_table.setRowCount(0)
        if hasattr(self, 'results_summary_label'):
            self.results_summary_label.setText("No results yet")
        
        # Reset summary chips
        if hasattr(self, 'summary_processed_chip'):
            self.summary_processed_chip.setText("Processed: 0")
        if hasattr(self, 'summary_success_chip'):
            self.summary_success_chip.setText("Success: 0")
        if hasattr(self, 'summary_failed_chip'):
            self.summary_failed_chip.setText("Failed: 0")
            
        # Update summary to ensure consistency
        self.update_results_summary()
    
    def clear_console(self):
        """Clear the console output"""
        self.console_output.clear()
    
    def load_config(self):
        """Load configuration from config.py"""
        config_data = {}
        
        try:
            # Try to import config
            config_path = os.path.join(os.path.dirname(__file__), 'config.py')
            if os.path.exists(config_path):
                spec = __import__('config')
                config_data = {
                    'source_dir': getattr(spec, 'SOURCE_DIRECTORY', ''),
                    'output_dir': getattr(spec, 'OUTPUT_DIRECTORY', ''),
                    'maya_path': MAYA_PATH_OVERRIDE or getattr(spec, 'MAYA_PATH', DEFAULT_MAYA_BIN),
                    'start_frame': getattr(spec, 'START_FRAME', 1),
                    'end_frame': getattr(spec, 'END_FRAME', 100),
                    'character_name': getattr(spec, 'CHARACTER_NAME', 'Sidekick'),
                    'use_timeline': getattr(spec, 'USE_TIMELINE_RANGE', True),
                    'override_timeline': getattr(spec, 'OVERRIDE_TIMELINE', False),
                    'name_matching_mode': getattr(spec, 'NAME_MATCHING_MODE', 'exact'),
                    'fuzzy_threshold': getattr(spec, 'FUZZY_MATCH_THRESHOLD', 0.8),
                    'cross_character_search': getattr(spec, 'CROSS_CHARACTER_SEARCH', False),
                }
        except Exception as e:
            print(f"Warning: Could not load config.py: {e}")
            
        return config_data
    
    def save_settings(self):
        """Save current settings to config.py"""
        try:
            self.save_settings_sync()
            QMessageBox.information(self, "Settings Saved", "Settings saved to config.py")
            self.status_label.setText("Settings saved")
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save settings: {str(e)}")
    
    def save_settings_sync(self):
        """Save current settings to config.py without UI feedback (for use by export worker)"""
        
        # Get current character selection and objects
        selected_character = self.character_combo.currentText()
        character_objects = self.get_character_objects_list()
        
        # Build character objects list string
        objects_str = '[\n'
        for obj in character_objects:
            objects_str += f'    "{obj}",\n'
        objects_str += ']'
        
        # Read existing CHARACTER_DEFINITIONS from config file to preserve user changes
        existing_character_definitions = {}
        try:
            import importlib
            import sys
            # Clear any cached config module
            if 'config' in sys.modules:
                importlib.reload(sys.modules['config'])
            import config
            existing_character_definitions = getattr(config, 'CHARACTER_DEFINITIONS', {})
            print(f"✓ Loaded existing CHARACTER_DEFINITIONS with {len(existing_character_definitions)} characters")
        except Exception as e:
            print(f"⚠ Could not load existing CHARACTER_DEFINITIONS, using defaults: {e}")
            # Fallback to minimal defaults if config can't be loaded
            existing_character_definitions = {
                "Sidekick": {
                    "objects": [
                        "Sidekick_With_Bag_Rig_FN:Pants",
                        "Sidekick_With_Bag_Rig_FN:Sidekick_Shirt2", 
                        "Sidekick_With_Bag_Rig_FN:Sidekick_Vest",
                        "Sidekick_With_Bag_Rig_FN:bodyKif_geo",
                        "Sidekick_With_Bag_Rig_FN:band_geo",
                        "Sidekick_With_Bag_Rig_FN:Body_Geo",
                        "Sidekick_With_Bag_Rig_FN:Sidekick_Shoes"
                    ],
                    "detection_patterns": ["*:Sidekick_*", "*Sidekick*"]
                },
                "Rival": {
                    "objects": [
                        "Rival_With_Bag_Rig_FN:Pants", 
                        "Rival_With_Bag_Rig_FN:Rival_Shirt2",
                        "Rival_With_Bag_Rig_FN:Rival_Vest",
                        "Rival_With_Bag_Rig_FN:bodyKif_geo",
                        "Rival_With_Bag_Rig_FN:band_geo",
                        "Rival_With_Bag_Rig_FN:Body_Geo",
                        "Rival_With_Bag_Rig_FN:Rival_Shoes"
                    ],
                    "detection_patterns": ["*:Rival_*", "*Rival*"]
                },
                "Hero": {
                    "objects": [
                        "Hero_With_Bag_Rig_FN:Pants",
                        "Hero_With_Bag_Rig_FN:Hero_Shirt2",
                        "Hero_With_Bag_Rig_FN:Hero_Vest", 
                        "Hero_With_Bag_Rig_FN:bodyKif_geo",
                        "Hero_With_Bag_Rig_FN:band_geo",
                        "Hero_With_Bag_Rig_FN:Body_Geo",
                        "Hero_With_Bag_Rig_FN:Hero_Shoes"
                    ],
                    "detection_patterns": ["*:Hero_*", "*Hero*"]
                }
            }
        
        # Format CHARACTER_DEFINITIONS for config file
        char_defs_str = "{\n"
        for char_name, char_data in existing_character_definitions.items():
            char_defs_str += f'    "{char_name}": {{\n'
            char_defs_str += f'        "objects": [\n'
            for obj in char_data.get("objects", []):
                char_defs_str += f'            "{obj}",\n'
            char_defs_str += f'        ],\n'
            char_defs_str += f'        "detection_patterns": [\n'
            for pattern in char_data.get("detection_patterns", []):
                char_defs_str += f'            "{pattern}",\n'
            char_defs_str += f'        ]\n'
            char_defs_str += f'    }},\n'
        char_defs_str += "}"

        config_content = f'''# -*- coding: utf-8 -*-
# Maya Alembic Exporter Configuration
# Generated by GUI at {datetime.now()}

from __future__ import unicode_literals

# Directories
SOURCE_DIRECTORY = r"{self.source_dir_edit.text()}"
OUTPUT_DIRECTORY = r"{self.output_dir_edit.text()}"
MAYA_PATH = {(self.maya_path_edit.text().strip() or DEFAULT_MAYA_BIN)!r}

# File Search Settings
RECURSIVE_SEARCH = {self.recursive_search_check.isChecked()}

# Frame Range
START_FRAME = {self.start_frame_spin.value()}
END_FRAME = {self.end_frame_spin.value()}

# Timeline Detection Settings
USE_TIMELINE_RANGE = {self.use_timeline_check.isChecked()}
OVERRIDE_START_FRAME = {self.override_start_frame_check.isChecked()}
OVERRIDE_END_FRAME = {self.override_end_frame_check.isChecked()}

# Naming Configuration
CHARACTER_NAME = "{self.character_name_edit.text()}"

# Multiple Character Definitions
# ==============================
# Define different characters and their specific objects
CHARACTER_DEFINITIONS = {char_defs_str}

# Selected Character (which character to export)
SELECTED_CHARACTER = "{selected_character if selected_character != 'Not Selected' else 'Not Selected'}"

# Per-File Character Mapping
# ==========================
# Maps each Maya file to its selected character for export
FILE_CHARACTER_MAPPING = {self.get_file_character_mapping()}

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
SPECIFIC_OBJECTS = CHARACTER_DEFINITIONS.get(SELECTED_CHARACTER, {{}}).get("objects", {objects_str})

# Auto-detection Settings
AUTO_DETECT_CHARACTERS = {self.auto_detect_check.isChecked() or selected_character == 'Not Selected'}
INCLUDE_HIERARCHY = True
EXPORT_SELECTED_ONLY = False

# Alembic Export Settings
ALEMBIC_SETTINGS = {{
    "dataFormat": "hdf",
    "writeVisibility": {self.write_visibility_check.isChecked()},
    "writeUVs": {self.write_uvs_check.isChecked()},
    "writeColorSets": {self.write_colors_check.isChecked()},
    "writeFaceSets": {self.write_facesets_check.isChecked()},
    "wholeFrameGeo": {self.whole_frame_geo_check.isChecked()},
    "worldSpace": {self.world_space_check.isChecked()},
    "step": {self.step_size_spin.value()}
}}

# Name Matching
NAME_MATCHING_MODE = "{self.name_matching_combo.currentText()}"
FUZZY_MATCH_THRESHOLD = {self.fuzzy_threshold_spin.value() / 100.0}

# Cross-character Search
# If True, name matching is allowed to select nodes outside the selected character's hierarchy.
# If False (default), matches are scoped to the character to avoid cross-character leakage.
CROSS_CHARACTER_SEARCH = {self.cross_character_check.isChecked()}
'''
        
        config_path = os.path.join(os.path.dirname(__file__), 'config.py')
        with open(config_path, 'w') as f:
            f.write(config_content)
    
    def load_settings(self):
        """Load settings from config and update UI"""
        if self.config_data:
            self.source_dir_edit.setText(self.config_data.get('source_dir', ''))
            self.output_dir_edit.setText(self.config_data.get('output_dir', ''))
            self.maya_path_edit.setText(self.config_data.get('maya_path', DEFAULT_MAYA_BIN))
            self.recursive_search_check.setChecked(self.config_data.get('recursive_search', True))
            self.start_frame_spin.setValue(self.config_data.get('start_frame', 1))
            self.end_frame_spin.setValue(self.config_data.get('end_frame', 100))
            self.character_name_edit.setText(self.config_data.get('character_name', 'Sidekick'))
            self.use_timeline_check.setChecked(self.config_data.get('use_timeline', True))
            # Name matching
            self.name_matching_combo.setCurrentText(self.config_data.get('name_matching_mode', 'exact'))
            # Config stores threshold in 0..1, UI is percent
            try:
                thr = float(self.config_data.get('fuzzy_threshold', 0.8))
                self.fuzzy_threshold_spin.setValue(int(round(thr * 100)))
            except Exception:
                self.fuzzy_threshold_spin.setValue(80)
            # Cross-character
            self.cross_character_check.setChecked(self.config_data.get('cross_character_search', False))
            
            # Handle both old and new override settings for backward compatibility
            if 'override_start_frame' in self.config_data and 'override_end_frame' in self.config_data:
                # New separate override controls
                self.override_start_frame_check.setChecked(self.config_data.get('override_start_frame', False))
                self.override_end_frame_check.setChecked(self.config_data.get('override_end_frame', False))
            else:
                # Legacy single override control - apply to both
                legacy_override = self.config_data.get('override_timeline', False)
                self.override_start_frame_check.setChecked(legacy_override)
                self.override_end_frame_check.setChecked(legacy_override)
            
            # Set character selection
            selected_char = self.config_data.get('selected_character', 'Rival')
            
            # Check if it's a built-in character or custom character
            available_characters = [self.character_combo.itemText(i) for i in range(self.character_combo.count())]
            if selected_char in available_characters:
                self.character_combo.setCurrentText(selected_char)
            else:
                # If character not found, set to Custom
                self.character_combo.setCurrentText('Custom')
            
            # Load character objects
            selected_character = self.character_combo.currentText()
            self.load_character_objects(selected_character)
            
            # Update timeline controls
            self.on_timeline_toggle(self.use_timeline_check.isChecked())
    
    def reset_settings(self):
        """Reset all settings to defaults"""
        self.source_dir_edit.setText("")
        self.output_dir_edit.setText("")
        self.recursive_search_check.setChecked(True)
        self.maya_path_edit.setText(DEFAULT_MAYA_BIN)
        self.start_frame_spin.setValue(1)
        self.end_frame_spin.setValue(100)
        self.character_name_edit.setText("Sidekick")
        self.character_combo.setCurrentText("Auto-Detect")
        self.use_timeline_check.setChecked(True)
        self.override_start_frame_check.setChecked(False)
        self.override_end_frame_check.setChecked(False)
        self.auto_detect_check.setChecked(True)
        self.write_visibility_check.setChecked(True)
        self.write_uvs_check.setChecked(True)
        self.write_colors_check.setChecked(True)
        self.write_facesets_check.setChecked(True)
        self.whole_frame_geo_check.setChecked(True)
        self.world_space_check.setChecked(True)
        self.step_size_spin.setValue(1)
        
        # Reset character objects list to empty
        self.object_list_widget.clear()
        
        # Update timeline controls
        self.on_timeline_toggle(self.use_timeline_check.isChecked())
        
        self.status_label.setText("Settings reset to defaults")

def main():
    """Run the exporter on its own, outside the Command Deck shell.

    The shared theme is applied here too, so the standalone window is the same
    product as the embedded one rather than an unstyled fallback.
    """
    app = QApplication(sys.argv)
    app.setApplicationName("Maya Alembic Exporter")
    app.setApplicationVersion("1.0")
    app.setOrganizationName("Cinematic Vellum")
    app.setStyle("Fusion")

    T.apply_fonts(app)
    app.setStyleSheet(T.stylesheet())

    window = MayaAlembicExporterGUI()
    window.resize(1280, 860)
    window.show()

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
