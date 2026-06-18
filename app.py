"""Command Deck UI for the unified Maya-to-Houdini automation pipeline."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from PyQt6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

try:
    import qtawesome as qta
except ImportError:
    qta = None

ROOT = Path(__file__).resolve().parent
MAYA_DIR = ROOT / "maya"
HOUDINI_DIR = ROOT / "houdini"
SETTINGS_FILE = ROOT / "settings.json"
FONT_FILE = ROOT / "assets" / "fonts" / "Comfortaa-VariableFont_wght.ttf"
MAYA_CONFIG = MAYA_DIR / "config.py"
MAYA_CONFIG_EXAMPLE = MAYA_DIR / "config.example.py"

sys.path.insert(0, str(MAYA_DIR))
if not MAYA_CONFIG.exists() and MAYA_CONFIG_EXAMPLE.exists():
    shutil.copy2(MAYA_CONFIG_EXAMPLE, MAYA_CONFIG)
from maya_alembic_exporter_gui import MayaAlembicExporterGUI  # noqa: E402


MAYA_COLOR = "#8B7CFF"
HOUDINI_COLOR = "#2ECF98"
WARNING_COLOR = "#F3B65F"
ERROR_COLOR = "#FF7185"


def read_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_settings(settings: dict) -> None:
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def standard_icon(widget: QWidget, name: str):
    enum = getattr(QStyle.StandardPixmap, name)
    return widget.style().standardIcon(enum)


def modern_icon(widget: QWidget, name: str, fallback: str, color: str = "#B8C0D0"):
    """Return a minimal font icon, falling back to Qt's built-in icon set."""
    if qta is not None:
        return qta.icon(name, color=color)
    return standard_icon(widget, fallback)


def set_dynamic_property(widget: QWidget, name: str, value) -> None:
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class StatusPill(QLabel):
    def __init__(self, text: str, tone: str = "neutral", parent=None):
        super().__init__(text, parent)
        self.setObjectName("statusPill")
        self.set_tone(tone)

    def set_tone(self, tone: str):
        set_dynamic_property(self, "tone", tone)


class Metric(QWidget):
    def __init__(self, value: str, label: str, accent: str = "neutral", parent=None):
        super().__init__(parent)
        self.setObjectName("metric")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("metricValue")
        self.label = QLabel(label)
        self.label.setObjectName("metricLabel")
        layout.addWidget(self.value_label)
        layout.addWidget(self.label)
        set_dynamic_property(self, "accent", accent)

    def set_value(self, value: str):
        self.value_label.setText(value)


class PathField(QWidget):
    changed = pyqtSignal()

    def __init__(self, label: str, placeholder: str, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        caption = QLabel(label)
        caption.setObjectName("fieldLabel")
        layout.addWidget(caption)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.button = QToolButton()
        self.button.setObjectName("browseButton")
        self.button.setIcon(modern_icon(self, "fa6s.folder-open", "SP_DirOpenIcon"))
        self.button.setToolTip(f"Browse for {label.lower()}")
        self.button.clicked.connect(self.browse)
        self.edit.editingFinished.connect(self.changed)
        row.addWidget(self.edit, 1)
        row.addWidget(self.button)
        layout.addLayout(row)

    def browse(self):
        initial = self.edit.text().strip() or str(ROOT)
        folder = QFileDialog.getExistingDirectory(self, "Select folder", initial)
        if folder:
            self.edit.setText(folder)
            self.changed.emit()

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, value: str) -> None:
        self.edit.setText(value)


class PipelineStepper(QWidget):
    stage_selected = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pipelineStepper")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 0, 18, 0)
        layout.setSpacing(0)
        self.buttons = []
        stages = (
            ("1", "Overview", "Pipeline readiness"),
            ("2", "Extract", "Maya Alembic"),
            ("3", "Simulate", "Houdini Vellum"),
            ("4", "Review", "Results & activity"),
        )
        for index, (number, title, detail) in enumerate(stages):
            button = QPushButton()
            button.setObjectName("stageButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setText(f"{number}   {title}\n     {detail}")
            button.clicked.connect(lambda checked=False, value=index: self.stage_selected.emit(value))
            layout.addWidget(button, 1)
            self.buttons.append(button)
            if index < len(stages) - 1:
                divider = QFrame()
                divider.setObjectName("stageDivider")
                divider.setFixedWidth(1)
                divider.setFixedHeight(28)
                layout.addWidget(divider)

    def set_current(self, index: int):
        for button_index, button in enumerate(self.buttons):
            button.setChecked(button_index == index)
            set_dynamic_property(button, "complete", button_index < index)


class CommandBar(QFrame):
    command_requested = pyqtSignal()
    folder_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("commandBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 10, 18, 10)
        layout.setSpacing(10)

        product = QVBoxLayout()
        product.setSpacing(0)
        title = QLabel("CINEMATIC VELLUM")
        title.setObjectName("commandBrand")
        subtitle = QLabel("COMMAND DECK")
        subtitle.setObjectName("commandBrandSub")
        product.addWidget(title)
        product.addWidget(subtitle)
        layout.addLayout(product)

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.VLine)
        separator.setObjectName("barSeparator")
        layout.addWidget(separator)

        context_label = QLabel("Workspace")
        context_label.setObjectName("microLabel")
        self.context_combo = QComboBox()
        self.context_combo.setObjectName("contextCombo")
        self.context_combo.addItems(["Current Production", "Test Workspace"])
        layout.addWidget(context_label)
        layout.addWidget(self.context_combo)
        layout.addStretch()

        self.maya_pill = StatusPill("Maya 2025", "maya")
        self.houdini_pill = StatusPill("Houdini 21", "houdini")
        layout.addWidget(self.maya_pill)
        layout.addWidget(self.houdini_pill)

        folder = QToolButton()
        folder.setObjectName("commandIconButton")
        folder.setIcon(modern_icon(self, "fa6s.folder-open", "SP_DirOpenIcon"))
        folder.setToolTip("Open Merge folder")
        folder.clicked.connect(self.folder_requested)
        layout.addWidget(folder)

        command = QPushButton("Commands    Ctrl K")
        command.setObjectName("commandButton")
        command.setIcon(modern_icon(self, "fa6s.terminal", "SP_FileDialogDetailedView"))
        command.clicked.connect(self.command_requested)
        layout.addWidget(command)


class DashboardPage(QWidget):
    def __init__(self, navigate, maya_window, houdini_page, parent=None):
        super().__init__(parent)
        self.navigate = navigate
        self.maya_window = maya_window
        self.houdini_page = houdini_page
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 24)
        root.setSpacing(18)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        eyebrow = QLabel("PIPELINE OVERVIEW")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Ready the shot. Run the cloth.")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "One operational view for Maya extraction, Houdini simulation, and the handoff between them."
        )
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(eyebrow)
        titles.addWidget(title)
        titles.addWidget(subtitle)
        head.addLayout(titles)
        head.addStretch()
        self.readiness = StatusPill("Checking pipeline…", "neutral")
        head.addWidget(self.readiness, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(head)

        metric_strip = QFrame()
        metric_strip.setObjectName("metricStrip")
        metrics = QHBoxLayout(metric_strip)
        metrics.setContentsMargins(18, 14, 18, 14)
        metrics.setSpacing(28)
        self.maya_files_metric = Metric("0", "Maya files mapped", "maya")
        self.abc_metric = Metric("0", "Alembics queued", "houdini")
        self.template_metric = Metric("0", "Templates ready", "success")
        self.runtime_metric = Metric("2 / 2", "DCC runtimes", "success")
        for metric in (self.maya_files_metric, self.abc_metric, self.template_metric, self.runtime_metric):
            metrics.addWidget(metric)
        metrics.addStretch()
        root.addWidget(metric_strip)

        workspace = QSplitter(Qt.Orientation.Horizontal)
        workspace.setObjectName("dashboardSplit")
        workspace.setChildrenCollapsible(False)

        flow_panel = QFrame()
        flow_panel.setObjectName("surface")
        flow = QVBoxLayout(flow_panel)
        flow.setContentsMargins(20, 18, 20, 20)
        flow.setSpacing(12)
        section_head = QHBoxLayout()
        section_title = QLabel("Production flow")
        section_title.setObjectName("sectionTitle")
        section_hint = QLabel("Work left to right")
        section_hint.setObjectName("muted")
        section_head.addWidget(section_title)
        section_head.addStretch()
        section_head.addWidget(section_hint)
        flow.addLayout(section_head)

        self.maya_stage = self.create_stage(
            "01", "Maya extraction", "Configure scenes and characters",
            "Scan Maya files, map characters, then export Alembics through mayapy.",
            "Open Extract", lambda: navigate(1), MAYA_COLOR, "SP_ComputerIcon",
        )
        self.houdini_stage = self.create_stage(
            "02", "Houdini simulation", "Validate templates and run Vellum",
            "Match Alembics to HIP templates, cache the sim, and write final output.",
            "Open Simulate", lambda: navigate(2), HOUDINI_COLOR, "SP_MediaPlay",
        )
        self.review_stage = self.create_stage(
            "03", "Review delivery", "Inspect results and process activity",
            "Confirm exported files, failures, and the latest Maya or Houdini logs.",
            "Open Review", lambda: navigate(3), WARNING_COLOR, "SP_FileDialogContentsView",
        )
        flow.addWidget(self.maya_stage)
        flow.addWidget(self.houdini_stage)
        flow.addWidget(self.review_stage)
        flow.addStretch()
        workspace.addWidget(flow_panel)

        side_panel = QFrame()
        side_panel.setObjectName("surface")
        side_panel.setMinimumWidth(340)
        side_panel.setMaximumWidth(430)
        side = QVBoxLayout(side_panel)
        side.setContentsMargins(20, 18, 20, 20)
        side.setSpacing(14)
        runtime_title = QLabel("Runtime health")
        runtime_title.setObjectName("sectionTitle")
        side.addWidget(runtime_title)
        self.maya_runtime_row = self.health_row("Maya / mayapy", "Checking", "maya")
        self.houdini_runtime_row = self.health_row("Houdini / hython", "Checking", "houdini")
        side.addWidget(self.maya_runtime_row)
        side.addWidget(self.houdini_runtime_row)
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setObjectName("softDivider")
        side.addWidget(divider)
        handoff_title = QLabel("Handoff contract")
        handoff_title.setObjectName("sectionTitle")
        side.addWidget(handoff_title)
        contract = QLabel(
            "Maya output names carry sequence, shot, character, and end frame. "
            "Houdini uses that identity to find the matching HIP template."
        )
        contract.setObjectName("bodyText")
        contract.setWordWrap(True)
        side.addWidget(contract)
        naming = QLabel("SQ24_Shot23_Inspector_Detective_180F.abc")
        naming.setObjectName("codeBlock")
        naming.setWordWrap(True)
        side.addWidget(naming)
        side.addStretch()
        open_folder = QPushButton("Open output workspace")
        open_folder.setObjectName("secondaryButton")
        open_folder.setIcon(modern_icon(self, "fa6s.folder-open", "SP_DirOpenIcon"))
        open_folder.clicked.connect(lambda: QDesktopServices.openUrl(ROOT.as_uri()))
        side.addWidget(open_folder)
        workspace.addWidget(side_panel)
        workspace.setSizes([780, 360])
        root.addWidget(workspace, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1800)
        self.refresh()

    def create_stage(self, number, title, kicker, body, button_text, callback, color, icon_name):
        stage = QFrame()
        stage.setObjectName("pipelineStage")
        stage.setStyleSheet(f"QFrame#pipelineStage {{ border-left: 3px solid {color}; }}")
        layout = QHBoxLayout(stage)
        layout.setContentsMargins(16, 14, 14, 14)
        layout.setSpacing(14)
        icon = QLabel(number)
        icon.setObjectName("stageIndex")
        icon.setStyleSheet(f"color: {color};")
        icon.setFixedWidth(38)
        layout.addWidget(icon)
        copy = QVBoxLayout()
        copy.setSpacing(2)
        heading = QLabel(title)
        heading.setObjectName("stageHeading")
        detail = QLabel(kicker)
        detail.setObjectName("fieldLabel")
        description = QLabel(body)
        description.setObjectName("muted")
        description.setWordWrap(True)
        copy.addWidget(heading)
        copy.addWidget(detail)
        copy.addWidget(description)
        layout.addLayout(copy, 1)
        button = QPushButton(button_text)
        button.setObjectName("secondaryButton")
        icon_map = {
            "SP_ComputerIcon": "fa6s.film",
            "SP_MediaPlay": "fa6s.play",
            "SP_FileDialogContentsView": "fa6s.chart-column",
        }
        button.setIcon(modern_icon(self, icon_map.get(icon_name, "fa6s.circle"), icon_name))
        button.clicked.connect(callback)
        layout.addWidget(button)
        return stage

    def health_row(self, title, value, tone):
        row = QFrame()
        row.setObjectName("healthRow")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 10, 12, 10)
        label = QLabel(title)
        label.setObjectName("fieldLabel")
        status = StatusPill(value, tone)
        status.setObjectName("healthStatus")
        layout.addWidget(label)
        layout.addStretch()
        layout.addWidget(status)
        row.status = status
        return row

    def refresh(self):
        maya_count = self.maya_window.file_table.rowCount() if hasattr(self.maya_window, "file_table") else 0
        abc_count = self.houdini_page.file_table.rowCount()
        ready = 0
        for row in range(abc_count):
            item = self.houdini_page.file_table.item(row, 3)
            if item and item.text() != "Missing":
                ready += 1
        maya_runtime = Path(r"C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe").is_file()
        houdini_runtime = self.houdini_page.hython_path().is_file()
        self.maya_files_metric.set_value(str(maya_count))
        self.abc_metric.set_value(str(abc_count))
        self.template_metric.set_value(f"{ready} / {abc_count}")
        self.runtime_metric.set_value(f"{int(maya_runtime) + int(houdini_runtime)} / 2")
        self.maya_runtime_row.status.setText("Ready" if maya_runtime else "Missing")
        self.maya_runtime_row.status.set_tone("maya" if maya_runtime else "error")
        self.houdini_runtime_row.status.setText("Ready" if houdini_runtime else "Missing")
        self.houdini_runtime_row.status.set_tone("houdini" if houdini_runtime else "error")
        if maya_runtime and houdini_runtime:
            self.readiness.setText("Pipeline online")
            self.readiness.set_tone("success")
        else:
            self.readiness.setText("Runtime attention")
            self.readiness.set_tone("warning")


class MayaDeckPage(QWidget):
    def __init__(self, maya_window: MayaAlembicExporterGUI, parent=None):
        super().__init__(parent)
        self.maya_window = maya_window
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        header.setObjectName("workspaceHeader")
        head = QHBoxLayout(header)
        head.setContentsMargins(22, 14, 22, 14)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        eyebrow = QLabel("STAGE 01  /  MAYA")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Alembic Extraction")
        title.setObjectName("workspaceTitle")
        titles.addWidget(eyebrow)
        titles.addWidget(title)
        head.addLayout(titles)
        head.addStretch()
        runtime = StatusPill("mayapy ready", "maya")
        head.addWidget(runtime)
        root.addWidget(header)

        workflow = QFrame()
        workflow.setObjectName("mayaWorkflow")
        workflow_layout = QVBoxLayout(workflow)
        workflow_layout.setContentsMargins(18, 12, 18, 12)
        workflow_layout.setSpacing(9)
        steps = QHBoxLayout()
        steps.setSpacing(8)
        self.tab_buttons = []
        step_content = (
            ("1", "Configure export", "Paths, timeline and characters"),
            ("2", "Build queue & run", "Scan files, assign characters, export"),
            ("3", "Review results", "Track progress, failures and outputs"),
        )
        for index, (number, label, detail) in enumerate(step_content):
            button = QPushButton(f"{number}   {label}\n     {detail}")
            button.setObjectName("mayaWorkflowStep")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, value=index: self.set_tab(value))
            steps.addWidget(button, 1)
            self.tab_buttons.append(button)
        workflow_layout.addLayout(steps)

        guide = QHBoxLayout()
        guide.setSpacing(10)
        self.guide_status = QLabel("Step 1 of 3")
        self.guide_status.setObjectName("workflowCounter")
        self.guide_text = QLabel()
        self.guide_text.setObjectName("workflowGuide")
        self.guide_text.setWordWrap(True)
        self.next_button = QPushButton()
        self.next_button.setObjectName("primaryButton")
        self.next_button.clicked.connect(self.go_next)
        guide.addWidget(self.guide_status)
        guide.addWidget(self.guide_text, 1)
        guide.addWidget(self.next_button)
        workflow_layout.addLayout(guide)
        root.addWidget(workflow)

        self.page = maya_window.takeCentralWidget()
        self.page.setObjectName("mayaDeckContent")
        root.addWidget(self.page, 1)
        self.tabs = self.page.findChild(QTabWidget)
        if self.tabs:
            self.tabs.tabBar().hide()
            self.tabs.currentChanged.connect(self.sync_tabs)
            self.set_tab(0)
        self.apply_command_deck_theme()
        self.workflow_timer = QTimer(self)
        self.workflow_timer.timeout.connect(self.refresh_workflow)
        self.workflow_timer.start(900)
        self.refresh_workflow()

    def set_tab(self, index: int):
        if self.tabs:
            self.tabs.setCurrentIndex(index)
        self.sync_tabs(index)

    def sync_tabs(self, index: int):
        for button_index, button in enumerate(self.tab_buttons):
            button.setChecked(button_index == index)
            set_dynamic_property(button, "complete", self.step_complete(button_index))
        self.update_guide(index)

    def step_complete(self, index: int) -> bool:
        if index == 0:
            return bool(
                getattr(self.maya_window, "source_dir_edit", None)
                and self.maya_window.source_dir_edit.text().strip()
                and getattr(self.maya_window, "output_dir_edit", None)
                and self.maya_window.output_dir_edit.text().strip()
            )
        if index == 1:
            return bool(
                getattr(self.maya_window, "file_table", None)
                and self.maya_window.file_table.rowCount() > 0
            )
        return bool(
            getattr(self.maya_window, "results_table", None)
            and self.maya_window.results_table.rowCount() > 0
        )

    def refresh_workflow(self):
        if not self.tabs:
            return
        for button in self.page.findChildren(QPushButton, "characterAddButton"):
            button.setText("")
            button.setIcon(modern_icon(self, "fa6s.plus", "SP_DialogYesButton", HOUDINI_COLOR))
            button.setIconSize(QSize(10, 10))
        for button in self.page.findChildren(QPushButton, "characterRemoveButton"):
            button.setText("")
            button.setIcon(modern_icon(self, "fa6s.xmark", "SP_DialogCloseButton", ERROR_COLOR))
            button.setIconSize(QSize(10, 10))
        queue_count = self.maya_window.file_table.rowCount() if hasattr(self.maya_window, "file_table") else 0
        result_count = self.maya_window.results_table.rowCount() if hasattr(self.maya_window, "results_table") else 0
        suffixes = (
            "  · Ready" if self.step_complete(0) else "  · Start here",
            f"  · {queue_count} file(s)" if queue_count else "  · Waiting for scan",
            f"  · {result_count} result(s)" if result_count else "  · No results yet",
        )
        base = (
            ("1", "Configure export", "Paths, timeline and characters"),
            ("2", "Build queue & run", "Scan files, assign characters, export"),
            ("3", "Review results", "Track progress, failures and outputs"),
        )
        for index, button in enumerate(self.tab_buttons):
            number, title, detail = base[index]
            button.setText(f"{number}   {title}{suffixes[index]}\n     {detail}")
            set_dynamic_property(button, "complete", self.step_complete(index))
        self.update_guide(self.tabs.currentIndex())

    def update_guide(self, index: int):
        queue_count = self.maya_window.file_table.rowCount() if hasattr(self.maya_window, "file_table") else 0
        result_count = self.maya_window.results_table.rowCount() if hasattr(self.maya_window, "results_table") else 0
        if index == 0:
            text = "Choose the Maya source, Alembic output, timeline behavior, and character definitions."
            action = "Next: Build file queue"
        elif index == 1 and queue_count == 0:
            text = "Your setup is ready. Scan the source folder to create the working file queue."
            action = "Scan for Maya files"
        elif index == 1 and result_count == 0:
            text = "Assign one or more characters to each queued file, then use the export controls below the queue."
            action = ""
        elif index == 1:
            text = "The queue has produced results. Move forward to inspect each character export."
            action = "Review results"
        else:
            text = "Watch per-character progress, inspect exported objects and output files, and resolve failures."
            action = "Back to queue"
        self.guide_status.setText(f"Step {index + 1} of 3")
        self.guide_text.setText(text)
        self.next_button.setText(action)
        self.next_button.setVisible(bool(action))

    def go_next(self):
        if not self.tabs:
            return
        current = self.tabs.currentIndex()
        if current == 0:
            self.set_tab(1)
            return
        if current == 2:
            self.set_tab(1)
            return
        queue_count = self.maya_window.file_table.rowCount() if hasattr(self.maya_window, "file_table") else 0
        result_count = self.maya_window.results_table.rowCount() if hasattr(self.maya_window, "results_table") else 0
        if queue_count == 0:
            self.maya_window.scan_maya_files()
        else:
            self.set_tab(2)

    def apply_command_deck_theme(self):
        # The original exporter used many per-widget styles. Clearing those
        # lets the shared Command Deck tokens create one consistent product
        # without changing any of the exporter logic or widget connections.
        for widget in self.page.findChildren(QWidget):
            widget.setStyleSheet("")
        for label in self.page.findChildren(QLabel):
            if label.text() == "Maya Alembic Animation Exporter":
                label.hide()
        for group in self.page.findChildren(QGroupBox):
            group.setStyleSheet("")
            group.setObjectName("deckGroup")
            title = group.title()
            for clean_title in (
                "Directories",
                "Maya Settings",
                "Timeline Settings",
                "Character Settings",
                "Alembic Settings",
                "Maya Files to Process",
                "Export Control",
            ):
                if clean_title.lower() in title.lower():
                    group.setTitle(clean_title)
                    break
        for button in self.page.findChildren(QPushButton):
            if button.objectName() not in {"workspaceTab"}:
                button.setStyleSheet("")
            text = button.text()
            for clean_text in (
                "Save Settings",
                "Load Settings",
                "Reset to Defaults",
                "Import Character List",
                "Export Character List",
            ):
                if clean_text.lower() in text.lower():
                    button.setText(clean_text)
                    break
            cleaned = button.text().lower()
            if "scan for maya" in cleaned:
                button.setIcon(modern_icon(self, "fa6s.rotate", "SP_BrowserReload"))
            elif "import character" in cleaned or "load settings" in cleaned:
                button.setIcon(modern_icon(self, "fa6s.folder-open", "SP_DialogOpenButton"))
            elif "export character" in cleaned or "save settings" in cleaned:
                button.setIcon(modern_icon(self, "fa6s.floppy-disk", "SP_DialogSaveButton"))
            elif "delete selected" in cleaned or "clear all" in cleaned:
                button.setIcon(modern_icon(self, "fa6s.trash", "SP_TrashIcon"))
            elif "start export" in cleaned:
                button.setIcon(modern_icon(self, "fa6s.play", "SP_MediaPlay", "#FFFFFF"))
                button.setObjectName("mayaStartButton")
            elif "stop export" in cleaned:
                button.setIcon(modern_icon(self, "fa6s.stop", "SP_MediaStop", ERROR_COLOR))
                button.setObjectName("mayaStopButton")
        for widget in self.page.findChildren((QLineEdit, QTextEdit, QListWidget, QTableWidget, QComboBox, QSpinBox)):
            widget.setStyleSheet("")
        for check in self.page.findChildren(QCheckBox):
            check.setStyleSheet("")
        for table in self.page.findChildren(QTableWidget):
            table.verticalHeader().setDefaultSectionSize(36)
            table.setAlternatingRowColors(True)
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        for scroll in self.page.findChildren(QScrollArea):
            scroll.setFrameShape(QFrame.Shape.NoFrame)
        if hasattr(self.maya_window, "workers_spin"):
            self.maya_window.workers_spin.setObjectName("workersSpin")
            self.maya_window.workers_spin.setToolTip("Number of Maya export processes to run in parallel")
        if hasattr(self.maya_window, "progress_bar"):
            self.maya_window.progress_bar.setObjectName("mayaExportProgress")


class HoudiniPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.process: QProcess | None = None
        self._stdout_buffer = ""
        self.settings = read_settings()
        self.build_ui()
        self.restore_settings()
        self.refresh_files()

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        header.setObjectName("workspaceHeader")
        head = QHBoxLayout(header)
        head.setContentsMargins(22, 14, 22, 14)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        eyebrow = QLabel("STAGE 02  /  HOUDINI")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Vellum Simulation")
        title.setObjectName("workspaceTitle")
        titles.addWidget(eyebrow)
        titles.addWidget(title)
        head.addLayout(titles)
        head.addStretch()
        refresh = QPushButton("Refresh queue")
        refresh.setObjectName("secondaryButton")
        refresh.setIcon(modern_icon(self, "fa6s.rotate", "SP_BrowserReload"))
        refresh.clicked.connect(self.refresh_files)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("dangerButton")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop_processing)
        self.start_button = QPushButton("Start simulation")
        self.start_button.setObjectName("houdiniButton")
        self.start_button.setIcon(modern_icon(self, "fa6s.play", "SP_MediaPlay", "#FFFFFF"))
        self.start_button.clicked.connect(self.start_processing)
        head.addWidget(refresh)
        head.addWidget(self.stop_button)
        head.addWidget(self.start_button)
        root.addWidget(header)

        metrics = QFrame()
        metrics.setObjectName("workspaceMetrics")
        metric_layout = QHBoxLayout(metrics)
        metric_layout.setContentsMargins(22, 10, 22, 10)
        metric_layout.setSpacing(28)
        self.files_metric = Metric("0", "Alembics", "houdini")
        self.ready_metric = Metric("0", "Templates matched", "success")
        self.missing_metric = Metric("0", "Needs attention", "warning")
        self.runtime_chip = StatusPill("Runtime not checked", "neutral")
        metric_layout.addWidget(self.files_metric)
        metric_layout.addWidget(self.ready_metric)
        metric_layout.addWidget(self.missing_metric)
        metric_layout.addStretch()
        metric_layout.addWidget(self.runtime_chip)
        root.addWidget(metrics)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setObjectName("workspaceSplit")
        split.setChildrenCollapsible(False)

        queue_panel = QFrame()
        queue_panel.setObjectName("workspacePane")
        queue_layout = QVBoxLayout(queue_panel)
        queue_layout.setContentsMargins(18, 16, 12, 16)
        queue_layout.setSpacing(10)
        queue_head = QHBoxLayout()
        queue_title = QLabel("Alembic queue")
        queue_title.setObjectName("sectionTitle")
        self.queue_summary = QLabel("0 files")
        self.queue_summary.setObjectName("muted")
        queue_head.addWidget(queue_title)
        queue_head.addStretch()
        queue_head.addWidget(self.queue_summary)
        queue_layout.addLayout(queue_head)
        self.file_table = QTableWidget(0, 4)
        self.file_table.setHorizontalHeaderLabels(["Alembic", "Character", "End frame", "Template"])
        self.file_table.verticalHeader().setVisible(False)
        self.file_table.verticalHeader().setDefaultSectionSize(38)
        self.file_table.setAlternatingRowColors(True)
        self.file_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.file_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.file_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        header_view = self.file_table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        queue_layout.addWidget(self.file_table, 1)
        split.addWidget(queue_panel)

        inspector = QFrame()
        inspector.setObjectName("inspector")
        inspector.setMinimumWidth(350)
        inspector.setMaximumWidth(430)
        inspector_layout = QVBoxLayout(inspector)
        inspector_layout.setContentsMargins(0, 0, 0, 0)
        self.inspector_tabs = QTabWidget()
        self.inspector_tabs.setObjectName("inspectorTabs")
        self.inspector_tabs.addTab(self.build_setup_tab(), "Setup")
        self.inspector_tabs.addTab(self.build_options_tab(), "Options")
        inspector_layout.addWidget(self.inspector_tabs)
        split.addWidget(inspector)
        split.setSizes([900, 380])
        root.addWidget(split, 1)

        activity = QFrame()
        activity.setObjectName("activityPanel")
        activity_layout = QVBoxLayout(activity)
        activity_layout.setContentsMargins(18, 10, 18, 14)
        activity_layout.setSpacing(8)
        activity_head = QHBoxLayout()
        activity_title = QLabel("Activity")
        activity_title.setObjectName("sectionTitle")
        self.activity_state = QLabel("Idle")
        self.activity_state.setObjectName("muted")
        self.toggle_log = QToolButton()
        self.toggle_log.setObjectName("commandIconButton")
        self.toggle_log.setCheckable(True)
        self.toggle_log.setChecked(True)
        self.toggle_log.setIcon(modern_icon(self, "fa6s.chevron-down", "SP_ArrowDown"))
        self.toggle_log.clicked.connect(self.toggle_activity)
        clear = QPushButton("Clear")
        clear.setObjectName("ghostButton")
        clear.clicked.connect(lambda: self.log_text.clear())
        activity_head.addWidget(activity_title)
        activity_head.addWidget(self.activity_state)
        activity_head.addStretch()
        activity_head.addWidget(clear)
        activity_head.addWidget(self.toggle_log)
        activity_layout.addLayout(activity_head)
        self.progress = QProgressBar()
        self.progress.setValue(0)
        activity_layout.addWidget(self.progress)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setObjectName("console")
        self.log_text.setFixedHeight(125)
        activity_layout.addWidget(self.log_text)
        root.addWidget(activity)

        self.input_field.edit.textChanged.connect(self.refresh_files)
        self.templates_field.edit.textChanged.connect(self.refresh_files)
        for field in (self.input_field, self.templates_field, self.output_field, self.hython_field):
            field.changed.connect(self.save_settings)
        self.dry_run.toggled.connect(self.save_settings)
        self.start_frame.valueChanged.connect(self.save_settings)

    def build_setup_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)
        heading = QLabel("Pipeline paths")
        heading.setObjectName("sectionTitle")
        description = QLabel("Where Alembics enter, templates live, and simulated files leave.")
        description.setObjectName("muted")
        description.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(description)
        self.input_field = PathField("Alembic input", "Folder containing extracted .abc files")
        self.templates_field = PathField("HIP templates", "Folder containing CharacterName.hip files")
        self.output_field = PathField("Simulation output", "Folder for final .abc files")
        self.hython_field = PathField("Hython runtime", "Folder containing hython.exe")
        for field in (self.input_field, self.templates_field, self.output_field, self.hython_field):
            layout.addWidget(field)
        layout.addStretch()
        return tab

    def build_options_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)
        heading = QLabel("Simulation controls")
        heading.setObjectName("sectionTitle")
        description = QLabel("Batch-wide Houdini behavior. Template node paths remain unchanged.")
        description.setObjectName("muted")
        description.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(description)
        self.dry_run = QCheckBox("Dry run — reduce end frame by 40")
        layout.addWidget(self.dry_run)
        frame_label = QLabel("Simulation start frame")
        frame_label.setObjectName("fieldLabel")
        layout.addWidget(frame_label)
        self.start_frame = QSpinBox()
        self.start_frame.setRange(-100000, 100000)
        self.start_frame.setValue(-100)
        layout.addWidget(self.start_frame)
        nodes_title = QLabel("Required template nodes")
        nodes_title.setObjectName("fieldLabel")
        layout.addWidget(nodes_title)
        note = QLabel(
            "/obj/alembic1/alembic1\n"
            "/obj/alembic1/vellumio1\n"
            "/obj/alembic1/blendshapes1\n"
            "/obj/alembic1/rop_alembic1"
        )
        note.setObjectName("codeBlock")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()
        return tab

    def toggle_activity(self, expanded: bool):
        self.log_text.setVisible(expanded)
        self.toggle_log.setIcon(
            modern_icon(
                self,
                "fa6s.chevron-down" if expanded else "fa6s.chevron-up",
                "SP_ArrowDown" if expanded else "SP_ArrowUp",
            )
        )

    def restore_settings(self):
        houdini = self.settings.get("houdini", {})
        default_hython_dir = r"C:\Program Files\Side Effects Software\Houdini 21.0.440\bin"
        self.input_field.setText(houdini.get("input", ""))
        self.templates_field.setText(houdini.get("templates", str(HOUDINI_DIR / "Templates")))
        self.output_field.setText(houdini.get("output", ""))
        self.hython_field.setText(houdini.get("hython_dir", default_hython_dir))
        self.dry_run.setChecked(bool(houdini.get("dry_run", False)))
        self.start_frame.setValue(int(houdini.get("start_frame", -100)))
        self.update_runtime_chip()

    def save_settings(self, *_):
        settings = read_settings()
        settings["houdini"] = {
            "input": self.input_field.text(),
            "templates": self.templates_field.text(),
            "output": self.output_field.text(),
            "hython_dir": self.hython_field.text(),
            "dry_run": self.dry_run.isChecked(),
            "start_frame": self.start_frame.value(),
        }
        write_settings(settings)
        self.update_runtime_chip()

    def hython_path(self) -> Path:
        value = Path(self.hython_field.text())
        return value if value.name.lower() == "hython.exe" else value / "hython.exe"

    def update_runtime_chip(self):
        available = self.hython_path().is_file()
        self.runtime_chip.setText("hython ready" if available else "hython missing")
        self.runtime_chip.set_tone("houdini" if available else "error")

    def refresh_files(self, *_):
        from houdini.headless_runner import find_template, parse_filename

        input_dir = Path(self.input_field.text()) if self.input_field.text() else None
        template_dir = Path(self.templates_field.text()) if self.templates_field.text() else None
        files = []
        if input_dir and input_dir.is_dir():
            files = sorted(p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() == ".abc")
        self.file_table.setRowCount(0)
        ready = 0
        for path in files:
            row = self.file_table.rowCount()
            self.file_table.insertRow(row)
            parsed = parse_filename(path.name)
            character = parsed[2] if parsed else "Unrecognized"
            end_frame = str(parsed[3]) if parsed else "—"
            template = find_template(template_dir, character) if parsed and template_dir and template_dir.is_dir() else None
            if template:
                ready += 1
            values = (path.name, character, end_frame, template.name if template else "Missing")
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 3:
                    item.setForeground(QColor(HOUDINI_COLOR if template else ERROR_COLOR))
                self.file_table.setItem(row, column, item)
        missing = len(files) - ready
        self.queue_summary.setText(f"{len(files)} files  ·  {ready} ready")
        self.files_metric.set_value(str(len(files)))
        self.ready_metric.set_value(str(ready))
        self.missing_metric.set_value(str(missing))

    def validate(self) -> str | None:
        for label, value in (
            ("Alembic input", self.input_field.text()),
            ("HIP templates", self.templates_field.text()),
            ("Simulation output", self.output_field.text()),
        ):
            if not value:
                return f"{label} is required."
        if not Path(self.input_field.text()).is_dir():
            return "The Alembic input folder does not exist."
        if not Path(self.templates_field.text()).is_dir():
            return "The HIP templates folder does not exist."
        if not self.hython_path().is_file():
            return f"hython.exe was not found at:\n{self.hython_path()}"
        return None

    def start_processing(self):
        error = self.validate()
        if error:
            self.inspector_tabs.setCurrentIndex(0)
            QMessageBox.warning(self, "Cannot start", error)
            return
        self.save_settings()
        Path(self.output_field.text()).mkdir(parents=True, exist_ok=True)
        self.progress.setValue(0)
        self.log_text.clear()
        self.append_log("Starting headless Houdini process…")
        self.activity_state.setText("Running")
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        process = QProcess(self)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONIOENCODING", "utf-8")
        process.setProcessEnvironment(environment)
        process.setWorkingDirectory(str(HOUDINI_DIR))
        process.readyReadStandardOutput.connect(self.read_output)
        process.finished.connect(self.process_finished)
        process.errorOccurred.connect(self.process_error)
        self.process = process
        arguments = [
            str(HOUDINI_DIR / "headless_runner.py"),
            "--input", self.input_field.text(),
            "--templates", self.templates_field.text(),
            "--output", self.output_field.text(),
            "--start-frame", str(self.start_frame.value()),
        ]
        if self.dry_run.isChecked():
            arguments.append("--dry-run")
        process.start(str(self.hython_path()), arguments)

    def read_output(self):
        if self.process is None:
            return
        chunk = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        self._stdout_buffer += chunk
        lines = self._stdout_buffer.splitlines(keepends=True)
        self._stdout_buffer = ""
        if lines and not lines[-1].endswith(("\n", "\r")):
            self._stdout_buffer = lines.pop()
        for raw_line in lines:
            line = raw_line.strip()
            if line.startswith("PROGRESS:"):
                try:
                    self.progress.setValue(int(line.split(":", 1)[1]))
                except ValueError:
                    self.append_log(line)
            elif line:
                self.append_log(line)

    def append_log(self, message: str):
        self.log_text.append(message)
        bar = self.log_text.verticalScrollBar()
        bar.setValue(bar.maximum())

    def stop_processing(self):
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.append_log("Stop requested. Terminating hython…")
            self.activity_state.setText("Stopping")
            self.process.terminate()
            QTimer.singleShot(4000, self.force_kill)

    def force_kill(self):
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()

    def process_finished(self, exit_code: int, _status):
        if self._stdout_buffer.strip():
            self.append_log(self._stdout_buffer.strip())
            self._stdout_buffer = ""
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        if exit_code == 0:
            self.progress.setValue(100)
            self.activity_state.setText("Complete")
            self.append_log("Simulation batch completed successfully.")
            QMessageBox.information(self, "Simulation complete", "Houdini processing completed successfully.")
        else:
            self.activity_state.setText("Attention")
            self.append_log(f"Simulation process exited with code {exit_code}.")
            QMessageBox.warning(
                self,
                "Simulation finished with issues",
                "The batch completed with one or more failed or skipped files. Review Activity for details.",
            )
        self.process = None

    def process_error(self, error):
        self.append_log(f"Process error: {error}")
        self.activity_state.setText("Error")
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)


class ReviewPage(QWidget):
    def __init__(self, navigate, maya_window, houdini_page, parent=None):
        super().__init__(parent)
        self.navigate = navigate
        self.maya_window = maya_window
        self.houdini_page = houdini_page
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 24)
        root.setSpacing(16)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        eyebrow = QLabel("STAGE 03  /  REVIEW")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Delivery Monitor")
        title.setObjectName("pageTitle")
        subtitle = QLabel("A concise view of extraction results, simulation readiness, and the latest activity.")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(eyebrow)
        titles.addWidget(title)
        titles.addWidget(subtitle)
        head.addLayout(titles)
        head.addStretch()
        refresh = QPushButton("Refresh")
        refresh.setObjectName("secondaryButton")
        refresh.setIcon(modern_icon(self, "fa6s.rotate", "SP_BrowserReload"))
        refresh.clicked.connect(self.refresh)
        head.addWidget(refresh)
        root.addLayout(head)

        metrics = QFrame()
        metrics.setObjectName("metricStrip")
        metric_layout = QHBoxLayout(metrics)
        metric_layout.setContentsMargins(18, 14, 18, 14)
        metric_layout.setSpacing(30)
        self.processed = Metric("0", "Maya result rows", "maya")
        self.success = Metric("0", "Extraction success", "success")
        self.failed = Metric("0", "Extraction failed", "error")
        self.houdini_ready = Metric("0 / 0", "Houdini templates", "houdini")
        for metric in (self.processed, self.success, self.failed, self.houdini_ready):
            metric_layout.addWidget(metric)
        metric_layout.addStretch()
        root.addWidget(metrics)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        maya_panel = QFrame()
        maya_panel.setObjectName("surface")
        maya_layout = QVBoxLayout(maya_panel)
        maya_layout.setContentsMargins(18, 16, 18, 18)
        maya_head = QHBoxLayout()
        maya_title = QLabel("Maya extraction results")
        maya_title.setObjectName("sectionTitle")
        open_maya = QPushButton("Open full results")
        open_maya.setObjectName("secondaryButton")
        open_maya.clicked.connect(self.open_maya_results)
        maya_head.addWidget(maya_title)
        maya_head.addStretch()
        maya_head.addWidget(open_maya)
        maya_layout.addLayout(maya_head)
        self.maya_summary = QTextEdit()
        self.maya_summary.setReadOnly(True)
        self.maya_summary.setObjectName("console")
        maya_layout.addWidget(self.maya_summary)
        split.addWidget(maya_panel)

        houdini_panel = QFrame()
        houdini_panel.setObjectName("surface")
        houdini_layout = QVBoxLayout(houdini_panel)
        houdini_layout.setContentsMargins(18, 16, 18, 18)
        houdini_head = QHBoxLayout()
        houdini_title = QLabel("Houdini activity")
        houdini_title.setObjectName("sectionTitle")
        open_houdini = QPushButton("Open simulation")
        open_houdini.setObjectName("secondaryButton")
        open_houdini.clicked.connect(lambda: navigate(2))
        houdini_head.addWidget(houdini_title)
        houdini_head.addStretch()
        houdini_head.addWidget(open_houdini)
        houdini_layout.addLayout(houdini_head)
        self.houdini_summary = QTextEdit()
        self.houdini_summary.setReadOnly(True)
        self.houdini_summary.setObjectName("console")
        houdini_layout.addWidget(self.houdini_summary)
        split.addWidget(houdini_panel)
        split.setSizes([600, 600])
        root.addWidget(split, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2000)
        self.refresh()

    def open_maya_results(self):
        self.navigate(1)
        parent = self.parent()
        while parent and not isinstance(parent, UnifiedWindow):
            parent = parent.parent()
        if parent:
            parent.maya_page.set_tab(2)

    def refresh(self):
        table = getattr(self.maya_window, "results_table", None)
        rows = table.rowCount() if table else 0
        successful = 0
        failed = 0
        lines = []
        if table:
            for row in range(rows):
                maya_file = table.item(row, 1).text() if table.item(row, 1) else "Unknown file"
                character = table.item(row, 2).text() if table.item(row, 2) else "Character"
                status_widget = table.cellWidget(row, 5)
                status = ""
                if isinstance(status_widget, QLabel):
                    status = status_widget.text()
                elif status_widget:
                    label = status_widget.findChild(QLabel)
                    status = label.text() if label else ""
                if "success" in status.lower() or "export" in status.lower() or "complete" in status.lower():
                    successful += 1
                elif "fail" in status.lower():
                    failed += 1
                lines.append(f"{maya_file}  ·  {character}  ·  {status or 'Pending'}")
        self.processed.set_value(str(rows))
        self.success.set_value(str(successful))
        self.failed.set_value(str(failed))
        self.maya_summary.setPlainText("\n".join(lines[-80:]) if lines else "No Maya results yet.")
        total = self.houdini_page.file_table.rowCount()
        ready = sum(
            1 for row in range(total)
            if self.houdini_page.file_table.item(row, 3)
            and self.houdini_page.file_table.item(row, 3).text() != "Missing"
        )
        self.houdini_ready.set_value(f"{ready} / {total}")
        self.houdini_summary.setPlainText(
            self.houdini_page.log_text.toPlainText()[-12000:] or "No Houdini activity yet."
        )


class UnifiedWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Cinematic Vellum — Command Deck")
        self.resize(1540, 940)
        self.setMinimumSize(1180, 740)
        self.build_ui()
        self.install_shortcuts()

    def build_ui(self):
        shell = QWidget()
        shell.setObjectName("appShell")
        self.setCentralWidget(shell)
        root = QVBoxLayout(shell)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.command_bar = CommandBar()
        self.command_bar.folder_requested.connect(lambda: QDesktopServices.openUrl(ROOT.as_uri()))
        self.command_bar.command_requested.connect(self.show_command_menu)
        root.addWidget(self.command_bar)

        self.stepper = PipelineStepper()
        self.stepper.stage_selected.connect(self.navigate)
        root.addWidget(self.stepper)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.rail = QFrame()
        self.rail.setObjectName("rail")
        self.rail.setFixedWidth(78)
        rail_layout = QVBoxLayout(self.rail)
        rail_layout.setContentsMargins(12, 14, 12, 14)
        rail_layout.setSpacing(8)
        self.nav_buttons = []
        nav = (
            ("Overview", "fa6s.gauge-high", "SP_FileDialogListView"),
            ("Extract", "fa6s.film", "SP_DriveHDIcon"),
            ("Simulate", "fa6s.play", "SP_MediaPlay"),
            ("Review", "fa6s.chart-column", "SP_FileDialogContentsView"),
        )
        for index, (label, modern_name, fallback_name) in enumerate(nav):
            button = QToolButton()
            button.setObjectName("railButton")
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIcon(modern_icon(self, modern_name, fallback_name))
            button.setIconSize(QSize(22, 22))
            button.setText(label)
            button.setToolTip(f"{index + 1}  {label}")
            button.clicked.connect(lambda checked=False, value=index: self.navigate(value))
            rail_layout.addWidget(button)
            self.nav_buttons.append(button)
        rail_layout.addStretch()
        more = QToolButton()
        more.setObjectName("railButton")
        more.setIcon(modern_icon(self, "fa6s.ellipsis", "SP_ToolBarHorizontalExtensionButton"))
        more.setText("More")
        more.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        more.clicked.connect(self.show_command_menu)
        rail_layout.addWidget(more)
        body.addWidget(self.rail)

        self.pages = QStackedWidget()
        self.pages.setObjectName("mainPages")
        body.addWidget(self.pages, 1)
        root.addLayout(body, 1)

        self.maya_window = MayaAlembicExporterGUI()
        self.houdini_page = HoudiniPage()
        self.dashboard_page = DashboardPage(self.navigate, self.maya_window, self.houdini_page)
        self.maya_page = MayaDeckPage(self.maya_window)
        self.review_page = ReviewPage(self.navigate, self.maya_window, self.houdini_page)
        self.pages.addWidget(self.dashboard_page)
        self.pages.addWidget(self.maya_page)
        self.pages.addWidget(self.houdini_page)
        self.pages.addWidget(self.review_page)
        self.navigate(0)

    def install_shortcuts(self):
        for index in range(4):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index + 1}"), self)
            shortcut.activated.connect(lambda value=index: self.navigate(value))
        command = QShortcut(QKeySequence("Ctrl+K"), self)
        command.activated.connect(self.show_command_menu)

    def navigate(self, index: int):
        self.pages.setCurrentIndex(index)
        self.stepper.set_current(index)
        for button_index, button in enumerate(self.nav_buttons):
            button.setChecked(button_index == index)
        if index == 3:
            self.review_page.refresh()

    def show_command_menu(self):
        menu = QMenu(self)
        actions = [
            ("Go to Overview", lambda: self.navigate(0), "Ctrl+1"),
            ("Open Maya Extraction", lambda: self.navigate(1), "Ctrl+2"),
            ("Open Houdini Simulation", lambda: self.navigate(2), "Ctrl+3"),
            ("Review Delivery", lambda: self.navigate(3), "Ctrl+4"),
        ]
        for label, callback, shortcut in actions:
            action = menu.addAction(label)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(callback)
        menu.addSeparator()
        open_folder = menu.addAction("Open Merge folder")
        open_folder.triggered.connect(lambda: QDesktopServices.openUrl(ROOT.as_uri()))
        menu.exec(self.mapToGlobal(self.rect().center()))

    def closeEvent(self, event):
        if self.houdini_page.process and self.houdini_page.process.state() != QProcess.ProcessState.NotRunning:
            answer = QMessageBox.question(
                self,
                "A simulation is running",
                "Stop the active Houdini process and close Command Deck?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.houdini_page.process.kill()
            self.houdini_page.process.waitForFinished(3000)
        try:
            self.maya_window.stop_export()
        except Exception:
            pass
        event.accept()


STYLE = """
* {
    font-family: "Comfortaa";
    font-size: 9.5pt;
}
QWidget {
    background: transparent;
    color: #E8EBF3;
}
QMainWindow, QWidget#appShell { background: #0E1016; }
QLabel {
    background: transparent;
}
QFrame#commandBar {
    background: #151821;
    border-bottom: 1px solid #292E3A;
}
QLabel#commandBrand {
    color: #F7F8FC;
    font-size: 10.5pt;
    font-weight: 800;
    letter-spacing: 1px;
}
QLabel#commandBrandSub {
    color: #7F8798;
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 2px;
}
QLabel#microLabel, QLabel#eyebrow {
    color: #81899A;
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 1px;
}
QFrame#barSeparator { color: #303543; }
QComboBox#contextCombo {
    min-width: 150px;
    background: #1C202B;
    border: 1px solid #303645;
    border-radius: 6px;
    padding: 6px 10px;
}
QPushButton#commandButton {
    background: #212632;
    border: 1px solid #383F50;
    border-radius: 7px;
    color: #D9DDE7;
    padding: 7px 11px;
    font-size: 9pt;
}
QToolButton#commandIconButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 7px;
}
QToolButton#commandIconButton:hover { background: #222632; border-color: #343A49; }
QLabel#statusPill, QLabel#healthStatus {
    border-radius: 10px;
    padding: 4px 9px;
    font-size: 8.5pt;
    font-weight: 700;
}
QLabel#statusPill[tone="neutral"], QLabel#healthStatus[tone="neutral"] {
    background: #252A36; color: #AEB5C4; border: 1px solid #353C4C;
}
QLabel#statusPill[tone="maya"], QLabel#healthStatus[tone="maya"] {
    background: #29264A; color: #B9B0FF; border: 1px solid #4D477E;
}
QLabel#statusPill[tone="houdini"], QLabel#healthStatus[tone="houdini"],
QLabel#statusPill[tone="success"], QLabel#healthStatus[tone="success"] {
    background: #17382F; color: #65E3B6; border: 1px solid #2A6955;
}
QLabel#statusPill[tone="warning"], QLabel#healthStatus[tone="warning"] {
    background: #3A2D1A; color: #F5C274; border: 1px solid #6B5127;
}
QLabel#statusPill[tone="error"], QLabel#healthStatus[tone="error"] {
    background: #3B2028; color: #FF91A0; border: 1px solid #713543;
}
QWidget#pipelineStepper {
    background: #12151D;
    border-bottom: 1px solid #272C38;
}
QPushButton#stageButton {
    background: transparent;
    border: 0;
    border-bottom: 2px solid transparent;
    color: #747C8E;
    text-align: left;
    padding: 9px 14px 10px 14px;
    font-size: 8.5pt;
    line-height: 1.2;
}
QPushButton#stageButton:hover { color: #C9CEDA; background: #171B24; }
QPushButton#stageButton:checked {
    color: #F2F4F9;
    border-bottom-color: #8B7CFF;
    background: #181B25;
}
QPushButton#stageButton[complete="true"] { color: #62D7AE; }
QFrame#stageDivider { background: #2A2F3B; }
QFrame#rail {
    background: #12151D;
    border-right: 1px solid #282D39;
}
QToolButton#railButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: #7F8798;
    padding: 7px 3px;
    font-size: 8pt;
}
QToolButton#railButton:hover { background: #1D212C; color: #D8DCE6; }
QToolButton#railButton:checked {
    background: #252938;
    border-color: #373D50;
    color: #FFFFFF;
}
QStackedWidget#mainPages { background: #0E1016; }
QLabel#pageTitle { color: #F6F7FB; font-size: 24pt; font-weight: 700; }
QLabel#pageSubtitle { color: #929AAB; font-size: 10.5pt; }
QLabel#workspaceTitle { color: #F6F7FB; font-size: 16pt; font-weight: 700; }
QLabel#sectionTitle { color: #EDF0F6; font-size: 11pt; font-weight: 700; }
QLabel#stageHeading { color: #F2F4F8; font-size: 12pt; font-weight: 700; }
QLabel#fieldLabel { color: #C8CDD8; font-size: 9pt; font-weight: 650; }
QLabel#muted, QLabel#metricLabel { color: #858D9F; }
QLabel#bodyText { color: #B4BAC7; line-height: 1.4; }
QFrame#metricStrip, QFrame#workspaceMetrics {
    background: #151821;
    border: 1px solid #292F3B;
    border-radius: 8px;
}
QWidget#metric { background: transparent; min-width: 116px; }
QLabel#metricValue { color: #F5F7FB; font-size: 16pt; font-weight: 750; }
QLabel#metricLabel { font-size: 8.5pt; }
QFrame#surface, QFrame#workspacePane, QFrame#inspector {
    background: #151821;
    border: 1px solid #292F3B;
    border-radius: 8px;
}
QFrame#pipelineStage {
    background: #191D27;
    border: 1px solid #2B3140;
    border-radius: 7px;
}
QFrame#pipelineStage:hover { background: #1D222D; border-color: #3B4254; }
QLabel#stageIndex { font-size: 15pt; font-weight: 800; }
QFrame#healthRow {
    background: #191D27;
    border: 1px solid #292F3B;
    border-radius: 7px;
}
QFrame#softDivider { color: #2B303D; }
QLabel#codeBlock {
    background: #10131A;
    border: 1px solid #282E3A;
    border-radius: 6px;
    color: #9CA5B8;
    font-family: "Cascadia Mono", "Consolas";
    font-size: 9pt;
    padding: 10px;
}
QFrame#workspaceHeader {
    background: #151821;
    border-bottom: 1px solid #292F3B;
}
QFrame#mayaWorkflow {
    background: #12151D;
    border-bottom: 1px solid #292F3B;
}
QPushButton#mayaWorkflowStep {
    background: #171B24;
    border: 1px solid #2C3240;
    border-radius: 7px;
    color: #8C94A5;
    min-height: 48px;
    padding: 8px 12px;
    text-align: left;
    font-size: 8.5pt;
}
QPushButton#mayaWorkflowStep:hover {
    background: #1D222D;
    border-color: #454D61;
    color: #E3E6ED;
}
QPushButton#mayaWorkflowStep:checked {
    background: #25233D;
    border-color: #7569E6;
    color: #FFFFFF;
}
QPushButton#mayaWorkflowStep[complete="true"] {
    border-color: #28654F;
    color: #66DDB2;
}
QPushButton#mayaWorkflowStep[complete="true"]:checked {
    background: #1B302B;
    border-color: #35A77D;
    color: #E9FFF7;
}
QLabel#workflowGuide {
    color: #AAB1C0;
    font-size: 8.5pt;
}
QLabel#workflowCounter {
    color: #8F97A8;
    font-size: 8.5pt;
    font-weight: 700;
    padding-right: 4px;
}
QPushButton#workspaceTab {
    background: transparent;
    border: 0;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    color: #8C94A5;
    padding: 9px 12px;
}
QPushButton#workspaceTab:hover { color: #D5DAE4; }
QPushButton#workspaceTab:checked { color: #FFFFFF; border-bottom-color: #8B7CFF; }
QWidget#mayaDeckContent {
    background: #0E1016;
    color: #E5E8EF;
}
QGroupBox#deckGroup {
    background: #151821;
    border: 1px solid #2A303D;
    border-radius: 8px;
    margin-top: 12px;
    padding-top: 14px;
    font-weight: 700;
    color: #DCE0E8;
}
QGroupBox#deckGroup::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
    color: #C8CDD8;
}
QTabWidget#inspectorTabs::pane {
    border: 0;
    border-top: 1px solid #292F3B;
    background: #151821;
}
QTabWidget#inspectorTabs QTabBar::tab {
    background: #151821;
    color: #858D9F;
    padding: 10px 16px;
    border: 0;
    border-bottom: 2px solid transparent;
}
QTabWidget#inspectorTabs QTabBar::tab:selected {
    color: #FFFFFF;
    border-bottom-color: #2ECF98;
}
QFrame#activityPanel {
    background: #13161E;
    border-top: 1px solid #292F3B;
}
QLineEdit, QSpinBox, QComboBox, QTextEdit, QListWidget, QTableWidget {
    background: #10131A;
    border: 1px solid #303746;
    border-radius: 6px;
    color: #E7EAF1;
    padding: 6px 8px;
    selection-background-color: #6156C8;
    selection-color: #FFFFFF;
}
QTextEdit#console {
    font-family: "Cascadia Mono", "Consolas";
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QTextEdit:focus, QListWidget:focus, QTableWidget:focus {
    border-color: #7569E6;
}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    background: #151820;
    color: #626A7B;
}
QTableWidget {
    alternate-background-color: #141821;
    gridline-color: #252B37;
    padding: 0;
}
QTableWidget::item { padding: 6px; border-bottom: 1px solid #222834; }
QHeaderView::section {
    background: #1C202B;
    color: #9BA3B5;
    border: 0;
    border-bottom: 1px solid #343B4A;
    padding: 8px;
    font-size: 8.5pt;
    font-weight: 700;
}
QPushButton, QToolButton { font-weight: 650; }
QPushButton#primaryButton, QPushButton#houdiniButton {
    background: #766AE8;
    border: 1px solid #8D82F6;
    border-radius: 6px;
    color: #FFFFFF;
    padding: 8px 13px;
}
QPushButton#characterAddButton, QPushButton#characterRemoveButton {
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
    border-radius: 12px;
    padding: 0;
    font-family: "Comfortaa";
    font-size: 11pt;
    font-weight: 700;
}
QPushButton#characterAddButton {
    background: #193A31;
    border: 1px solid #2C725B;
    color: #68E2B5;
}
QPushButton#characterAddButton:hover {
    background: #235444;
    border-color: #45AE89;
    color: #FFFFFF;
}
QPushButton#characterRemoveButton {
    background: #372028;
    border: 1px solid #713542;
    color: #FF91A0;
}
QPushButton#characterRemoveButton:hover {
    background: #522934;
    border-color: #A84A5C;
    color: #FFFFFF;
}
QPushButton#mayaStartButton {
    background: #766AE8;
    border: 1px solid #8D82F6;
    border-radius: 6px;
    color: #FFFFFF;
    padding: 7px 12px;
}
QPushButton#mayaStopButton {
    background: #3A2028;
    border: 1px solid #6C3542;
    border-radius: 6px;
    color: #FF9AA7;
    padding: 7px 12px;
}
QPushButton#houdiniButton { background: #198D69; border-color: #2DBB8F; }
QPushButton#primaryButton:hover { background: #8378EE; }
QPushButton#houdiniButton:hover { background: #20A079; }
QPushButton#secondaryButton {
    background: #202531;
    border: 1px solid #363D4D;
    border-radius: 6px;
    color: #D6DAE4;
    padding: 7px 11px;
}
QPushButton#secondaryButton:hover { background: #292F3D; border-color: #484F61; }
QPushButton#ghostButton {
    background: transparent;
    border: 0;
    color: #8992A4;
    padding: 5px 8px;
}
QPushButton#ghostButton:hover { color: #FFFFFF; }
QPushButton#dangerButton {
    background: #3A2028;
    border: 1px solid #6C3542;
    border-radius: 6px;
    color: #FF9AA7;
    padding: 7px 11px;
}
QPushButton:disabled, QToolButton:disabled {
    background: #191C24;
    border-color: #282D37;
    color: #596172;
}
QToolButton#browseButton {
    background: #202531;
    border: 1px solid #363D4D;
    border-radius: 6px;
    padding: 7px;
}
QProgressBar {
    background: #0F1218;
    border: 1px solid #303746;
    border-radius: 4px;
    color: #DDE1EA;
    min-height: 9px;
    max-height: 9px;
    text-align: center;
}
QProgressBar::chunk { background: #2ECF98; border-radius: 3px; }
QProgressBar#mayaExportProgress {
    min-height: 16px;
    max-height: 16px;
    border-radius: 7px;
}
QProgressBar#mayaExportProgress::chunk {
    background: #766AE8;
    border-radius: 6px;
}
QSpinBox#workersSpin {
    min-width: 56px;
    max-width: 72px;
}
QCheckBox { color: #CCD1DC; spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px;
    background: #10131A;
    border: 1px solid #485063;
    border-radius: 4px;
}
QCheckBox::indicator:checked { background: #7569E6; border-color: #978EFF; }
QMenu {
    background: #1A1E28;
    border: 1px solid #363D4D;
    border-radius: 7px;
    padding: 6px;
}
QMenu::item { padding: 8px 26px 8px 10px; border-radius: 4px; }
QMenu::item:selected { background: #2A3040; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 2px; }
QScrollBar::handle:vertical { background: #394052; border-radius: 4px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 9px; }
QScrollBar::handle:horizontal { background: #394052; border-radius: 4px; min-width: 28px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QToolTip {
    background: #242936;
    color: #F1F3F8;
    border: 1px solid #454D60;
    padding: 5px;
}
"""


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Cinematic Vellum — Command Deck")
    app.setOrganizationName("Cinematic Vellum")
    app.setStyle("Fusion")
    font_family = "Comfortaa"
    if FONT_FILE.is_file():
        font_id = QFontDatabase.addApplicationFont(str(FONT_FILE))
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            font_family = families[0]
    app.setFont(QFont(font_family, 9))
    app.setStyleSheet(STYLE)
    window = UnifiedWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
