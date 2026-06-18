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
import threading
import time

try:
    from PyQt6.QtWidgets import (
        QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
        QGridLayout, QLabel, QLineEdit, QPushButton, QTextEdit, QCheckBox,
        QSpinBox, QGroupBox, QFileDialog, QProgressBar, QTabWidget,
    QListWidget, QListWidgetItem, QMessageBox, QComboBox, QFrame,
    QSizePolicy, QSpacerItem,
    QInputDialog, QTableWidget, QTableWidgetItem, QAbstractItemView,
    QHeaderView, QMenu, QScrollArea, QDialog, QDialogButtonBox, QSplitter
    )
    from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer, QEvent, QObject
    from PyQt6.QtWidgets import QAbstractSpinBox
    from PyQt6.QtGui import QFont, QPixmap, QIcon
except ImportError:
    print("Error: PyQt6 not found. Please install PyQt6:")
    print("pip install PyQt6")
    sys.exit(1)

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
        """Initialize the user interface"""
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # Main layout
        main_layout = QVBoxLayout(central_widget)
        
        # Title
        title = QLabel("Maya Alembic Animation Exporter")
        title_font = QFont()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(title)
        
        # Create tabs
        tab_widget = QTabWidget()
        main_layout.addWidget(tab_widget)
        
        # Settings Tab
        settings_tab = self.create_settings_tab()
        tab_widget.addTab(settings_tab, "Settings")
        
        # Export Tab
        export_tab = self.create_export_tab()
        tab_widget.addTab(export_tab, "Export")
        
        # Results Tab
        results_tab = self.create_results_tab()
        tab_widget.addTab(results_tab, "Results")
        
        # Status bar
        self.status_label = QLabel("Ready")
        main_layout.addWidget(self.status_label)
        
    def create_settings_tab(self):
        """Create the settings configuration tab with enhanced styling"""
        tab = QWidget()
        tab.setStyleSheet("""
            QWidget {
                background-color: #2b2b2b;
                color: #ffffff;
            }
        """)
        
        # Main scroll area for better organization
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setStyleSheet("""
            QScrollArea {
                border: none;
                background-color: #2b2b2b;
            }
        """)
        
        scroll_widget = QWidget()
        layout = QVBoxLayout(scroll_widget)
        layout.setSpacing(25)  # Increased spacing between sections
        layout.setContentsMargins(25, 25, 25, 25)  # Better margins
        
        # Enhanced Directories Group
        dir_group = self.create_directories_group()
        layout.addWidget(dir_group)
        
        # Enhanced Maya Settings Group  
        maya_group = self.create_maya_settings_group()
        layout.addWidget(maya_group)
        
        # Enhanced Timeline Settings Group
        timeline_group = self.create_timeline_settings_group()
        layout.addWidget(timeline_group)
        
        # Enhanced Character Settings Group
        char_group = self.create_character_settings_group()
        layout.addWidget(char_group)
        
        # Enhanced Alembic Settings Group
        alembic_group = self.create_alembic_settings_group()
        layout.addWidget(alembic_group)
        
        # Enhanced Action Buttons
        button_layout = self.create_settings_buttons()
        layout.addLayout(button_layout)
        
        layout.addStretch()  # Push content to top
        
        scroll_area.setWidget(scroll_widget)
        
        # Main tab layout
        main_layout = QVBoxLayout(tab)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(scroll_area)
        
        return tab
    
    def create_directories_group(self):
        """Create the directories settings group with unified neutral styling"""
        dir_group = QGroupBox("📁 Directories")
        dir_group.setStyleSheet("""
            QGroupBox { font-weight: 600; font-size: 14px; color: #cfd8dc; border: 1px solid #4a4a4a; border-radius: 6px; margin: 10px 0; padding-top: 20px; background-color: #353535; }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 15px;
                padding: 2px 10px;
                color: #d8e2e7;
                background-color: #353535;
                border: 1px solid #4a4a4a;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                border-bottom-left-radius: 4px;
                border-bottom-right-radius: 4px;
                font-weight: 700;
            }
        """)

        dir_layout = QGridLayout(dir_group)
        dir_layout.setSpacing(16)
        dir_layout.setContentsMargins(24, 24, 24, 20)
        dir_layout.setColumnMinimumWidth(0, 120)
        dir_layout.setColumnStretch(0, 0)
        dir_layout.setColumnStretch(1, 1)
        dir_layout.setColumnStretch(2, 0)
        # Source Directory Row
        source_label = QLabel("Source Directory")
        source_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 13px; background: transparent; padding: 0px;")
        dir_layout.addWidget(source_label, 0, 0)

        self.source_dir_edit = QLineEdit()
        self.source_dir_edit.setStyleSheet("""
            QLineEdit { background-color: #404040; border: 1px solid #555555; border-radius: 6px; padding: 8px 12px; font-size: 12px; color: #ffffff; min-height: 20px; }
            QLineEdit:focus { border: 2px solid #2ed06a; background-color: #454545; }
        """)
        dir_layout.addWidget(self.source_dir_edit, 0, 1)

        neutral_btn_style = """
            QPushButton { background-color: #3f3f3f; color: #e2e8f0; border: 1px solid #555555; border-radius: 8px; padding: 10px 14px; font-weight: 600; font-size: 12px; min-width: 100px; min-height: 20px; }
            QPushButton:hover { background-color: #474747; }
            QPushButton:pressed { background-color: #3a3a3a; }
        """
        source_browse_btn = QPushButton("Browse")
        source_browse_btn.setStyleSheet(neutral_btn_style)
        source_browse_btn.clicked.connect(self.browse_source_dir)
        dir_layout.addWidget(source_browse_btn, 0, 2)

        # Output Directory Row
        output_label = QLabel("Output Directory")
        output_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 13px; background: transparent; padding: 0px;")
        dir_layout.addWidget(output_label, 1, 0)

        self.output_dir_edit = QLineEdit()
        self.output_dir_edit.setStyleSheet("""
            QLineEdit { background-color: #404040; border: 1px solid #555555; border-radius: 6px; padding: 8px 12px; font-size: 12px; color: #ffffff; min-height: 20px; }
            QLineEdit:focus { border: 2px solid #2ed06a; background-color: #454545; }
        """)
        dir_layout.addWidget(self.output_dir_edit, 1, 1)

        output_browse_btn = QPushButton("Browse")
        output_browse_btn.setStyleSheet(neutral_btn_style)
        output_browse_btn.clicked.connect(self.browse_output_dir)
        dir_layout.addWidget(output_browse_btn, 1, 2)

        # Add spacing between directory inputs and checkbox
        dir_layout.addItem(QSpacerItem(0, 12, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed), 2, 0, 1, 3)

        # Recursive Search Option
        self.recursive_search_check = QCheckBox("Search subdirectories recursively")
        self.recursive_search_check.setChecked(True)
        self.recursive_search_check.setToolTip("When enabled, searches for Maya files in all subdirectories (shot01, shot02, etc.)")
        self.recursive_search_check.setStyleSheet("""
            /* Neumorphic tile checkbox */
            QCheckBox {
                font-weight: 600; color: #e2e8f0; font-size: 13px;
                padding: 10px 12px 10px 36px; /* space for indicator */
                margin: 6px 0;
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                           stop:0 #3b3b3b, stop:1 #313131);
                border: 1px solid #404040;
                border-radius: 8px;
            }
            QCheckBox:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                            stop:0 #414141, stop:1 #343434);
            }
            QCheckBox:checked {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                            stop:0 #2f2f2f, stop:1 #373737);
                border: 1px solid #27ae60;
            }
            QCheckBox:focus { border: 1px solid #6abf8b; }
            QCheckBox::indicator {
                width: 18px; height: 18px; border-radius: 4px;
                border: 1px solid #555555; background-color: #3f3f3f;
                margin-left: 8px; margin-right: 8px;
            }
            QCheckBox::indicator:checked { background-color: #27ae60; border: 1px solid #27ae60; }
        """)
        self.recursive_search_check.stateChanged.connect(self.on_recursive_search_changed)
        dir_layout.addWidget(self.recursive_search_check, 3, 0, 1, 3)

        return dir_group
    
    def create_maya_settings_group(self):
        """Create Maya settings group with unified neutral styling"""
        maya_group = QGroupBox("⚙ Maya Settings")
        maya_group.setStyleSheet("""
            QGroupBox { font-weight: 600; font-size: 14px; color: #cfd8dc; border: 1px solid #4a4a4a; border-radius: 6px; margin: 10px 0; padding-top: 20px; background-color: #353535; }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 15px;
                padding: 2px 10px;
                color: #d8e2e7;
                background-color: #353535;
                border: 1px solid #4a4a4a;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                border-bottom-left-radius: 4px;
                border-bottom-right-radius: 4px;
                font-weight: 700;
            }
        """)

        maya_layout = QGridLayout(maya_group)
        maya_layout.setSpacing(16)
        maya_layout.setContentsMargins(24, 24, 24, 20)
        maya_layout.setColumnMinimumWidth(0, 120)
        maya_layout.setColumnStretch(0, 0)
        maya_layout.setColumnStretch(1, 1)
        maya_layout.setColumnStretch(2, 0)

        # Maya Path
        maya_label = QLabel("Maya Installation")
        maya_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 13px; background: transparent; padding: 0px;")
        maya_layout.addWidget(maya_label, 0, 0)

        self.maya_path_edit = QLineEdit()
        self.maya_path_edit.setText("C:\\Program Files\\Autodesk\\Maya2025\\bin")
        self.maya_path_edit.setStyleSheet("""
            QLineEdit { background-color: #404040; border: 1px solid #555555; border-radius: 6px; padding: 8px 12px; font-size: 12px; color: #ffffff; }
            QLineEdit:focus { border: 2px solid #2ed06a; background-color: #454545; }
        """)
        maya_layout.addWidget(self.maya_path_edit, 0, 1)

        neutral_btn_style = """
            QPushButton { background-color: #3f3f3f; color: #e2e8f0; border: 1px solid #555555; border-radius: 8px; padding: 10px 14px; font-weight: 600; font-size: 12px; min-width: 100px; }
            QPushButton:hover { background-color: #474747; }
            QPushButton:pressed { background-color: #3a3a3a; }
        """
        maya_browse_btn = QPushButton("Browse")
        maya_browse_btn.setStyleSheet(neutral_btn_style)
        maya_browse_btn.clicked.connect(self.browse_maya_path)
        maya_layout.addWidget(maya_browse_btn, 0, 2)

        return maya_group
    
    def create_timeline_settings_group(self):
        """Create timeline settings group with unified neutral styling"""
        timeline_group = QGroupBox("⏱ Timeline Settings")
        timeline_group.setStyleSheet("""
            QGroupBox { font-weight: 600; font-size: 14px; color: #cfd8dc; border: 1px solid #4a4a4a; border-radius: 6px; margin: 10px 0; padding-top: 20px; background-color: #353535; }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 15px;
                padding: 2px 10px;
                color: #d8e2e7;
                background-color: #353535;
                border: 1px solid #4a4a4a;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                border-bottom-left-radius: 4px;
                border-bottom-right-radius: 4px;
                font-weight: 700;
            }
        """)

        timeline_layout = QGridLayout(timeline_group)
        timeline_layout.setSpacing(16)
        timeline_layout.setContentsMargins(24, 24, 24, 20)
        timeline_layout.setColumnStretch(0, 0)
        timeline_layout.setColumnStretch(1, 1)
        timeline_layout.setColumnStretch(2, 0)
        timeline_layout.setColumnStretch(3, 1)

        # Timeline detection checkbox
        self.use_timeline_check = QCheckBox("Auto-detect timeline from each Maya file")
        self.use_timeline_check.setChecked(True)
        self.use_timeline_check.setStyleSheet("""
            QCheckBox { font-weight: 600; color: #e2e8f0; font-size: 13px; padding: 10px 12px 10px 36px; margin: 6px 0; background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b3b3b, stop:1 #313131); border: 1px solid #404040; border-radius: 8px; }
            QCheckBox:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #414141, stop:1 #343434); }
            QCheckBox:checked { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2f2f2f, stop:1 #373737); border: 1px solid #27ae60; }
            QCheckBox:focus { border: 1px solid #6abf8b; }
            QCheckBox::indicator { width: 18px; height: 18px; border-radius: 4px; border: 1px solid #555555; background-color: #3f3f3f; margin-left: 8px; margin-right: 8px; }
            QCheckBox::indicator:checked { background-color: #27ae60; border: 1px solid #27ae60; }
        """)
        self.use_timeline_check.toggled.connect(self.on_timeline_toggle)
        timeline_layout.addWidget(self.use_timeline_check, 0, 0, 1, 4)

        # Spacer
        timeline_layout.addItem(QSpacerItem(0, 12, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed), 1, 0, 1, 4)

        # Manual frame range
        start_label = QLabel("Start Frame")
        start_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 13px; background: transparent; padding: 0px;")
        timeline_layout.addWidget(start_label, 2, 0)

        self.start_frame_spin = QSpinBox()
        self.start_frame_spin.setRange(-10000, 10000)
        self.start_frame_spin.setValue(1)
        self.start_frame_spin.setStyleSheet("""
            QSpinBox { background-color: #404040; border: 1px solid #555555; border-radius: 6px; padding: 6px 10px; font-size: 12px; color: #ffffff; min-width: 90px; }
            QSpinBox:focus { border: 2px solid #2ed06a; background-color: #454545; }
            QSpinBox::up-button, QSpinBox::down-button { width: 12px; }
        """
        )
        # Disable wheel changing values
        self.start_frame_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.start_frame_spin.installEventFilter(self._no_wheel_filter)
        timeline_layout.addWidget(self.start_frame_spin, 2, 1)

        end_label = QLabel("End Frame")
        end_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 13px; background: transparent; padding: 0px;")
        timeline_layout.addWidget(end_label, 2, 2)

        self.end_frame_spin = QSpinBox()
        self.end_frame_spin.setRange(-10000, 10000)
        self.end_frame_spin.setValue(100)
        self.end_frame_spin.setStyleSheet("""
            QSpinBox { background-color: #404040; border: 1px solid #555555; border-radius: 6px; padding: 6px 10px; font-size: 12px; color: #ffffff; min-width: 90px; }
            QSpinBox:focus { border: 2px solid #2ed06a; background-color: #454545; }
            QSpinBox::up-button, QSpinBox::down-button { width: 12px; }
        """)
        self.end_frame_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.end_frame_spin.installEventFilter(self._no_wheel_filter)
        timeline_layout.addWidget(self.end_frame_spin, 2, 3)

        # Spacer
        timeline_layout.addItem(QSpacerItem(0, 10, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed), 3, 0, 1, 4)

        # Overrides
        self.override_start_frame_check = QCheckBox("Override start frame (use manual)")
        self.override_start_frame_check.setStyleSheet("""
            QCheckBox { font-weight: 600; color: #e2e8f0; font-size: 12px; padding: 10px 12px 10px 36px; margin: 6px 0; background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b3b3b, stop:1 #313131); border: 1px solid #404040; border-radius: 8px; }
            QCheckBox:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #414141, stop:1 #343434); }
            QCheckBox:checked { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2f2f2f, stop:1 #373737); border: 1px solid #27ae60; }
            QCheckBox:focus { border: 1px solid #6abf8b; }
            QCheckBox::indicator { width: 18px; height: 18px; border-radius: 4px; border: 1px solid #555555; background-color: #3f3f3f; margin-left: 8px; margin-right: 8px; }
            QCheckBox::indicator:checked { background-color: #27ae60; border: 1px solid #27ae60; }
        """)
        self.override_start_frame_check.toggled.connect(self.on_frame_override_toggle)
        timeline_layout.addWidget(self.override_start_frame_check, 4, 0, 1, 2)

        self.override_end_frame_check = QCheckBox("Override end frame (use manual)")
        self.override_end_frame_check.setStyleSheet("""
            QCheckBox { font-weight: 600; color: #e2e8f0; font-size: 12px; padding: 10px 12px 10px 36px; margin: 6px 0; background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b3b3b, stop:1 #313131); border: 1px solid #404040; border-radius: 8px; }
            QCheckBox:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #414141, stop:1 #343434); }
            QCheckBox:checked { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2f2f2f, stop:1 #373737); border: 1px solid #27ae60; }
            QCheckBox:focus { border: 1px solid #6abf8b; }
            QCheckBox::indicator { width: 18px; height: 18px; border-radius: 4px; border: 1px solid #555555; background-color: #3f3f3f; margin-left: 8px; margin-right: 8px; }
            QCheckBox::indicator:checked { background-color: #27ae60; border: 1px solid #27ae60; }
        """)
        self.override_end_frame_check.toggled.connect(self.on_frame_override_toggle)
        timeline_layout.addWidget(self.override_end_frame_check, 4, 2, 1, 2)

        return timeline_group
    
    def create_character_settings_group(self):
        """Create character settings group with compact toolbar and cohesive styling"""
        char_group = QGroupBox("👤 Character Settings")
        char_group.setStyleSheet(
            """
            QGroupBox {
                font-weight: 700;
                font-size: 14px;
                color: #cfd8dc;
                border: 1px solid #4a4a4a;
                border-radius: 6px;
                margin: 10px 0px;
                padding-top: 22px;
                background-color: #353535;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 15px;
                padding: 2px 10px;
                color: #d8e2e7;
                background-color: #353535;
                border: 1px solid #4a4a4a;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                border-bottom-left-radius: 4px;
                border-bottom-right-radius: 4px;
                font-weight: 700;
            }
            """
        )

        char_layout = QGridLayout(char_group)
        char_layout.setSpacing(12)
        char_layout.setContentsMargins(24, 20, 24, 18)
        char_layout.setColumnMinimumWidth(0, 100)
        char_layout.setColumnStretch(0, 0)
        char_layout.setColumnStretch(1, 1)
        char_layout.setColumnStretch(2, 0)

        # Character selection dropdown
        select_label = QLabel("Select Character:")
        select_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 13px; background: transparent; padding: 0px;")
        char_layout.addWidget(select_label, 0, 0)

        self.character_combo = QComboBox()
        self.character_combo.setStyleSheet(
            """
            QComboBox { background-color: #404040; border: 1px solid #555555; border-radius: 6px; padding: 8px 12px; font-size: 12px; color: #ffffff; min-width: 180px; min-height: 20px; }
            QComboBox:focus { border: 2px solid #2ed06a; background-color: #454545; }
            QComboBox::drop-down { width: 28px; border: none; background: transparent; }
            QComboBox::down-arrow { width: 10px; height: 10px; }
            """
        )
        self.populate_character_dropdown()
        self.character_combo.currentTextChanged.connect(self.on_character_changed)
        char_layout.addWidget(self.character_combo, 0, 1)

        # Character name (editable per request)
        name_label = QLabel("Character Name:")
        name_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 13px; background: transparent; padding: 0px;")
        char_layout.addWidget(name_label, 1, 0)

        self.character_name_edit = QLineEdit()
        self.character_name_edit.setText("Sidekick")
        self.character_name_edit.setStyleSheet(
            """
            QLineEdit { background-color: #404040; border: 1px solid #555555; border-radius: 6px; padding: 8px 12px; font-size: 12px; color: #ffffff; min-height: 20px; }
            QLineEdit:focus { border: 2px solid #2ed06a; background-color: #454545; }
            """
        )
        char_layout.addWidget(self.character_name_edit, 1, 1)

        # Save action promoted near name (top-right)
        primary_button_style = (
            """
            QPushButton { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 #27ae60, stop: 1 #219a52); color: white; border: none; border-radius: 6px; padding: 9px 14px; font-weight: 600; font-size: 11px; min-height: 28px; min-width: 120px; }
            QPushButton:hover { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 #2ecc71, stop: 1 #27ae60); }
            QPushButton:pressed { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 #219a52, stop: 1 #1e8449); }
            QPushButton:disabled { background: #2e2e2e; color: #8a8a8a; }
            """
        )
        self.save_character_btn = QPushButton("Save Character")
        self.save_character_btn.setStyleSheet(primary_button_style)
        self.save_character_btn.clicked.connect(self.save_custom_character)
        char_layout.addWidget(self.save_character_btn, 1, 2)

        # Slight space before list/toolbar
        char_layout.addItem(QSpacerItem(0, 8, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed), 2, 0, 1, 3)

        # Character objects list
        objects_label = QLabel("Character Objects:")
        objects_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 13px; background: transparent; padding: 0px;")
        objects_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        objects_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        char_layout.addWidget(objects_label, 3, 0)

        # Toolbar above list (compact Add/Edit/Remove/Clear)
        toolbar_layout = QHBoxLayout()
        toolbar_layout.setSpacing(6)

        outline_btn = (
            """
            QPushButton { background-color: transparent; color: #e2e8f0; border: 1px solid #555555; border-radius: 6px; padding: 6px 10px; font-size: 11px; }
            QPushButton:hover { background-color: #414141; }
            QPushButton:pressed { background-color: #3a3a3a; }
            QPushButton:disabled { color: #8a8a8a; border-color: #444444; }
            """
        )

        self.add_object_btn = QPushButton("＋ Add")
        self.add_object_btn.setStyleSheet(outline_btn)
        self.add_object_btn.setToolTip("Add a new character object")
        self.add_object_btn.clicked.connect(self.add_character_object)
        toolbar_layout.addWidget(self.add_object_btn)

        self.edit_object_btn = QPushButton("✎ Edit")
        self.edit_object_btn.setStyleSheet(outline_btn)
        self.edit_object_btn.setToolTip("Edit selected object")
        self.edit_object_btn.clicked.connect(self.edit_selected_object)
        toolbar_layout.addWidget(self.edit_object_btn)

        self.remove_object_btn = QPushButton("Remove")
        self.remove_object_btn.setStyleSheet(outline_btn)
        self.remove_object_btn.setToolTip("Remove selected object")
        self.remove_object_btn.clicked.connect(self.remove_character_object)
        toolbar_layout.addWidget(self.remove_object_btn)

        self.clear_objects_btn = QPushButton("Clear")
        self.clear_objects_btn.setStyleSheet(outline_btn)
        self.clear_objects_btn.setToolTip("Clear all objects")
        self.clear_objects_btn.clicked.connect(self.clear_character_objects)
        toolbar_layout.addWidget(self.clear_objects_btn)

        toolbar_layout.addStretch()
        char_layout.addLayout(toolbar_layout, 3, 1, 1, 2)

        # List below toolbar
        self.character_objects_list = QListWidget()
        self.character_objects_list.setMaximumHeight(220)
        self.character_objects_list.setStyleSheet(
            """
            QListWidget { background-color: #404040; border: 1px solid #555555; border-radius: 6px; color: #ffffff; font-size: 12px; padding: 4px; }
            QListWidget:focus { border: 2px solid #2ed06a; }
            QListWidget::item { padding: 4px 8px; margin: 0px; border: none; }
            QListWidget::item:selected { background-color: #2f855a; color: white; }
            QListWidget::item:hover { background-color: #484848; }
            QScrollBar:vertical { background: #3a3a3a; width: 8px; margin: 2px; border-radius: 4px; }
            QScrollBar::handle:vertical { background: #5a5a5a; min-height: 20px; border-radius: 4px; }
            QScrollBar::handle:vertical:hover { background: #6a6a6a; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar:horizontal { background: #3a3a3a; height: 8px; margin: 2px; border-radius: 4px; }
            QScrollBar::handle:horizontal { background: #5a5a5a; min-width: 20px; border-radius: 4px; }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
            """
        )
        self.character_objects_list.itemDoubleClicked.connect(self.edit_character_object)
        self.character_objects_list.currentRowChanged.connect(lambda _: self.update_character_toolbar_state())
        self.character_objects_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.character_objects_list.customContextMenuRequested.connect(self.show_character_list_context_menu)
        self.character_objects_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.character_objects_list.setUniformItemSizes(True)
        char_layout.addWidget(self.character_objects_list, 4, 1, 1, 2)
        char_layout.setRowStretch(4, 1)

        # Delete character (single danger action, smaller)
        danger_outline_btn = (
            """
            QPushButton { background-color: transparent; color: #ffd0d0; border: 1px solid #a94442; border-radius: 6px; padding: 6px 10px; font-size: 11px; }
            QPushButton:hover { background-color: #4a1f1f; }
            QPushButton:pressed { background-color: #3b1717; }
            """
        )
        self.delete_character_btn = QPushButton("Delete Character")
        self.delete_character_btn.setStyleSheet(danger_outline_btn)
        self.delete_character_btn.setToolTip("Delete the currently selected custom character")
        self.delete_character_btn.clicked.connect(self.delete_custom_character)
        char_layout.addWidget(self.delete_character_btn, 5, 2, 1, 1)

        # Auto-detection checkbox
        self.auto_detect_check = QCheckBox("Auto-detect character objects")
        self.auto_detect_check.setChecked(True)
        self.auto_detect_check.setStyleSheet(
            """
            QCheckBox { font-weight: 600; color: #e2e8f0; font-size: 12px; padding: 10px 12px 10px 36px; margin: 6px 0; background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b3b3b, stop:1 #313131); border: 1px solid #404040; border-radius: 8px; }
            QCheckBox:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #414141, stop:1 #343434); }
            QCheckBox:checked { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2f2f2f, stop:1 #373737); border: 1px solid #27ae60; }
            QCheckBox:focus { border: 1px solid #6abf8b; }
            QCheckBox::indicator { width: 18px; height: 18px; border-radius: 4px; border: 1px solid #555555; background-color: #3f3f3f; margin-left: 8px; margin-right: 8px; }
            QCheckBox::indicator:checked { background-color: #27ae60; border: 1px solid #27ae60; }
            """
        )
        char_layout.addWidget(self.auto_detect_check, 5, 0, 1, 2)

        # Name matching controls
        match_label = QLabel("Name Matching Mode:")
        match_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 13px; background: transparent; padding: 0px;")
        char_layout.addWidget(match_label, 6, 0)

        self.name_matching_combo = QComboBox()
        self.name_matching_combo.addItems(["exact", "normalized", "fuzzy"])
        self.name_matching_combo.setCurrentText("exact")
        self.name_matching_combo.setStyleSheet(
            """
            QComboBox { background-color: #404040; border: 1px solid #555555; border-radius: 6px; padding: 8px 12px; font-size: 12px; color: #ffffff; min-width: 140px; }
            QComboBox:focus { border: 2px solid #2ed06a; background-color: #454545; }
            QComboBox::drop-down { width: 28px; border: none; background: transparent; }
            QComboBox::down-arrow { width: 10px; height: 10px; }
            """
        )
        char_layout.addWidget(self.name_matching_combo, 6, 1)

        threshold_label = QLabel("Fuzzy Threshold (0.0–1.0):")
        threshold_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 13px; background: transparent; padding: 0px;")
        char_layout.addWidget(threshold_label, 7, 0)

        self.fuzzy_threshold_spin = QSpinBox()
        self.fuzzy_threshold_spin.setRange(0, 100)
        self.fuzzy_threshold_spin.setValue(80)
        self.fuzzy_threshold_spin.setSuffix(" %")
        self.fuzzy_threshold_spin.setStyleSheet(
            """
            QSpinBox { background-color: #404040; border: 1px solid #555555; border-radius: 6px; padding: 6px 10px; font-size: 12px; color: #ffffff; min-width: 90px; }
            QSpinBox:focus { border: 2px solid #2ed06a; background-color: #454545; }
            QSpinBox::up-button, QSpinBox::down-button { width: 12px; }
            """
        )
        self.fuzzy_threshold_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.fuzzy_threshold_spin.installEventFilter(self._no_wheel_filter)
        char_layout.addWidget(self.fuzzy_threshold_spin, 7, 1)

        # Cross-character search toggle
        self.cross_character_check = QCheckBox("Enable cross-character search")
        self.cross_character_check.setToolTip(
            "When enabled, name matching may select nodes outside the selected character's hierarchy.\n"
            "When disabled (default), matches are scoped to the selected character to avoid leakage."
        )
        self.cross_character_check.setStyleSheet(
            """
            QCheckBox { font-weight: 600; color: #e2e8f0; font-size: 12px; padding: 10px 12px 10px 36px; margin: 6px 0; background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b3b3b, stop:1 #313131); border: 1px solid #404040; border-radius: 8px; }
            QCheckBox:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #414141, stop:1 #343434); }
            QCheckBox:checked { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2f2f2f, stop:1 #373737); border: 1px solid #27ae60; }
            QCheckBox:focus { border: 1px solid #6abf8b; }
            QCheckBox::indicator { width: 18px; height: 18px; border-radius: 4px; border: 1px solid #555555; background-color: #3f3f3f; margin-left: 8px; margin-right: 8px; }
            QCheckBox::indicator:checked { background-color: #27ae60; border: 1px solid #27ae60; }
            """
        )
        char_layout.addWidget(self.cross_character_check, 8, 0, 1, 2)

        # Initialize toolbar state
        self.update_character_toolbar_state()

        return char_group
    
    def create_alembic_settings_group(self):
        """Create alembic settings group with unified neutral styling"""
        alembic_group = QGroupBox("⬡ Alembic Export Settings")
        alembic_group.setStyleSheet("""
            QGroupBox { font-weight: 600; font-size: 14px; color: #cfd8dc; border: 1px solid #4a4a4a; border-radius: 6px; margin: 10px 0; padding-top: 20px; background-color: #353535; }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 15px;
                padding: 2px 10px;
                color: #d8e2e7;
                background-color: #353535;
                border: 1px solid #4a4a4a;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                border-bottom-left-radius: 4px;
                border-bottom-right-radius: 4px;
                font-weight: 700;
            }
        """)
        alembic_layout = QGridLayout(alembic_group)
        alembic_layout.setSpacing(16)
        alembic_layout.setContentsMargins(24, 24, 24, 20)
        
        checkbox_style = """
            /* Neumorphic tile checkbox (Alembic options) */
            QCheckBox { font-weight: 600; color: #e2e8f0; font-size: 13px; padding: 10px 12px 10px 36px; margin: 6px 0; background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b3b3b, stop:1 #313131); border: 1px solid #404040; border-radius: 8px; }
            QCheckBox:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #414141, stop:1 #343434); }
            QCheckBox:checked { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2f2f2f, stop:1 #373737); border: 1px solid #27ae60; }
            QCheckBox:focus { border: 1px solid #6abf8b; }
            QCheckBox::indicator { width: 18px; height: 18px; border-radius: 4px; border: 1px solid #555555; background-color: #3f3f3f; margin-left: 8px; margin-right: 8px; }
            QCheckBox::indicator:checked { background-color: #27ae60; border: 1px solid #27ae60; }
        """
        
        # Checkboxes for various options
        self.write_visibility_check = QCheckBox("Write Visibility")
        self.write_visibility_check.setChecked(True)
        self.write_visibility_check.setStyleSheet(checkbox_style)
        alembic_layout.addWidget(self.write_visibility_check, 0, 0)
        
        self.write_colors_check = QCheckBox("Write Color Sets")
        self.write_colors_check.setChecked(True)
        self.write_colors_check.setStyleSheet(checkbox_style)
        alembic_layout.addWidget(self.write_colors_check, 0, 1)
        
        self.write_facesets_check = QCheckBox("Write Face Sets")
        self.write_facesets_check.setChecked(True)
        self.write_facesets_check.setStyleSheet(checkbox_style)
        alembic_layout.addWidget(self.write_facesets_check, 1, 0)
        
        self.write_uvs_check = QCheckBox("Write UVs")
        self.write_uvs_check.setChecked(True)
        self.write_uvs_check.setStyleSheet(checkbox_style)
        alembic_layout.addWidget(self.write_uvs_check, 1, 1)
        
        self.whole_frame_geo_check = QCheckBox("Whole Frame Geometry")
        self.whole_frame_geo_check.setChecked(True)
        self.whole_frame_geo_check.setStyleSheet(checkbox_style)
        alembic_layout.addWidget(self.whole_frame_geo_check, 2, 0)
        
        self.world_space_check = QCheckBox("World Space")
        self.world_space_check.setChecked(True)
        self.world_space_check.setStyleSheet(checkbox_style)
        alembic_layout.addWidget(self.world_space_check, 2, 1)
        
        # Step size
        step_label = QLabel("Step Size")
        step_label.setStyleSheet("font-weight: 600; color: #e2e8f0; font-size: 12px;")
        alembic_layout.addWidget(step_label, 3, 0)
        
        self.step_size_spin = QSpinBox()
        self.step_size_spin.setRange(1, 10)
        self.step_size_spin.setValue(1)
        self.step_size_spin.setStyleSheet("""
            QSpinBox { background-color: #404040; border: 1px solid #555555; border-radius: 6px; padding: 6px 10px; font-size: 12px; color: #ffffff; min-width: 90px; }
            QSpinBox:focus { border: 2px solid #2ed06a; background-color: #454545; }
            QSpinBox::up-button, QSpinBox::down-button { width: 12px; }
        """)
        self.step_size_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.step_size_spin.installEventFilter(self._no_wheel_filter)
        alembic_layout.addWidget(self.step_size_spin, 3, 1)
        
        return alembic_group
    
    def create_settings_buttons(self):
        """Create settings action buttons with enhanced styling"""
        button_layout = QHBoxLayout()
        button_layout.setSpacing(15)
        button_layout.setContentsMargins(20, 10, 20, 10)
        
        # Save Settings Button
        save_btn = QPushButton("💾 Save Settings")
        save_btn.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #27ae60, stop: 1 #219a52);
                color: white;
                border: none;
                border-radius: 8px;
                padding: 12px 24px;
                font-weight: 600;
                font-size: 12px;
                min-width: 120px;
            }
            QPushButton:hover {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #2ecc71, stop: 1 #27ae60);
            }
            QPushButton:pressed {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #219a52, stop: 1 #1e8449);
            }
        """)
        save_btn.clicked.connect(self.save_settings)
        button_layout.addWidget(save_btn)
        
        # Load Settings Button
        load_btn = QPushButton("📂 Load Settings")
        load_btn.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #3498db, stop: 1 #2980b9);
                color: white;
                border: none;
                border-radius: 8px;
                padding: 12px 24px;
                font-weight: 600;
                font-size: 12px;
                min-width: 120px;
            }
            QPushButton:hover {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #5dade2, stop: 1 #3498db);
            }
            QPushButton:pressed {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #2980b9, stop: 1 #21618c);
            }
        """)
        load_btn.clicked.connect(self.load_settings)
        button_layout.addWidget(load_btn)
        
        # Reset to Defaults Button
        reset_btn = QPushButton("🔄 Reset to Defaults")
        reset_btn.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #e67e22, stop: 1 #d35400);
                color: white;
                border: none;
                border-radius: 8px;
                padding: 12px 24px;
                font-weight: 600;
                font-size: 12px;
                min-width: 120px;
            }
            QPushButton:hover {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #f39c12, stop: 1 #e67e22);
            }
            QPushButton:pressed {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #d35400, stop: 1 #a04000);
            }
        """)
        reset_btn.clicked.connect(self.reset_settings)
        button_layout.addWidget(reset_btn)
        
        button_layout.addStretch()  # Push buttons to the left
        
        return button_layout
    
    def create_export_tab(self):
        """Create the export control tab"""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        # File list group
        files_group = QGroupBox("Maya Files to Process")
        files_layout = QVBoxLayout(files_group)

        # Scan button
        scan_btn = QPushButton("Scan for Maya Files")
        scan_btn.clicked.connect(self.scan_maya_files)
        files_layout.addWidget(scan_btn)

        # File table with character selection
        self.file_table = QTableWidget()
        self.file_table.setColumnCount(3)
        self.file_table.setHorizontalHeaderLabels(["Maya File", "Characters to Export", "Status"])
        self.file_table.horizontalHeader().setStretchLastSection(True)
        self.file_table.setAlternatingRowColors(True)
        self.file_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.file_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_table.customContextMenuRequested.connect(self.show_file_context_menu)

        # Enhanced table styling to match app theme
        self.file_table.setStyleSheet(
            """
            QTableWidget {
                background-color: #2b2b2b;
                border: 1px solid #404040;
                border-radius: 8px;
                gridline-color: #404040;
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                color: #ffffff;
            }
            QTableWidget::item {
                padding: 8px;
                border-bottom: 1px solid #404040;
                background-color: #2b2b2b;
            }
            QTableWidget::item:selected {
                background-color: #0078d4;
                color: #ffffff;
            }
            QTableWidget::item:alternate {
                background-color: #323232;
            }
            QHeaderView::section {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #404040, stop: 1 #2b2b2b);
                color: #ffffff;
                padding: 8px;
                border: 1px solid #404040;
                border-left: none;
                font-weight: 600;
                font-size: 11px;
            }
            QHeaderView::section:first {
                border-left: 1px solid #404040;
                border-top-left-radius: 6px;
            }
            QHeaderView::section:last {
                border-top-right-radius: 6px;
            }
            """
        )

        # Set column widths
        header = self.file_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)  # File name
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)  # Character chips get the available space
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)  # Status

        files_layout.addWidget(self.file_table)

        # File management buttons
        file_buttons_layout = QHBoxLayout()

        # Import character list button
        self.import_list_btn = QPushButton("📄 Import Character List")
        self.import_list_btn.clicked.connect(self.import_character_list)
        self.import_list_btn.setToolTip("Import character assignments from text file\nFormat: Shot11:Sidekick or Shot26:Hero\\nShot26:Sidekick")
        file_buttons_layout.addWidget(self.import_list_btn)

        # Export character list button
        self.export_list_btn = QPushButton("💾 Export Character List")
        self.export_list_btn.clicked.connect(self.export_character_list)
        self.export_list_btn.setToolTip("Export current character assignments to text file")
        file_buttons_layout.addWidget(self.export_list_btn)

        file_buttons_layout.addStretch()  # Add some spacing

        # Delete selected files button
        self.delete_selected_btn = QPushButton("Delete Selected Files")
        self.delete_selected_btn.clicked.connect(self.delete_selected_files)
        self.delete_selected_btn.setEnabled(False)  # Initially disabled
        self.delete_selected_btn.setShortcut("Delete")  # Keyboard shortcut
        self.delete_selected_btn.setToolTip("Delete selected files from export list (Delete key)")
        file_buttons_layout.addWidget(self.delete_selected_btn)

        # Clear all files button
        self.clear_files_btn = QPushButton("Clear All Files")
        self.clear_files_btn.clicked.connect(self.clear_all_files)
        self.clear_files_btn.setEnabled(False)  # Initially disabled
        self.clear_files_btn.setShortcut("Ctrl+Delete")  # Keyboard shortcut
        self.clear_files_btn.setToolTip("Clear all files from export list (Ctrl+Delete)")
        file_buttons_layout.addWidget(self.clear_files_btn)

        file_buttons_layout.addStretch()  # Push buttons to the left

        files_layout.addLayout(file_buttons_layout)

        # Connect table selection change to update button states
        self.file_table.selectionModel().selectionChanged.connect(self.update_file_button_states)

        layout.addWidget(files_group)

        # Export control group
        export_group = QGroupBox("Export Control")
        export_layout = QHBoxLayout(export_group)

        # Parallel workers row
        workers_row = QHBoxLayout()
        workers_label = QLabel("Parallel workers")
        workers_label.setToolTip("Number of simultaneous Maya export processes")
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 8)
        self.workers_spin.setValue(1)
        # Prevent accidental scroll changes
        try:
            self.workers_spin.installEventFilter(self._no_wheel_filter)
            self.workers_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
        except Exception:
            pass
        workers_row.addWidget(workers_label)
        workers_row.addWidget(self.workers_spin)
        export_layout.addLayout(workers_row)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)
        self.progress_bar.setMinimumWidth(220)

        # Export button
        self.export_btn = QPushButton("Start Export")
        self.export_btn.clicked.connect(self.start_export)
        # Disabled until at least one eligible row exists
        self.export_btn.setEnabled(False)

        # Stop button
        self.stop_btn = QPushButton("Stop Export")
        self.stop_btn.clicked.connect(self.stop_export)
        self.stop_btn.setEnabled(False)
        export_layout.addWidget(self.export_btn)
        export_layout.addWidget(self.stop_btn)
        export_layout.addWidget(self.progress_bar, 1)

        layout.addWidget(export_group)

        return tab
    
    def create_results_tab(self):
        """Create the results display tab"""
        tab = QWidget()
        tab.setStyleSheet(
            """
            QWidget { background-color: #2b2b2b; color: #ffffff; }
            """
        )
        layout = QVBoxLayout(tab)

        splitter = QSplitter(Qt.Orientation.Vertical)
        layout.addWidget(splitter)

        # Results group
        results_group = QGroupBox("Export Results")
        results_group.setStyleSheet(
            """
            QGroupBox { font-weight: 600; font-size: 14px; color: #cfd8dc; border: 1px solid #4a4a4a; border-radius: 6px; margin: 10px 0; padding-top: 20px; background-color: #353535; }
            QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 15px; padding: 2px 10px; color: #d8e2e7; background-color: #353535; border: 1px solid #4a4a4a; border-top-left-radius: 6px; border-top-right-radius: 6px; border-bottom-left-radius: 4px; border-bottom-right-radius: 4px; font-weight: 700; }
            """
        )
        results_layout = QVBoxLayout(results_group)

        # Summary bar with chips
        summary_row = QHBoxLayout()
        summary_row.setSpacing(12)
        self.results_summary_label = QLabel("No results yet")
        self.results_summary_label.setStyleSheet("color: #cfd8dc; font-weight: 600;")
        # Hide the legacy text summary to avoid redundancy with chips
        self.results_summary_label.setVisible(False)
        summary_row.addWidget(self.results_summary_label)
        summary_row.addStretch()

        chip_base = "padding: 4px 10px; border-radius: 12px; font-weight: 600; color: #e6f4ea;"
        self.summary_processed_chip = QLabel("Processed: 0")
        self.summary_processed_chip.setStyleSheet(f"background-color: #495057; {chip_base}")
        self.summary_success_chip = QLabel("Success: 0")
        self.summary_success_chip.setStyleSheet(f"background-color: #2e7d32; {chip_base}")
        self.summary_failed_chip = QLabel("Failed: 0")
        self.summary_failed_chip.setStyleSheet(f"background-color: #c62828; {chip_base}")

        summary_row.addWidget(self.summary_processed_chip)
        summary_row.addWidget(self.summary_success_chip)
        summary_row.addWidget(self.summary_failed_chip)
        results_layout.addLayout(summary_row)

        # Table styling
        self.results_table = QTableWidget(0, 7)
        self.results_table.setHorizontalHeaderLabels([
            "Worker", "Maya File", "Character", "Objects", "Items", "Status", "Output File"
        ])
        hdr = self.results_table.horizontalHeader()
        hdr.setStretchLastSection(True)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)  # Worker
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)            # Maya File
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)   # Character
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)   # Objects
        # Make the Items column interactive with a sensible default width
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)        # Items
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)   # Status
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)            # Output File
        # Default column width for Items and a reasonable minimum for all
        try:
            self.results_table.setColumnWidth(4, 140)
            hdr.setMinimumSectionSize(80)
        except Exception:
            pass
        self.results_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.results_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.results_table.setAlternatingRowColors(True)
        self.results_table.setSortingEnabled(True)
        self.results_table.setStyleSheet(
            """
            QTableWidget { background-color: #2f2f2f; gridline-color: #444; border: 1px solid #444; border-radius: 6px; }
            QHeaderView::section { background-color: #3a3a3a; color: #e0e0e0; padding: 8px; border: 1px solid #444; font-weight: 600; }
            QTableWidget::item { padding: 6px; }
            QTableWidget::item:selected { background-color: #355b3a; }
            """
        )
        # Hide row numbers and increase row height slightly to avoid button clipping
        self.results_table.verticalHeader().setVisible(False)
        self.results_table.verticalHeader().setDefaultSectionSize(34)
        results_layout.addWidget(self.results_table)

        # Legacy list (kept for quick scan) with toggle to show/hide
        legacy_toggle_row = QHBoxLayout()
        self.show_legacy_list_check = QCheckBox("Show legacy list")
        self.show_legacy_list_check.setChecked(False)
        legacy_toggle_row.addWidget(self.show_legacy_list_check)
        legacy_toggle_row.addStretch()
        results_layout.addLayout(legacy_toggle_row)

        self.results_list = QListWidget()
        self.results_list.setMaximumHeight(90)
        self.results_list.setStyleSheet(
            """
            QListWidget { background-color: #2f2f2f; border: 1px solid #444; border-radius: 6px; }
            QListWidget::item { padding: 4px 6px; }
            """
        )
        self.results_list.setVisible(False)
        self.show_legacy_list_check.toggled.connect(self.results_list.setVisible)
        results_layout.addWidget(self.results_list)

        # Clear results button
        clear_btn = QPushButton("Clear Results")
        clear_btn.setStyleSheet(
            """
            QPushButton { background-color: #3f3f3f; color: #e2e8f0; border: 1px solid #555555; border-radius: 8px; padding: 8px 14px; font-weight: 600; font-size: 12px; }
            QPushButton:hover { background-color: #474747; }
            QPushButton:pressed { background-color: #3a3a3a; }
            """
        )
        clear_btn.clicked.connect(self.clear_results)
        results_layout.addWidget(clear_btn)

        # Add results group to splitter
        results_container = QWidget()
        rc_layout = QVBoxLayout(results_container)
        rc_layout.setContentsMargins(0, 0, 0, 0)
        rc_layout.addWidget(results_group)
        splitter.addWidget(results_container)

        # Console output group
        console_group = QGroupBox("Console Output")
        console_group.setStyleSheet(
            """
            QGroupBox { font-weight: 600; font-size: 14px; color: #cfd8dc; border: 1px solid #4a4a4a; border-radius: 6px; margin: 10px 0; padding-top: 20px; background-color: #353535; }
            QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 15px; padding: 2px 10px; color: #d8e2e7; background-color: #353535; border: 1px solid #4a4a4a; border-top-left-radius: 6px; border-top-right-radius: 6px; border-bottom-left-radius: 4px; border-bottom-right-radius: 4px; font-weight: 700; }
            """
        )
        console_layout = QVBoxLayout(console_group)

        self.console_output = QTextEdit()
        self.console_output.setReadOnly(True)
        self.console_output.setFont(QFont("Consolas", 9))
        self.console_output.setStyleSheet(
            """
            QTextEdit { background-color: #1f1f1f; color: #e0e0e0; border: 1px solid #444; border-radius: 6px; }
            """
        )
        console_layout.addWidget(self.console_output)

        # Console actions row
        console_actions = QHBoxLayout()
        # Add a small right margin so the button doesn't hug the border
        console_actions.setContentsMargins(0, 0, 8, 0)
        self.console_autoscroll = QCheckBox("Auto-scroll")
        self.console_autoscroll.setChecked(True)
        console_actions.addWidget(self.console_autoscroll)
        console_actions.addStretch()
        clear_console_btn = QPushButton("Clear Console")
        clear_console_btn.setStyleSheet(
            """
            QPushButton { background-color: #3f3f3f; color: #e2e8f0; border: 1px solid #555555; border-radius: 8px; padding: 6px 12px; font-weight: 600; font-size: 12px; }
            QPushButton:hover { background-color: #474747; }
            QPushButton:pressed { background-color: #3a3a3a; }
            """
        )
        clear_console_btn.clicked.connect(self.clear_console)
        console_actions.addWidget(clear_console_btn)
        console_layout.addLayout(console_actions)

        console_container = QWidget()
        cc_layout = QVBoxLayout(console_container)
        cc_layout.setContentsMargins(0, 0, 0, 0)
        cc_layout.addWidget(console_group)
        splitter.addWidget(console_container)

        splitter.setSizes([450, 250])

        return tab

    def add_result_row(self, payload: dict):
        """Add a row to the results table from structured payload."""
        try:
            # If sorting is enabled, temporarily disable it during insertion to avoid
            # rows being re-ordered while we populate cells (which causes blank/misaligned cells).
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

            # Check if there's already a progress row for this file/character
            progress_key = f"{maya_file}|{character}"
            row = -1
            
            # Search for existing row
            for r in range(self.results_table.rowCount()):
                maya_file_item = self.results_table.item(r, 1)
                character_item = self.results_table.item(r, 2)
                if maya_file_item and character_item:
                    existing_key = f"{maya_file_item.text()}|{character_item.text()}"
                    if existing_key == progress_key:
                        row = r
                        break
            
            # If no existing row found, create a new one
            if row == -1:
                row = self.results_table.rowCount()
                self.results_table.insertRow(row)

            # Set columns: Worker, Maya File, Character, Objects
            self.results_table.setItem(row, 0, QTableWidgetItem(str(worker)))
            self.results_table.setItem(row, 1, QTableWidgetItem(str(maya_file)))
            self.results_table.setItem(row, 2, QTableWidgetItem(str(character)))
            self.results_table.setItem(row, 3, QTableWidgetItem(str(obj_count if obj_count is not None else "")))
            # Items cell: compact label + View button
            items_widget = QWidget()
            hl = QHBoxLayout(items_widget)
            hl.setContentsMargins(0, 0, 0, 0)
            items_label = QLabel(f"Items ({len(objects)})" if objects else "Items (0)")
            view_btn = QPushButton("View")
            view_btn.setFixedHeight(24)
            view_btn.setStyleSheet(
                """
                QPushButton { background-color: #3f3f3f; color: #e2e8f0; border: 1px solid #555555; border-radius: 6px; padding: 4px 10px; font-weight: 600; font-size: 11px; }
                QPushButton:hover { background-color: #474747; }
                QPushButton:pressed { background-color: #3a3a3a; }
                """
            )
            # stash objects on the button
            view_btn.setProperty("objects", objects)
            view_btn.setProperty("title", f"{maya_file} - {character}")
            view_btn.clicked.connect(lambda _, b=view_btn: self.show_items_dialog(b.property("title"), b.property("objects") or []))
            hl.addWidget(items_label)
            hl.addStretch()
            hl.addWidget(view_btn)
            self.results_table.setCellWidget(row, 4, items_widget)

            # Status chip
            status_label = QLabel("✓ Success" if success else "✗ Failed")
            status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            status_label.setStyleSheet(
                "background-color: #2e7d32; color: white; padding: 2px 8px; border-radius: 10px;" if success else
                "background-color: #c62828; color: white; padding: 2px 8px; border-radius: 10px;"
            )
            self.results_table.setCellWidget(row, 5, status_label)
            self.results_table.setItem(row, 6, QTableWidgetItem(str(output_file)))

            # Update summary
            self.update_results_summary()

            # Restore sorting and re-apply the previous sort order
            if was_sorting:
                self.results_table.setSortingEnabled(True)
                try:
                    self.results_table.sortItems(sort_col, sort_order)
                except Exception:
                    pass
        except Exception as e:
            # Non-fatal; still visible in legacy list
            self.console_output.append(f"Warning: failed to add row to results table: {e}")

    def show_items_dialog(self, title: str, items_list: list):
        """Small modal dialog to show exported items list."""
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Exported Items - {title}")
        v = QVBoxLayout(dlg)
        info = QLabel(f"{len(items_list)} item(s)")
        v.addWidget(info)
        lw = QListWidget()
        lw.setStyleSheet(
            """
            QListWidget { background-color: #2f2f2f; border: 1px solid #444; border-radius: 6px; }
            QListWidget::item { padding: 4px 6px; }
            """
        )
        for it in items_list:
            lw.addItem(it)
        v.addWidget(lw)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(dlg.reject)
        btns.accepted.connect(dlg.accept)
        v.addWidget(btns)
        dlg.resize(520, 380)
        dlg.exec()

    def update_results_summary(self):
        total = self.results_table.rowCount()
        success = 0
        for r in range(total):
            w = self.results_table.cellWidget(r, 5)
            if isinstance(w, QLabel):
                status_text = w.text()
                # Check for various success indicators
                if any(indicator in status_text for indicator in ["✓ Success", "Success", "✓"]):
                    success += 1
        failed = total - success
        self.results_summary_label.setText(f"Processed: {total} • Success: {success} • Failed: {failed}")
        # Update chips if present
        if hasattr(self, 'summary_processed_chip'):
            self.summary_processed_chip.setText(f"Processed: {total}")
        if hasattr(self, 'summary_success_chip'):
            self.summary_success_chip.setText(f"Success: {success}")
        if hasattr(self, 'summary_failed_chip'):
            self.summary_failed_chip.setText(f"Failed: {failed}")
    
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
        """Enable/disable Edit/Remove/Clear based on selection & list content"""
        has_items = self.character_objects_list.count() > 0
        has_selection = self.character_objects_list.currentRow() >= 0
        self.edit_object_btn.setEnabled(has_selection)
        self.remove_object_btn.setEnabled(has_selection)
        self.clear_objects_btn.setEnabled(has_items)

    def show_character_list_context_menu(self, pos):
        """Context menu on the character objects list"""
        if not self.character_objects_list.isEnabled():
            return
        menu = QMenu(self)
        add_action = menu.addAction("＋ Add")
        edit_action = menu.addAction("✎ Edit")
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
        
        # Set minimum row height for better character display
        for row in range(len(maya_files)):
            self.file_table.setRowHeight(row, 55)  # Slightly increased for better spacing
        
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
            file_item.setData(Qt.ItemDataRole.UserRole, str(file_path))  # Store full path
            file_item.setFlags(file_item.flags() & ~Qt.ItemFlag.ItemIsEditable)  # Read-only
            self.file_table.setItem(row, 0, file_item)
            
            # Column 1: Characters list (initially with auto-detected character)
            characters_widget = QWidget()
            characters_layout = QHBoxLayout(characters_widget)  # Changed to horizontal layout
            characters_layout.setContentsMargins(4, 4, 4, 4)
            characters_layout.setSpacing(4)
            characters_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)  # Force left alignment
            
            # Make the widget scrollable if needed
            characters_widget.setMinimumHeight(30)
            characters_widget.setMaximumHeight(60)  # Allow some vertical space
            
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
            
            # Column 2: Status with enhanced styling
            status_item = QTableWidgetItem("Ready")
            status_item.setFlags(status_item.flags() & ~Qt.ItemFlag.ItemIsEditable)  # Read-only
            
            # Style the status item
            status_item.setFont(QFont("Comfortaa", 9, QFont.Weight.Bold))
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            
            self.file_table.setItem(row, 2, status_item)
            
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
        """Try to detect character from filename"""
        filename_lower = filename.lower()
        if "sidekick" in filename_lower:
            return "Sidekick"
        elif "rival" in filename_lower:
            return "Rival"
        elif "hero" in filename_lower:
            return "Hero"
        return "Not Selected"
    
    def update_character_display(self, file_data):
        """Update the character display for a file"""
        layout = file_data['layout']
        
        # Clear existing widgets
        for i in reversed(range(layout.count())):
            child = layout.itemAt(i).widget()
            if child:
                child.setParent(None)
        
        # Add character labels with remove buttons in horizontal layout
        for i, character in enumerate(file_data['characters']):
            char_widget = QWidget()
            char_layout = QHBoxLayout(char_widget)
            char_layout.setContentsMargins(2, 1, 2, 1)
            char_layout.setSpacing(2)
            char_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)  # Force left alignment for each character widget
            
            # Character label with styling; neutral style for "Not Selected"
            char_label = QLabel(character)
            if character == "Not Selected":
                char_label.setStyleSheet(
                    """
                    QLabel {
                        background: #3a3f47;
                        color: #cbd5e0;
                        padding: 4px 12px;
                        border-radius: 6px;
                        border: 1px solid #4a4f57;
                        font-weight: 600;
                        font-size: 11px;
                        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                        text-align: left;
                    }
                    """
                )
            else:
                char_label.setStyleSheet(
                    """
                    QLabel { 
                        background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                                  stop: 0 #4a5568, stop: 1 #2d3748); 
                        color: #e2e8f0;
                        padding: 4px 12px; 
                        border-radius: 6px;
                        border: 1px solid #4a5568;
                        font-weight: 600;
                        font-size: 11px;
                        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                        text-align: left;
                    }
                    QLabel:hover {
                        background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                                  stop: 0 #5a6578, stop: 1 #3d4852);
                        border: 1px solid #5a6578;
                        color: #f7fafc;
                    }
                    """
                )
            char_label.setMinimumWidth(70)
            char_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            char_layout.addWidget(char_label)
            
            # Remove button with dark theme styling (show for ALL characters)
            remove_btn = QPushButton("✕")
            remove_btn.setObjectName("characterRemoveButton")
            remove_btn.setText("×")
            remove_btn.setFixedSize(24, 24)
            remove_btn.setStyleSheet("""
                QPushButton { 
                    background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                              stop: 0 #e53e3e, stop: 1 #c53030);
                    color: #ffffff;
                    border: 1px solid #e53e3e;
                    border-radius: 9px; 
                    font-weight: bold;
                    font-size: 10px;
                    font-family: 'Segoe UI', Arial, sans-serif;
                }
                QPushButton:hover {
                    background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                              stop: 0 #fc8181, stop: 1 #e53e3e);
                    border: 1px solid #fc8181;
                    color: #ffffff;
                }
                QPushButton:pressed {
                    background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                              stop: 0 #c53030, stop: 1 #9c1d1d);
                }
            """)
            # Disable remove on the single "Not Selected" placeholder; otherwise enable
            if character == "Not Selected" and len(file_data['characters']) == 1:
                remove_btn.setEnabled(False)
                remove_btn.setToolTip("Add a character to replace 'Not Selected'")
            else:
                remove_btn.setToolTip("Remove this character from export")
                remove_btn.clicked.connect(
                    lambda checked=False, host=file_data.get('widget'), char=character:
                    self.remove_character_from_file(self.find_character_widget_row(host), char)
                )
            char_layout.addWidget(remove_btn)
            
            layout.addWidget(char_widget)
        
        self.append_add_character_button(layout, file_data.get('row'), file_data.get('widget'))

    def find_character_widget_row(self, characters_widget):
        """Resolve a character cell's current row after table rebuilds/deletions."""
        if characters_widget is None:
            return -1
        for row in range(self.file_table.rowCount()):
            if self.file_table.cellWidget(row, 1) is characters_widget:
                return row
        return -1

    def create_add_character_button(self, row, characters_widget=None):
        """Create the compact add button shown at the end of each shot's character list."""
        button = QPushButton("+")
        button.setObjectName("characterAddButton")
        button.setFixedSize(24, 24)
        button.setToolTip("Add another character to this shot")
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
        """Create a character widget with label and remove button"""
        char_widget = QWidget()
        char_layout = QHBoxLayout(char_widget)
        char_layout.setContentsMargins(2, 1, 2, 1)
        char_layout.setSpacing(2)
        char_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        
        # Character label with styling
        char_label = QLabel(character)
        if character == "Not Selected":
            char_label.setStyleSheet("""
                QLabel {
                    background: #3a3f47;
                    color: #cbd5e0;
                    padding: 4px 12px;
                    border-radius: 6px;
                    border: 1px solid #4a4f57;
                    font-weight: 600;
                    font-size: 11px;
                    font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                    text-align: left;
                }
            """)
        else:
            char_label.setStyleSheet("""
                QLabel { 
                    background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                              stop: 0 #4a5568, stop: 1 #2d3748); 
                    color: #e2e8f0;
                    padding: 4px 12px; 
                    border-radius: 6px;
                    border: 1px solid #4a5568;
                    font-weight: 600;
                    font-size: 11px;
                    font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                    text-align: left;
                }
                QLabel:hover {
                    background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                              stop: 0 #5a6578, stop: 1 #3d4852);
                    border: 1px solid #5a6578;
                    color: #f7fafc;
                }
            """)
        char_label.setMinimumWidth(70)
        char_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        char_layout.addWidget(char_label)
        
        # Remove button
        remove_btn = QPushButton("✕")
        remove_btn.setObjectName("characterRemoveButton")
        remove_btn.setText("×")
        remove_btn.setFixedSize(24, 24)
        remove_btn.setStyleSheet("""
            QPushButton { 
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #e53e3e, stop: 1 #c53030);
                color: #ffffff;
                border: 1px solid #e53e3e;
                border-radius: 9px; 
                font-weight: bold;
                font-size: 10px;
                font-family: 'Segoe UI', Arial, sans-serif;
            }
            QPushButton:hover {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #fc8181, stop: 1 #e53e3e);
                border: 1px solid #fc8181;
                color: #ffffff;
            }
            QPushButton:pressed {
                background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
                                          stop: 0 #c53030, stop: 1 #9c1d1d);
            }
        """)
        
        if character == "Not Selected":
            remove_btn.setEnabled(False)
            remove_btn.setToolTip("Add a character to replace 'Not Selected'")
        else:
            remove_btn.setToolTip("Remove this character from export")
            # Connect remove functionality
            remove_btn.clicked.connect(lambda: self.remove_character_from_file(row, character))
        
        char_layout.addWidget(remove_btn)
        char_layout.addStretch()
        
        return char_widget
    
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
            import_action = context_menu.addAction("📄 Import Character List")
            import_action.triggered.connect(self.import_character_list)
            
            export_action = context_menu.addAction("💾 Export Character List") 
            export_action.triggered.connect(self.export_character_list)
            
            context_menu.addSeparator()
            clear_action = context_menu.addAction("🧹 Clear All Files")
            clear_action.triggered.connect(self.clear_all_files)
            
            context_menu.addSeparator()
            rescan_action = context_menu.addAction("🔄 Rescan Directory")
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
            env = {"EXPORT_WORKER_ID": str(wid), "EXPORT_WORKERS_COUNT": str(workers_count), "EXPORT_PLAN_JSON": tmp_path}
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
        """Handle progress updates from export workers."""
        # Only process if we have valid file and character names
        if not file_name or not character_name:
            return
            
        # Find or create a row for this file/character combination
        progress_key = f"{file_name}|{character_name}"
        
        # Search for existing row
        row_index = -1
        for row in range(self.results_table.rowCount()):
            maya_file_item = self.results_table.item(row, 1)
            character_item = self.results_table.item(row, 2)
            if maya_file_item and character_item:
                existing_key = f"{maya_file_item.text()}|{character_item.text()}"
                if existing_key == progress_key:
                    row_index = row
                    break
        
        # If no existing row found, create a placeholder row
        if row_index == -1:
            row_index = self.results_table.rowCount()
            self.results_table.insertRow(row_index)
            
            # Find which worker sent this progress update
            sender_worker = self.sender()
            worker_id = "W?"
            if hasattr(sender_worker, 'worker_id'):
                worker_id = f"W{sender_worker.worker_id}"
            
            # Set basic info
            self.results_table.setItem(row_index, 0, QTableWidgetItem(worker_id))  # Worker
            self.results_table.setItem(row_index, 1, QTableWidgetItem(file_name))  # Maya File
            self.results_table.setItem(row_index, 2, QTableWidgetItem(character_name))  # Character
            self.results_table.setItem(row_index, 3, QTableWidgetItem(""))  # Objects (empty for now)
            
            # Empty Items widget placeholder
            items_widget = QWidget()
            hl = QHBoxLayout(items_widget)
            hl.setContentsMargins(0, 0, 0, 0)
            items_label = QLabel("Items (0)")
            hl.addWidget(items_label)
            self.results_table.setCellWidget(row_index, 4, items_widget)
            
            # Empty output file
            self.results_table.setItem(row_index, 6, QTableWidgetItem(""))  # Output File
        
        # Update status with percentage
        if percentage < 100:
            status_text = f"Exporting {percentage}%"
            status_label = QLabel(status_text)
            status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            status_label.setStyleSheet(
                "background-color: #2563eb; color: white; border-radius: 6px; padding: 4px 8px; font-weight: 600; font-size: 11px;"
            )
        else:
            status_text = "Processing..."
            status_label = QLabel(status_text)
            status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            status_label.setStyleSheet(
                "background-color: #059669; color: white; border-radius: 6px; padding: 4px 8px; font-weight: 600; font-size: 11px;"
            )
        
        self.results_table.setCellWidget(row_index, 5, status_label)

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
        if success:
            item.setText(f"✓ {filename} - {message}")
        else:
            item.setText(f"✗ {filename} - {message}")
        self.results_list.addItem(item)
        
        # Update status in file table (on Export tab)
        for row in range(self.file_table.rowCount()):
            file_item = self.file_table.item(row, 0)
            if file_item:
                file_path = file_item.data(Qt.ItemDataRole.UserRole)
                if file_path and os.path.basename(file_path) == filename:
                    status_item = self.file_table.item(row, 2)
                    if status_item:
                        if success:
                            status_item.setText("✓ Exported")
                        else:
                            status_item.setText(f"✗ Failed")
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

        config_content = f'''# Maya Alembic Exporter Configuration
# Generated by GUI at {datetime.now()}

# Directories
SOURCE_DIRECTORY = r"{self.source_dir_edit.text()}"
OUTPUT_DIRECTORY = r"{self.output_dir_edit.text()}"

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
        self.maya_path_edit.setText("C:\\Program Files\\Autodesk\\Maya2025\\bin")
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
    """Main application entry point"""
    app = QApplication(sys.argv)
    
    # Set application properties
    app.setApplicationName("Maya Alembic Exporter")
    app.setApplicationVersion("1.0")
    app.setOrganizationName("Maya Tools")
    
    # Create and show main window
    window = MayaAlembicExporterGUI()
    window.show()
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
