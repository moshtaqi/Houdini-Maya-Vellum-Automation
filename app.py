"""Command Deck -- the desktop shell for the Maya-to-Houdini cloth pipeline.

The shell owns navigation, the four workspaces, and the out-of-process
lifecycle of ``mayapy`` and ``hython``. All appearance comes from
:mod:`ui.theme`; nothing in this file sets a colour.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import sys
from pathlib import Path

from PyQt6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PyQt6.QtGui import QDesktopServices, QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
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
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MAYA_DIR = ROOT / "maya"
HOUDINI_DIR = ROOT / "houdini"
TEMPLATES_DIR = HOUDINI_DIR / "Templates"
SETTINGS_FILE = ROOT / "settings.json"
MAYA_CONFIG = MAYA_DIR / "config.py"
MAYA_CONFIG_EXAMPLE = MAYA_DIR / "config.example.py"

def _newest_houdini_bin() -> str:
    """The bin directory of the highest-numbered Houdini install.

    A pinned version number goes stale the first time the studio upgrades, and
    the Simulate screen then reports a missing runtime on a machine that has
    Houdini sitting right there. Falls back to the documented default so the
    field is never blank.
    """
    fallback = r"C:\Program Files\Side Effects Software\Houdini 21.0.440\bin"
    candidates = []
    for root in (
        Path(r"C:\Program Files\Side Effects Software"),
        Path(r"D:\Program Files\Side Effects Software"),
    ):
        if not root.is_dir():
            continue
        for entry in root.iterdir():
            if not entry.name.lower().startswith("houdini "):
                continue
            if not (entry / "bin" / "hython.exe").is_file():
                continue
            version = entry.name.split(" ", 1)[1]
            key = tuple(
                int(part) if part.isdigit() else 0
                for part in version.split(".")
            )
            candidates.append((key, str(entry / "bin")))
    if not candidates:
        return fallback
    return max(candidates)[1]


DEFAULT_HYTHON_DIR = _newest_houdini_bin()


def _find_ffmpeg() -> str:
    """An ffmpeg that can write H.264, preferring one on PATH.

    Houdini ships hffmpeg.exe, but SideFX build it without libx264, so it is
    only a fallback -- it still has libopenh264 if nothing else is installed.
    """
    found = shutil.which("ffmpeg")
    if found:
        return found
    bundled = Path(DEFAULT_HYTHON_DIR) / "hffmpeg.exe"
    if bundled.is_file():
        return str(bundled)
    return "ffmpeg"


DEFAULT_FFMPEG = _find_ffmpeg()

# Long enough to swallow a burst of typing, short enough to feel immediate.
RESCAN_DEBOUNCE_MS = 250

sys.path.insert(0, str(MAYA_DIR))
if not MAYA_CONFIG.exists() and MAYA_CONFIG_EXAMPLE.exists():
    shutil.copy2(MAYA_CONFIG_EXAMPLE, MAYA_CONFIG)

from ui import theme as T  # noqa: E402
from ui.widgets import (  # noqa: E402
    Card,
    DataRow,
    Dot,
    GuideBar,
    NavItem,
    PageHeader,
    PathField,
    Pill,
    SegmentBar,
    StatBar,
    Tag,
    attach_empty_state,
    configure_table,
    eyebrow,
    fixed_column,
    hrule,
    log_color,
    log_html,
    status_cell,
)
from maya_alembic_exporter_gui import DEFAULT_MAYA_BIN, MayaAlembicExporterGUI  # noqa: E402


STAGES = (
    ("01", "Overview", "Pipeline readiness", "overview"),
    ("02", "Extract", "Maya -> Alembic", "extract"),
    ("03", "Simulate", "Houdini Vellum", "simulate"),
    ("04", "Review", "Results and delivery", "review"),
)


def read_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_settings(settings: dict) -> None:
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def template_names() -> list[str]:
    """Character names that currently have a HIP template, sorted."""
    try:
        return sorted(path.stem for path in TEMPLATES_DIR.glob("*.hip") if path.is_file())
    except OSError:
        return []


def count_templates() -> int:
    return len(template_names())


def install_name(path) -> str:
    """The readable part of a DCC install path.

    ``.../Autodesk/Maya2020/bin`` says nothing useful as "bin"; the folder
    above it is the version a TD actually cares about.
    """
    path = Path(path)
    if path.name.lower() in ("bin", "") and path.parent.name:
        return path.parent.name
    return path.name


# ===========================================================================
# Sidebar
# ===========================================================================

class Sidebar(QFrame):
    """The product's single navigation surface.

    It carries the stage order, each stage's live status, and the runtime
    health of both DCCs -- so "where am I, what is queued, and can this
    machine actually run it" is answerable without leaving the current page.
    """

    def __init__(self, navigate, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(T.SIDEBAR_WIDTH)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        brand = QFrame()
        brand.setObjectName("brandBlock")
        brand_layout = QVBoxLayout(brand)
        brand_layout.setContentsMargins(T.SPACE_4, T.SPACE_4, T.SPACE_4, T.SPACE_3)
        brand_layout.setSpacing(1)
        mark = QLabel("CINEMATIC VELLUM")
        mark.setObjectName("brandMark")
        mark.setFont(T.tracked_font(10.5, QFont.Weight.Bold, spacing=0.6, family=T.BRAND_FAMILY))
        sub = QLabel("COMMAND DECK")
        sub.setObjectName("brandSub")
        sub.setFont(T.tracked_font(7.5, QFont.Weight.DemiBold, spacing=1.4))
        brand_layout.addWidget(mark)
        brand_layout.addWidget(sub)
        root.addWidget(brand)

        nav = QVBoxLayout()
        nav.setContentsMargins(T.SPACE_3, T.SPACE_4, T.SPACE_3, T.SPACE_3)
        nav.setSpacing(2)
        group_label = QLabel("PIPELINE")
        group_label.setObjectName("navGroupLabel")
        group_label.setFont(T.tracked_font(7.5, QFont.Weight.Bold, spacing=1.0))
        nav.addWidget(group_label)
        nav.addSpacing(6)

        self.items: list[NavItem] = []
        for index, (number, name, detail, glyph) in enumerate(STAGES):
            item = NavItem(number, name, glyph=glyph)
            item.set_status(detail)
            item.setToolTip(f"{name}  (Ctrl+{index + 1})")
            item.clicked.connect(lambda value=index: navigate(value))
            nav.addWidget(item)
            self.items.append(item)
        root.addLayout(nav)
        root.addStretch(1)

        runtime = QFrame()
        runtime.setObjectName("runtimeBlock")
        runtime_layout = QVBoxLayout(runtime)
        runtime_layout.setContentsMargins(T.SPACE_4, T.SPACE_3, T.SPACE_4, T.SPACE_3)
        runtime_layout.setSpacing(7)
        runtime_layout.addWidget(eyebrow("Runtimes"))
        self.maya_runtime = self._runtime_row("Maya  ·  mayapy")
        self.houdini_runtime = self._runtime_row("Houdini  ·  hython")
        runtime_layout.addLayout(self.maya_runtime["layout"])
        runtime_layout.addLayout(self.houdini_runtime["layout"])
        root.addWidget(runtime)
        root.addSpacing(T.SPACE_2)

        footer = QHBoxLayout()
        footer.setContentsMargins(T.SPACE_3, 0, T.SPACE_3, T.SPACE_3)
        footer.setSpacing(4)
        self.folder_button = QToolButton()
        self.folder_button.setIcon(T.icon(self, "folder-open", "SP_DirOpenIcon", T.TEXT_MUTED))
        self.folder_button.setToolTip("Open the project folder")
        self.command_button = QToolButton()
        self.command_button.setIcon(T.icon(self, "terminal", "SP_FileDialogDetailedView", T.TEXT_MUTED))
        self.command_button.setToolTip("Commands  (Ctrl+K)")
        footer.addWidget(self.folder_button)
        footer.addWidget(self.command_button)
        footer.addStretch(1)
        version = QLabel("v1.0")
        version.setObjectName("runtimeValue")
        footer.addWidget(version)
        root.addLayout(footer)

    def _runtime_row(self, name: str) -> dict:
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        dot = Dot("neutral")
        label = QLabel(name)
        label.setObjectName("runtimeName")
        state = QLabel("checking")
        state.setObjectName("runtimeValue")
        layout.addWidget(dot)
        layout.addWidget(label)
        layout.addStretch(1)
        layout.addWidget(state)
        return {"layout": layout, "dot": dot, "state": state}

    def set_current(self, index: int) -> None:
        for position, item in enumerate(self.items):
            item.set_active(position == index)

    def set_stage_status(self, index: int, text: str, tone: str = "neutral") -> None:
        self.items[index].set_status(text, tone)

    def set_runtime(self, which: str, available: bool) -> None:
        row = self.maya_runtime if which == "maya" else self.houdini_runtime
        row["dot"].set_tone("ok" if available else "danger")
        row["state"].setText("ready" if available else "missing")


# ===========================================================================
# Overview
# ===========================================================================

class StageCard(Card):
    """A stage summarised: what it holds, how far along it is, and a way in."""

    def __init__(self, kicker: str, title: str, tone: str, description: str, action: str, callback):
        super().__init__()
        self.body.setSpacing(T.SPACE_3)

        head = QHBoxLayout()
        head.setSpacing(6)
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(Dot(tone))
        head.addWidget(eyebrow(kicker, tone))
        head.addStretch(1)
        self.state_tag = Tag("Idle", "neutral")
        head.addWidget(self.state_tag)
        self.body.addLayout(head)

        title_label = QLabel(title)
        title_label.setObjectName("sectionTitle")
        self.body.addWidget(title_label)

        note = QLabel(description)
        note.setObjectName("muted")
        note.setWordWrap(True)
        self.body.addWidget(note)

        self.body.addStretch(1)

        self.headline = QLabel("--")
        self.headline.setObjectName("statValue")
        self.headline.setFont(T.figure_font(16))
        T.set_prop(self.headline, "tone", tone)
        self.caption = QLabel("")
        self.caption.setObjectName("statLabel")
        self.body.addWidget(self.headline)
        self.body.addWidget(self.caption)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.body.addWidget(self.progress)

        self.body.addWidget(hrule())
        link = QPushButton(action)
        link.setObjectName("link")
        link.setCursor(Qt.CursorShape.PointingHandCursor)
        link.clicked.connect(callback)
        self.body.addWidget(link, 0, Qt.AlignmentFlag.AlignLeft)

    def set_progress(self, value: int, total: int = 1, tone: str = "") -> None:
        # An empty track under a "--" headline reads as broken, so the bar only
        # appears once there is something for it to be a fraction of.
        self.progress.setVisible(total > 0)
        self.progress.setValue(max(0, min(100, value)))
        if tone:
            T.set_prop(self.progress, "tone", tone)

    def set_summary(self, headline: str, caption: str) -> None:
        self.headline.setText(headline)
        self.caption.setText(caption)


class OverviewPage(QWidget):
    """Everything needed to decide whether the pipeline can run right now."""

    def __init__(self, navigate, maya_window, houdini_page, parent=None):
        super().__init__(parent)
        self.navigate = navigate
        self.maya_window = maya_window
        self.houdini_page = houdini_page

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = PageHeader(
            "Pipeline · Overview",
            "Pipeline Overview",
            "Extraction, simulation, and the handoff between them.",
        )
        self.readiness = Pill("Checking", "neutral")
        self.header.add_action(self.readiness)
        root.addWidget(self.header)

        self.stats = StatBar()
        self.shots_stat = self.stats.add("Shots in queue", "0", "maya")
        self.abc_stat = self.stats.add("Alembics staged", "0", "houdini")
        self.matched_stat = self.stats.add("Templates matched", "0")
        self.attention_stat = self.stats.add("Needs attention", "0", "warn")
        root.addWidget(self.stats)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        body_layout.setSpacing(T.SPACE_4)

        flow_head = QHBoxLayout()
        flow_head.setSpacing(T.SPACE_2)
        flow_title = QLabel("Production flow")
        flow_title.setObjectName("sectionTitle")
        flow_hint = QLabel("Each stage hands its output to the next")
        flow_hint.setObjectName("muted")
        flow_head.addWidget(flow_title)
        flow_head.addWidget(flow_hint)
        flow_head.addStretch(1)
        body_layout.addLayout(flow_head)

        flow = QHBoxLayout()
        flow.setSpacing(T.SPACE_3)
        self.extract_card = StageCard(
            "Stage 02 · Maya", "Alembic Extraction", "maya",
            "Scan Maya scenes, assign characters per shot, then export through mayapy.",
            "Open extraction", lambda: navigate(1),
        )
        self.simulate_card = StageCard(
            "Stage 03 · Houdini", "Vellum Simulation", "houdini",
            "Match each Alembic to its HIP template, cache Vellum, write the final cache.",
            "Open simulation", lambda: navigate(2),
        )
        self.review_card = StageCard(
            "Stage 04 · Delivery", "Review & Delivery", "neutral",
            "Confirm exported shots, chase failures, and read the latest process logs.",
            "Open review", lambda: navigate(3),
        )
        for card in (self.extract_card, self.simulate_card, self.review_card):
            flow.addWidget(card, 1)
        body_layout.addLayout(flow)

        lower = QHBoxLayout()
        lower.setSpacing(T.SPACE_3)

        env_card = Card("Environment", "Re-checked every couple of seconds")
        self.env_rows = {
            "mayapy": DataRow("Maya runtime", "Checking", "neutral"),
            "hython": DataRow("Houdini runtime", "Checking", "neutral"),
            "templates": DataRow("HIP template library", "Checking", "neutral"),
            "source": DataRow("Maya source folder", "Checking", "neutral"),
            "staging": DataRow("Alembic staging folder", "Checking", "neutral"),
            "output": DataRow("Simulation output folder", "Checking", "neutral"),
            "config": DataRow("Maya configuration", "Checking", "neutral"),
        }
        for row in self.env_rows.values():
            env_card.body.addWidget(row)
        env_card.body.addStretch(1)
        open_folder = QPushButton("Open project folder")
        open_folder.setIcon(T.icon(self, "folder-open", "SP_DirOpenIcon", T.TEXT_MUTED))
        open_folder.clicked.connect(lambda: QDesktopServices.openUrl(ROOT.as_uri()))
        env_card.body.addWidget(open_folder, 0, Qt.AlignmentFlag.AlignLeft)
        lower.addWidget(env_card, 3)

        contract_card = Card("Handoff contract")
        contract = QLabel(
            "Maya writes the sequence, shot, character, and end frame into every "
            "Alembic filename. Houdini reads that identity back to choose the HIP "
            "template, so a character only simulates if a template shares its name."
        )
        contract.setObjectName("bodyText")
        contract.setWordWrap(True)
        contract_card.body.addWidget(contract)

        example = QLabel(
            "SQ01_Shot01_CharacterA_120F.abc\n"
            "  -> Templates/CharacterA.hip"
        )
        example.setObjectName("codeBlock")
        example.setWordWrap(True)
        contract_card.body.addWidget(example)

        contract_card.body.addWidget(hrule())
        library_head = QHBoxLayout()
        library_head.setSpacing(T.SPACE_2)
        library_head.addWidget(eyebrow("Characters with a template"))
        library_head.addStretch(1)
        self.template_count = QLabel("0")
        self.template_count.setObjectName("monoValue")
        library_head.addWidget(self.template_count)
        contract_card.body.addLayout(library_head)

        self.template_list = QListWidget()
        self.template_list.setProperty("role", "mono")
        self.template_list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.template_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        contract_card.body.addWidget(self.template_list, 1)
        lower.addWidget(contract_card, 2)

        body_layout.addLayout(lower, 1)
        root.addWidget(body, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1800)
        self.refresh()

    # -- state -------------------------------------------------------------

    def maya_runtime_ready(self) -> bool:
        path = self.maya_window.maya_path_edit.text().strip() or DEFAULT_MAYA_BIN
        return (Path(path) / "mayapy.exe").is_file()

    def refresh(self) -> None:
        shots = self.maya_window.file_table.rowCount()
        assigned = self.maya_window.assigned_row_count()
        results = self.maya_window.results_table.rowCount()
        failed = self.maya_window.result_counts()[1]

        total_abc = self.houdini_page.file_table.rowCount()
        matched = self.houdini_page.matched_count()
        unmatched = total_abc - matched
        templates = count_templates()

        maya_ready = self.maya_runtime_ready()
        houdini_ready = self.houdini_page.hython_path().is_file()

        self.shots_stat.set_value(shots)
        self.abc_stat.set_value(total_abc)
        self.matched_stat.set_value(f"{matched} / {total_abc}" if total_abc else "0")
        self.matched_stat.set_tone("ok" if total_abc and matched == total_abc else "")
        attention = unmatched + failed + (0 if maya_ready else 1) + (0 if houdini_ready else 1)
        self.attention_stat.set_value(attention)
        self.attention_stat.set_tone("warn" if attention else "ok")

        self.extract_card.set_summary(
            f"{assigned} / {shots}" if shots else "--",
            "shots with a character assigned" if shots else "no shots scanned yet",
        )
        self.extract_card.set_progress(int(assigned / shots * 100) if shots else 0, shots)
        self.extract_card.state_tag.set_state(*self._stage_state(shots, assigned))

        self.simulate_card.set_summary(
            f"{matched} / {total_abc}" if total_abc else "--",
            "Alembics matched to a template" if total_abc else "no Alembics staged yet",
        )
        self.simulate_card.set_progress(int(matched / total_abc * 100) if total_abc else 0, total_abc)
        self.simulate_card.state_tag.set_state(*self._stage_state(total_abc, matched))

        succeeded = self.maya_window.result_counts()[0]
        self.review_card.set_summary(
            f"{succeeded} / {results}" if results else "--",
            "exports succeeded" if results else "nothing exported yet",
        )
        self.review_card.set_progress(int(succeeded / results * 100) if results else 0, results)
        if failed:
            self.review_card.state_tag.set_state(f"{failed} failed", "danger")
        elif results:
            self.review_card.state_tag.set_state("Complete", "ok")
        else:
            self.review_card.state_tag.set_state("Idle", "neutral")

        self.env_rows["mayapy"].set_state(
            "Ready" if maya_ready else "Missing",
            "ok" if maya_ready else "danger",
            install_name(self.maya_window.maya_path_edit.text().strip() or DEFAULT_MAYA_BIN),
        )
        self.env_rows["hython"].set_state(
            "Ready" if houdini_ready else "Missing",
            "ok" if houdini_ready else "danger",
            install_name(self.houdini_page.hython_path().parent),
        )
        self.env_rows["templates"].set_state(
            f"{templates} templates" if templates else "Empty",
            "ok" if templates else "warn",
            TEMPLATES_DIR.name,
        )
        self._set_folder_row("source", self.maya_window.source_dir_edit.text().strip())
        self._set_folder_row("staging", self.houdini_page.input_field.text())
        self._set_folder_row("output", self.houdini_page.output_field.text())
        config_present = MAYA_CONFIG.is_file()
        self.env_rows["config"].set_state(
            "Present" if config_present else "Missing",
            "ok" if config_present else "danger",
            MAYA_CONFIG.name,
        )

        self.template_count.setText(str(templates))
        names = template_names()
        shown = [self.template_list.item(i).text() for i in range(self.template_list.count())]
        if shown != names:
            self.template_list.clear()
            self.template_list.addItems(names or ["no .hip templates found"])

        if maya_ready and houdini_ready:
            self.readiness.set_state("Pipeline online", "ok")
        elif maya_ready or houdini_ready:
            self.readiness.set_state("One runtime missing", "warn")
        else:
            self.readiness.set_state("Runtimes missing", "danger")

    @staticmethod
    def _stage_state(total: int, done: int) -> tuple[str, str]:
        if not total:
            return "Idle", "neutral"
        if done == total:
            return "Ready", "ok"
        if done:
            return f"{total - done} pending", "warn"
        return "Not started", "warn"

    def _set_folder_row(self, key: str, value: str) -> None:
        row = self.env_rows[key]
        if not value:
            row.set_state("Not set", "warn")
        elif Path(value).is_dir():
            row.set_state("Ready", "ok", Path(value).name)
        else:
            row.set_state("Not found", "danger", Path(value).name)


# ===========================================================================
# Extract (Maya)
# ===========================================================================

class ExtractPage(QWidget):
    """Hosts the Maya exporter inside the shell's page frame.

    The exporter keeps every one of its widgets and connections. What changes
    is where the important ones live: the run controls are promoted into the
    page header so they stay reachable from any step, and the exporter's three
    tabs become the shell's segmented workflow.
    """

    STEPS = (
        ("01", "Configure"),
        ("02", "Shot queue"),
        ("03", "Results"),
    )

    def __init__(self, maya_window: MayaAlembicExporterGUI, parent=None):
        super().__init__(parent)
        self.maya_window = maya_window
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = PageHeader(
            "Stage 02 · Maya",
            "Alembic Extraction",
            "Scan scenes, assign characters, and export caches through mayapy.",
            tone="maya",
        )
        self.runtime_pill = Pill("mayapy", "neutral")
        self.header.add_action(self.runtime_pill)
        root.addWidget(self.header)

        self.stats = StatBar()
        self.queued_stat = self.stats.add("Shots queued", "0", "maya")
        self.assigned_stat = self.stats.add("With characters", "0")
        self.exported_stat = self.stats.add("Exported", "0", "ok")
        self.failed_stat = self.stats.add("Failed", "0", "danger")
        root.addWidget(self.stats)

        self.segments = SegmentBar(list(self.STEPS))
        self.segments.selected.connect(self.set_tab)
        root.addWidget(self.segments)

        self.guide = GuideBar()
        self.status_slot = QHBoxLayout()
        self.status_slot.setContentsMargins(0, 0, 0, 0)
        self.guide.actions.addLayout(self.status_slot)
        self.next_button = QPushButton("")
        self.next_button.setObjectName("link")
        self.next_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_button.clicked.connect(self.go_next)
        self.guide.add_action(self.next_button)
        root.addWidget(self.guide)

        self.page = maya_window.takeCentralWidget()
        self.page.setObjectName("workspaceBody")
        root.addWidget(self.page, 1)

        self.tabs = self.page.findChild(QTabWidget)
        if self.tabs:
            self.tabs.tabBar().hide()
            self.tabs.currentChanged.connect(self.sync_tabs)

        self._promote_run_controls()
        self._normalize_embedded_widgets()
        if self.tabs:
            self.set_tab(0)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(900)
        self.refresh()

    # -- embedding ---------------------------------------------------------

    def _promote_run_controls(self) -> None:
        """Move the export controls from the buried group into the page header.

        Reparenting keeps every signal connection intact, and means the run
        controls -- and the progress of a running batch -- are visible whether
        the user is on Configure, Shot queue, or Results.
        """
        window = self.maya_window

        workers_label = QLabel("Workers")
        workers_label.setObjectName("fieldLabel")
        self.header.add_action(workers_label)
        window.workers_spin.setParent(None)
        window.workers_spin.setFixedWidth(58)
        window.workers_spin.setToolTip("Maya export processes to run in parallel")
        self.header.add_action(window.workers_spin)
        self.header.add_action_spacing(T.SPACE_1)

        window.stop_btn.setParent(None)
        window.stop_btn.setObjectName("danger")
        window.stop_btn.setText("Stop")
        window.stop_btn.setIcon(T.icon(self, "stop", "SP_MediaStop", T.DANGER))
        self.header.add_action(window.stop_btn)

        window.export_btn.setParent(None)
        window.export_btn.setObjectName("primary")
        window.export_btn.setText("Start export")
        window.export_btn.setIcon(T.icon(self, "play", "SP_MediaPlay", "#FFFFFF"))
        self.header.add_action(window.export_btn)

        # Progress belongs with the run controls: a thin rule under the stat bar.
        window.progress_bar.setParent(None)
        window.progress_bar.setTextVisible(False)
        window.progress_bar.setFixedHeight(6)
        window.progress_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        progress_holder = QWidget()
        holder_layout = QHBoxLayout(progress_holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.addWidget(window.progress_bar)
        progress_holder.setFixedWidth(150)
        self.segments.add_trailing(progress_holder)

        # The exporter's own status line is real feedback; surface it in the
        # guide bar rather than at the bottom of a scrolling panel.
        window.status_label.setParent(None)
        window.status_label.setObjectName("hint")
        window.status_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.status_slot.addWidget(window.status_label)

        holder = self.page.findChild(QGroupBox, "exportControlGroup")
        if holder is not None:
            holder.setVisible(False)

    def _normalize_embedded_widgets(self) -> None:
        """Fold the exporter's own widgets into the shell's conventions."""
        for scroll in self.page.findChildren(QScrollArea):
            scroll.setFrameShape(QFrame.Shape.NoFrame)
        for table in self.page.findChildren(QTableWidget):
            table.horizontalHeader().setDefaultAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )

    # -- workflow ----------------------------------------------------------

    def set_tab(self, index: int) -> None:
        if self.tabs:
            self.tabs.setCurrentIndex(index)
        self.sync_tabs(index)

    def sync_tabs(self, index: int) -> None:
        self.segments.set_current(index, completed=self.step_complete)
        self.update_guide(index)

    def step_complete(self, index: int) -> bool:
        window = self.maya_window
        if index == 0:
            return bool(window.source_dir_edit.text().strip() and window.output_dir_edit.text().strip())
        if index == 1:
            return window.file_table.rowCount() > 0 and window.assigned_row_count() > 0
        return window.results_table.rowCount() > 0

    def update_guide(self, index: int) -> None:
        window = self.maya_window
        queued = window.file_table.rowCount()
        assigned = window.assigned_row_count()
        results = window.results_table.rowCount()

        if index == 0:
            text = ("Point the exporter at a Maya source folder and an Alembic output folder, "
                    "then confirm the timeline rules and the character library.")
            action = "Next: build the shot queue"
        elif index == 1 and queued == 0:
            text = "Configuration is set. Scan the source folder to build the working shot queue."
            action = "Scan for Maya files"
        elif index == 1 and assigned == 0:
            text = "Assign at least one character to a shot; unassigned shots are skipped on export."
            action = ""
        elif index == 1 and results == 0:
            text = f"{assigned} of {queued} shots are ready. Start the export when the queue looks right."
            action = ""
        elif index == 1:
            text = "The queue has produced results. Move on to inspect each character export."
            action = "Next: review results"
        else:
            text = "Per-character progress, the objects each export wrote, and any failures to resolve."
            action = "Back to the shot queue"

        self.guide.set_text(text)
        self.next_button.setText(action)
        self.next_button.setVisible(bool(action))

    def go_next(self) -> None:
        if not self.tabs:
            return
        current = self.tabs.currentIndex()
        if current == 0:
            self.set_tab(1)
        elif current == 2:
            self.set_tab(1)
        elif self.maya_window.file_table.rowCount() == 0:
            self.maya_window.scan_maya_files()
        else:
            self.set_tab(2)

    def refresh(self) -> None:
        window = self.maya_window
        queued = window.file_table.rowCount()
        assigned = window.assigned_row_count()
        succeeded, failed = window.result_counts()

        self.queued_stat.set_value(queued)
        self.assigned_stat.set_value(assigned)
        self.assigned_stat.set_tone("ok" if queued and assigned == queued else ("warn" if queued else ""))
        self.exported_stat.set_value(succeeded)
        self.failed_stat.set_value(failed)
        self.failed_stat.set_tone("danger" if failed else "")

        self.segments.set_meta(0, "Ready" if self.step_complete(0) else "Needs paths")
        self.segments.set_meta(1, f"{queued} shots" if queued else "Not scanned")
        self.segments.set_meta(2, f"{succeeded + failed} runs" if window.results_table.rowCount() else "No runs")

        maya_bin = window.maya_path_edit.text().strip() or DEFAULT_MAYA_BIN
        ready = (Path(maya_bin) / "mayapy.exe").is_file()
        self.runtime_pill.set_state("mayapy ready" if ready else "mayapy missing", "maya" if ready else "danger")

        if self.tabs:
            self.sync_tabs(self.tabs.currentIndex())


# ===========================================================================
# Simulate (Houdini)
# ===========================================================================

class SimulatePage(QWidget):
    """Alembic queue, template matching, and the headless Houdini batch."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process: QProcess | None = None
        self._stdout_buffer = ""
        self._matched = 0
        self.settings = read_settings()
        self.build_ui()
        self.restore_settings()
        self.refresh_files()

    def build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = PageHeader(
            "Stage 03 · Houdini",
            "Vellum Simulation",
            "Match each Alembic to its template, cache Vellum, and write the final Alembic.",
            tone="houdini",
        )
        self.runtime_pill = Pill("hython", "neutral")
        self.header.add_action(self.runtime_pill)
        self.header.add_action_spacing(T.SPACE_1)

        refresh = QPushButton("Refresh")
        refresh.setIcon(T.icon(self, "refresh", "SP_BrowserReload", T.TEXT_MUTED))
        refresh.setToolTip("Re-scan the Alembic input folder and re-match templates")
        refresh.clicked.connect(self.refresh_files)
        self.header.add_action(refresh)

        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("danger")
        self.stop_button.setIcon(T.icon(self, "stop", "SP_MediaStop", T.DANGER))
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop_processing)
        self.header.add_action(self.stop_button)

        self.start_button = QPushButton("Start simulation")
        self.start_button.setObjectName("primary")
        self.start_button.setIcon(T.icon(self, "play", "SP_MediaPlay", "#FFFFFF"))
        self.start_button.clicked.connect(self.start_processing)
        self.header.add_action(self.start_button)
        root.addWidget(self.header)

        self.stats = StatBar()
        self.files_stat = self.stats.add("Alembics staged", "0", "houdini")
        self.matched_stat = self.stats.add("Templates matched", "0", "ok")
        self.missing_stat = self.stats.add("Unmatched", "0", "warn")
        self.cameras_stat = self.stats.add("Cameras found", "0", "houdini")
        self.library_stat = self.stats.add("Template library", "0")
        root.addWidget(self.stats)

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)

        queue_card = Card("Alembic queue", "0 files")
        self.queue_card = queue_card
        queue_card.body.setContentsMargins(1, 0, 1, 1)

        self.file_table = QTableWidget(0, 6)
        self.file_table.setHorizontalHeaderLabels(
            ["Alembic", "Character", "End frame", "Template", "Camera", "Status"]
        )
        configure_table(self.file_table)
        self.file_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.file_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        header_view = self.file_table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3, 4):
            header_view.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        fixed_column(self.file_table, 5, 128)
        queue_card.body.addWidget(self.file_table, 1)
        attach_empty_state(
            self.file_table,
            "No Alembics staged",
            "Set the Alembic input folder on the Paths tab, or run the Maya "
            "extraction first. Subfolders are searched.",
        )
        body.addWidget(queue_card)

        inspector = QFrame()
        inspector.setObjectName("card")
        inspector.setMinimumWidth(330)
        inspector.setMaximumWidth(420)
        inspector_layout = QVBoxLayout(inspector)
        inspector_layout.setContentsMargins(0, 0, 0, 0)
        inspector_layout.setSpacing(0)
        inspector_head = QFrame()
        inspector_head.setObjectName("cardHeader")
        head_layout = QHBoxLayout(inspector_head)
        head_layout.setContentsMargins(T.CARD_PADDING, 10, T.CARD_PADDING, 10)
        title = QLabel("Batch setup")
        title.setObjectName("sectionTitle")
        head_layout.addWidget(title)
        head_layout.addStretch(1)
        inspector_layout.addWidget(inspector_head)

        self.inspector_tabs = QTabWidget()
        self.inspector_tabs.addTab(self.build_setup_tab(), "Paths")
        self.inspector_tabs.addTab(self.build_options_tab(), "Options")
        self.inspector_tabs.addTab(self.build_flipbook_tab(), "Flipbook")
        self.inspector_tabs.addTab(self.build_contract_tab(), "Contract")
        inspector_layout.addWidget(self.inspector_tabs, 1)
        body.addWidget(inspector)
        body.setSizes([900, 380])
        frame = QWidget()
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        frame_layout.setSpacing(0)
        frame_layout.addWidget(body, 1)
        root.addWidget(frame, 1)

        root.addWidget(self.build_activity_panel())

        # Typing a path used to rescan the queue on every keystroke. The
        # fields now coalesce into one rescan once typing stops.
        self.rescan_timer = QTimer(self)
        self.rescan_timer.setSingleShot(True)
        self.rescan_timer.setInterval(RESCAN_DEBOUNCE_MS)
        self.rescan_timer.timeout.connect(self.refresh_files)
        self.input_field.edit.textChanged.connect(self.queue_rescan)
        self.templates_field.edit.textChanged.connect(self.queue_rescan)
        for field in (self.input_field, self.templates_field, self.output_field, self.hython_field):
            field.changed.connect(self.save_settings)
        self.dry_run.toggled.connect(self.save_settings)
        self.start_frame.valueChanged.connect(self.save_settings)

        self.camera_field.edit.textChanged.connect(self.queue_rescan)
        for field in (self.camera_field, self.flipbook_output_field, self.ffmpeg_field):
            field.changed.connect(self.save_settings)
        self.flipbook_enabled.toggled.connect(self.on_flipbook_toggled)
        self.look_combo.currentIndexChanged.connect(self.save_settings)
        for spin in (self.flip_width, self.flip_height, self.flip_fps,
                     self.flip_first_frame, self.workers_spin):
            spin.valueChanged.connect(self.save_settings)

    def _scroll_tab(self) -> tuple[QWidget, QVBoxLayout]:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(T.CARD_PADDING, T.SPACE_4, T.CARD_PADDING, T.CARD_PADDING)
        layout.setSpacing(T.SPACE_4)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return tab, layout

    def build_setup_tab(self) -> QWidget:
        tab, layout = self._scroll_tab()
        self.input_field = PathField(
            "Alembic input", "Folder holding the extracted .abc files",
            "Subfolders are searched, so a whole sequence's output works here.",
        )
        self.templates_field = PathField(
            "HIP templates", "Folder holding CharacterName.hip files",
        )
        self.output_field = PathField("Simulation output", "Folder for the final .abc files")
        self.hython_field = PathField("Hython runtime", "Folder holding hython.exe")
        for field in (self.input_field, self.templates_field, self.output_field, self.hython_field):
            layout.addWidget(field)
        layout.addStretch(1)
        return tab

    def build_options_tab(self) -> QWidget:
        tab, layout = self._scroll_tab()

        frame_label = QLabel("Simulation start frame")
        frame_label.setObjectName("fieldLabel")
        layout.addWidget(frame_label)
        self.start_frame = QSpinBox()
        self.start_frame.setRange(-100000, 100000)
        self.start_frame.setValue(-100)
        self.start_frame.setToolTip("Pre-roll frame the Vellum solve starts from")
        layout.addWidget(self.start_frame)
        hint = QLabel("Frames before the shot start let the cloth settle before the action.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        layout.addWidget(hrule())

        self.dry_run = QCheckBox("Dry run")
        layout.addWidget(self.dry_run)
        dry_hint = QLabel("Shortens every shot by 40 frames to validate the batch before a full cache.")
        dry_hint.setObjectName("hint")
        dry_hint.setWordWrap(True)
        layout.addWidget(dry_hint)

        layout.addStretch(1)
        return tab

    def build_flipbook_tab(self) -> QWidget:
        tab, layout = self._scroll_tab()

        self.flipbook_enabled = QCheckBox("Render a flipbook for every shot")
        layout.addWidget(self.flipbook_enabled)
        intro = QLabel(
            "After each shot caches, the shot camera is imported and the "
            "FlipBook node rendered through it, then encoded to MP4. Shots run "
            "one Houdini process each, so a crash costs one flipbook, never a "
            "cache."
        )
        intro.setObjectName("hint")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        layout.addWidget(hrule())

        self.camera_field = PathField(
            "Shot cameras", "Folder holding SEQ_Shot##_Camera.fbx files",
            "Matched to each Alembic by its sequence and shot tokens.",
        )
        self.flipbook_output_field = PathField(
            "Flipbook output", "Folder for the .mp4 files",
        )
        self.ffmpeg_field = PathField(
            "ffmpeg", "Path to ffmpeg.exe",
            "Needs libx264. Houdini's own hffmpeg.exe is built without it.",
        )
        for field in (self.camera_field, self.flipbook_output_field, self.ffmpeg_field):
            layout.addWidget(field)

        layout.addWidget(hrule())

        look_label = QLabel("Review look")
        look_label.setObjectName("fieldLabel")
        layout.addWidget(look_label)
        self.look_combo = QComboBox()
        for value, caption in (
            ("bright", "Bright -- lit, mid-grey backdrop and floor"),
            ("studio", "Studio -- lit, darker backdrop and floor"),
            ("dark", "Dark -- lit, near-black backdrop"),
            ("none", "None -- raw viewport on black"),
        ):
            self.look_combo.addItem(caption, value)
        layout.addWidget(self.look_combo)
        look_hint = QLabel(
            "Lights, backdrop and floor are built per shot from the camera and "
            "the character's bounding box. Nothing is added to your templates "
            "and nothing is saved back to them."
        )
        look_hint.setObjectName("hint")
        look_hint.setWordWrap(True)
        layout.addWidget(look_hint)

        layout.addWidget(hrule())

        res_label = QLabel("Resolution")
        res_label.setObjectName("fieldLabel")
        layout.addWidget(res_label)
        res_row = QHBoxLayout()
        res_row.setSpacing(T.SPACE_2)
        self.flip_width = QSpinBox()
        self.flip_width.setRange(0, 16384)
        self.flip_width.setSingleStep(160)
        self.flip_width.setToolTip("0 uses the shot camera's own resolution")
        self.flip_height = QSpinBox()
        self.flip_height.setRange(0, 16384)
        self.flip_height.setSingleStep(90)
        self.flip_height.setToolTip("0 uses the shot camera's own resolution")
        res_row.addWidget(self.flip_width, 1)
        times = QLabel("x")
        times.setObjectName("hint")
        res_row.addWidget(times)
        res_row.addWidget(self.flip_height, 1)
        layout.addLayout(res_row)
        res_hint = QLabel("Leave at 0 to use the camera's resolution.")
        res_hint.setObjectName("hint")
        res_hint.setWordWrap(True)
        layout.addWidget(res_hint)

        grid = QHBoxLayout()
        grid.setSpacing(T.SPACE_4)

        workers_box = QVBoxLayout()
        workers_box.setSpacing(T.SPACE_1)
        workers_label = QLabel("Parallel shots")
        workers_label.setObjectName("fieldLabel")
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 8)
        self.workers_spin.setToolTip(
            "Shots solved at once, each its own Houdini. Every worker is a "
            "full Vellum solve, so watch memory before raising this."
        )
        workers_box.addWidget(workers_label)
        workers_box.addWidget(self.workers_spin)
        grid.addLayout(workers_box, 1)

        fps_box = QVBoxLayout()
        fps_box.setSpacing(T.SPACE_1)
        fps_label = QLabel("Frame rate")
        fps_label.setObjectName("fieldLabel")
        self.flip_fps = QSpinBox()
        self.flip_fps.setRange(1, 120)
        fps_box.addWidget(fps_label)
        fps_box.addWidget(self.flip_fps)
        grid.addLayout(fps_box, 1)

        first_box = QVBoxLayout()
        first_box.setSpacing(T.SPACE_1)
        first_label = QLabel("First frame")
        first_label.setObjectName("fieldLabel")
        self.flip_first_frame = QSpinBox()
        self.flip_first_frame.setRange(-100000, 100000)
        self.flip_first_frame.setToolTip(
            "Where the MP4 starts. Leave at 1 to keep the pre-roll out of it."
        )
        first_box.addWidget(first_label)
        first_box.addWidget(self.flip_first_frame)
        grid.addLayout(first_box, 1)
        layout.addLayout(grid)

        layout.addStretch(1)
        return tab

    def build_contract_tab(self) -> QWidget:
        tab, layout = self._scroll_tab()
        intro = QLabel(
            "Every template must expose these nodes. The batch reads and writes "
            "them by path, so renaming a node in a HIP file breaks that character."
        )
        intro.setObjectName("bodyText")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        for path, purpose in (
            ("/obj/alembic1/alembic1", "Alembic input"),
            ("/obj/alembic1/vellumio1", "Vellum cache"),
            ("/obj/alembic1/rop_alembic1", "Final export"),
        ):
            row = QFrame()
            row.setObjectName("dataRow")
            row_layout = QVBoxLayout(row)
            row_layout.setContentsMargins(T.SPACE_3, T.SPACE_2, T.SPACE_3, T.SPACE_2)
            row_layout.setSpacing(1)
            node = QLabel(path)
            node.setObjectName("monoValue")
            note = QLabel(purpose)
            note.setObjectName("hint")
            row_layout.addWidget(node)
            row_layout.addWidget(note)
            layout.addWidget(row)

        layout.addStretch(1)
        return tab

    def build_activity_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("activityBar")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(T.PAGE_MARGIN, T.SPACE_3, T.PAGE_MARGIN, T.SPACE_3)
        layout.setSpacing(T.SPACE_2)

        head = QHBoxLayout()
        head.setSpacing(T.SPACE_2)
        title = QLabel("Activity")
        title.setObjectName("sectionTitle")
        head.addWidget(title)
        self.activity_tag = Tag("Idle", "neutral")
        head.addWidget(self.activity_tag)
        head.addSpacing(T.SPACE_2)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setMinimumWidth(180)
        head.addWidget(self.progress, 1)

        self.progress_label = QLabel("0%")
        self.progress_label.setObjectName("monoValue")
        self.progress_label.setFixedWidth(34)
        self.progress_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.progress_label)
        head.addSpacing(T.SPACE_2)

        clear = QPushButton("Clear")
        clear.setObjectName("ghost")
        clear.clicked.connect(lambda: self.log_text.clear())
        head.addWidget(clear)

        self.toggle_log = QToolButton()
        self.toggle_log.setCheckable(True)
        self.toggle_log.setChecked(True)
        self.toggle_log.setIcon(T.icon(self, "chevron-down", "SP_ArrowDown", T.TEXT_MUTED))
        self.toggle_log.setToolTip("Collapse the log")
        self.toggle_log.clicked.connect(self.toggle_activity)
        head.addWidget(self.toggle_log)
        layout.addLayout(head)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setObjectName("console")
        self.log_text.setFixedHeight(118)
        self.log_text.setPlaceholderText("Houdini process output appears here.")
        layout.addWidget(self.log_text)
        return panel

    def toggle_activity(self, expanded: bool) -> None:
        self.log_text.setVisible(expanded)
        self.toggle_log.setIcon(
            T.icon(
                self,
                "chevron-down" if expanded else "chevron-up",
                "SP_ArrowDown" if expanded else "SP_ArrowUp",
                T.TEXT_MUTED,
            )
        )
        self.toggle_log.setToolTip("Collapse the log" if expanded else "Expand the log")

    # -- settings ----------------------------------------------------------

    def restore_settings(self) -> None:
        houdini = self.settings.get("houdini", {})
        self.input_field.setText(houdini.get("input", ""))
        self.templates_field.setText(houdini.get("templates", str(TEMPLATES_DIR)))
        self.output_field.setText(houdini.get("output", ""))
        self.hython_field.setText(houdini.get("hython_dir", DEFAULT_HYTHON_DIR))
        self.dry_run.setChecked(bool(houdini.get("dry_run", False)))
        self.start_frame.setValue(int(houdini.get("start_frame", -100)))

        flip = houdini.get("flipbook", {})
        self.flipbook_enabled.setChecked(bool(flip.get("enabled", False)))
        self.camera_field.setText(flip.get("cameras", ""))
        self.flipbook_output_field.setText(flip.get("output", ""))
        self.ffmpeg_field.setText(flip.get("ffmpeg", DEFAULT_FFMPEG))
        wanted = flip.get("look", "bright")
        index = self.look_combo.findData(wanted)
        self.look_combo.setCurrentIndex(index if index >= 0 else 0)
        self.flip_width.setValue(int(flip.get("width", 1920)))
        self.flip_height.setValue(int(flip.get("height", 1080)))
        self.flip_fps.setValue(int(flip.get("fps", 24)))
        self.flip_first_frame.setValue(int(flip.get("first_frame", 1)))
        self.workers_spin.setValue(int(flip.get("workers", 1)))

        self.update_runtime_pill()
        self.sync_flipbook_controls()

    def save_settings(self, *_) -> None:
        settings = read_settings()
        settings["houdini"] = {
            "input": self.input_field.text(),
            "templates": self.templates_field.text(),
            "output": self.output_field.text(),
            "hython_dir": self.hython_field.text(),
            "dry_run": self.dry_run.isChecked(),
            "start_frame": self.start_frame.value(),
            "flipbook": {
                "enabled": self.flipbook_enabled.isChecked(),
                "cameras": self.camera_field.text(),
                "output": self.flipbook_output_field.text(),
                "ffmpeg": self.ffmpeg_field.text(),
                "look": self.look_combo.currentData(),
                "width": self.flip_width.value(),
                "height": self.flip_height.value(),
                "fps": self.flip_fps.value(),
                "first_frame": self.flip_first_frame.value(),
                "workers": self.workers_spin.value(),
            },
        }
        write_settings(settings)
        self.update_runtime_pill()

    def on_flipbook_toggled(self, *_) -> None:
        self.sync_flipbook_controls()
        self.save_settings()
        self.refresh_files()

    def sync_flipbook_controls(self) -> None:
        """Grey out the flipbook fields when flipbooks are off, and say so."""
        enabled = self.flipbook_enabled.isChecked()
        for widget in (self.camera_field, self.flipbook_output_field,
                       self.ffmpeg_field, self.look_combo, self.flip_width,
                       self.flip_height, self.flip_fps, self.flip_first_frame,
                       self.workers_spin):
            widget.setEnabled(enabled)
        self.start_button.setText(
            "Simulate + flipbook" if enabled else "Start simulation")
        self.file_table.setColumnHidden(4, not enabled)
        self.cameras_stat.setVisible(enabled)

    def queue_rescan(self, *_) -> None:
        """Ask for a rescan once the user stops typing."""
        self.rescan_timer.start()

    @staticmethod
    def file_index(folder: str) -> dict[str, Path]:
        """Lowercased filename -> path, listing the folder exactly once.

        Both lookups below run for every row in the queue. Walking the
        directory each time is what made a large queue on a network share
        crawl.
        """
        folder = (folder or "").strip()
        if not folder:
            return {}
        directory = Path(folder)
        if not directory.is_dir():
            return {}
        try:
            return {p.name.lower(): p for p in directory.iterdir() if p.is_file()}
        except OSError:
            return {}

    @staticmethod
    def camera_for(abc_name: str, index: dict[str, Path]) -> Path | None:
        """The shot camera FBX matching an Alembic's sequence and shot tokens."""
        match = re.match(r"^([^_]+)_([^_]+)_", abc_name)
        if not match:
            return None
        return index.get(f"{match.group(1)}_{match.group(2)}_Camera.fbx".lower())

    def hython_path(self) -> Path:
        value = Path(self.hython_field.text())
        return value if value.name.lower() == "hython.exe" else value / "hython.exe"

    def update_runtime_pill(self) -> None:
        available = self.hython_path().is_file()
        self.runtime_pill.set_state(
            "hython ready" if available else "hython missing",
            "houdini" if available else "danger",
        )

    # -- queue -------------------------------------------------------------

    def matched_count(self) -> int:
        return self._matched

    def refresh_files(self, *_) -> None:
        from houdini.headless_runner import parse_filename

        input_dir = Path(self.input_field.text()) if self.input_field.text() else None
        template_dir = Path(self.templates_field.text()) if self.templates_field.text() else None
        files = []
        if input_dir and input_dir.is_dir():
            # Recursive, to match batch_flipbook.find_alembics. The Maya stage
            # writes each shot into its own folder, so a flat scan showed an
            # empty queue for a sequence the batch would have processed in
            # full. Sorting by path groups the rows by shot.
            try:
                files = sorted(p for p in input_dir.rglob("*.abc") if p.is_file())
            except OSError:
                files = []

        template_index = self.file_index(self.templates_field.text())
        camera_index = self.file_index(self.camera_field.text())

        self.file_table.setRowCount(0)
        matched = 0
        cameras_found = 0
        for path in files:
            row = self.file_table.rowCount()
            self.file_table.insertRow(row)
            parsed = parse_filename(path.name)
            character = parsed[2] if parsed else "Unrecognised"
            end_frame = str(parsed[3]) if parsed else "--"
            # find_template walks the folder whenever the direct name misses,
            # which is once per unmatched row; the index answers from memory.
            template = (
                template_index.get(f"{character}.hip".lower()) if parsed else None
            )
            if template:
                matched += 1

            # A bare filename hides which shot folder a row came from, so
            # nested files show their path relative to the input folder.
            try:
                label = path.relative_to(input_dir).as_posix()
            except (ValueError, TypeError):
                label = path.name
            name_item = QTableWidgetItem(label)
            name_item.setFont(T.mono_font())
            name_item.setToolTip(str(path))
            self.file_table.setItem(row, 0, name_item)
            self.file_table.setItem(row, 1, QTableWidgetItem(character))
            frame_item = QTableWidgetItem(end_frame)
            frame_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.file_table.setItem(row, 2, frame_item)
            template_item = QTableWidgetItem(template.name if template else "--")
            template_item.setFont(T.mono_font())
            self.file_table.setItem(row, 3, template_item)

            camera = self.camera_for(path.name, camera_index) if parsed else None
            if camera is not None:
                cameras_found += 1
            camera_item = QTableWidgetItem(camera.name if camera else "--")
            camera_item.setFont(T.mono_font())
            if camera is None and self.flipbook_enabled.isChecked():
                camera_item.setToolTip(
                    "No matching SEQ_Shot##_Camera.fbx; this shot will be skipped."
                )
            self.file_table.setItem(row, 4, camera_item)

            if not parsed:
                cell = status_cell("Unparsed", "danger")
                cell.tag.setToolTip(
                    "Filename does not carry sequence, shot, character, and end frame."
                )
            elif template:
                cell = status_cell("Matched", "ok")
            else:
                cell = status_cell("No template", "warn")
                cell.tag.setToolTip(f"No {character}.hip in the template folder.")
            self.file_table.setCellWidget(row, 5, cell)

        self._matched = matched
        missing = len(files) - matched
        self.queue_card.set_meta(f"{len(files)} files  ·  {matched} ready")
        self.files_stat.set_value(len(files))
        self.matched_stat.set_value(matched)
        self.matched_stat.set_tone("ok" if files and matched == len(files) else "")
        self.missing_stat.set_value(missing)
        self.missing_stat.set_tone("warn" if missing else "")
        self.cameras_stat.set_value(cameras_found)
        self.cameras_stat.set_tone(
            "ok" if files and cameras_found == len(files) else "warn" if files else "")
        self.library_stat.set_value(count_templates())

    # -- run ---------------------------------------------------------------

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

        if self.flipbook_enabled.isChecked():
            for label, value in (
                ("Shot cameras", self.camera_field.text()),
                ("Flipbook output", self.flipbook_output_field.text()),
            ):
                if not value:
                    return f"{label} is required when flipbooks are enabled."
            if not Path(self.camera_field.text()).is_dir():
                return "The shot cameras folder does not exist."
            ffmpeg = self.ffmpeg_field.text().strip()
            if not ffmpeg:
                return "An ffmpeg path is required when flipbooks are enabled."
            if not Path(ffmpeg).is_file() and not shutil.which(ffmpeg):
                return f"ffmpeg was not found at:\n{ffmpeg}"
        return None

    def start_processing(self) -> None:
        error = self.validate()
        if error:
            self.inspector_tabs.setCurrentIndex(0)
            QMessageBox.warning(self, "Cannot start", error)
            return
        self.save_settings()
        Path(self.output_field.text()).mkdir(parents=True, exist_ok=True)
        flipbooks = self.flipbook_enabled.isChecked()
        if flipbooks:
            Path(self.flipbook_output_field.text()).mkdir(parents=True, exist_ok=True)
        self.set_progress(0)
        self.log_text.clear()
        self.append_log(
            "Starting simulation and flipbook batch..." if flipbooks
            else "Starting headless Houdini process..."
        )
        self.activity_tag.set_state("Running", "running")
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)

        process = QProcess(self)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONIOENCODING", "utf-8")
        process.setProcessEnvironment(environment)
        process.setWorkingDirectory(str(ROOT))
        process.readyReadStandardOutput.connect(self.read_output)
        process.finished.connect(self.process_finished)
        process.errorOccurred.connect(self.process_error)
        self.process = process

        if flipbooks:
            # The flipbook batch runs under this interpreter and spawns one
            # hython per shot: Houdini's OpenGL ROP cannot render twice in a
            # process, so a single long-lived one is not an option.
            arguments = [
                str(HOUDINI_DIR / "batch_flipbook.py"),
                "--input", self.input_field.text(),
                "--templates", self.templates_field.text(),
                "--cameras", self.camera_field.text(),
                "--sim-output", self.output_field.text(),
                "--flipbook-output", self.flipbook_output_field.text(),
                "--hython", str(self.hython_path()),
                "--ffmpeg", self.ffmpeg_field.text(),
                "--look", self.look_combo.currentData(),
                "--start-frame", str(self.start_frame.value()),
                "--first-frame", str(self.flip_first_frame.value()),
                "--fps", str(self.flip_fps.value()),
                "--workers", str(self.workers_spin.value()),
                # Houdini can hang in its crash handler once a shot is done,
                # holding a worker slot; the driver kills it shortly after the
                # work has landed on disk.
                "--shot-timeout", "180",
            ]
            if self.flip_width.value() and self.flip_height.value():
                arguments += ["--width", str(self.flip_width.value()),
                              "--height", str(self.flip_height.value())]
            process.start(sys.executable, arguments)
        else:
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

    def set_progress(self, value: int) -> None:
        self.progress.setValue(value)
        self.progress_label.setText(f"{value}%")

    def read_output(self) -> None:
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
                    self.set_progress(int(line.split(":", 1)[1]))
                except ValueError:
                    self.append_log(line)
            elif line:
                self.append_log(line)

    def append_log(self, message: str) -> None:
        """Write one line to the console, tinted by severity."""
        self.log_text.append(
            f'<span style="color:{log_color(message)};">{html.escape(message)}</span>'
        )
        bar = self.log_text.verticalScrollBar()
        bar.setValue(bar.maximum())

    def stop_processing(self) -> None:
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.append_log("Stop requested. Terminating hython...")
            self.activity_tag.set_state("Stopping", "warn")
            self.process.terminate()
            QTimer.singleShot(4000, self.force_kill)

    def force_kill(self) -> None:
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()

    def process_finished(self, exit_code: int, _status) -> None:
        if self._stdout_buffer.strip():
            self.append_log(self._stdout_buffer.strip())
            self._stdout_buffer = ""
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        if exit_code == 0:
            self.set_progress(100)
            self.activity_tag.set_state("Complete", "ok")
            self.append_log("Simulation batch completed successfully.")
            QMessageBox.information(self, "Simulation complete", "Houdini processing completed successfully.")
        else:
            self.activity_tag.set_state("Attention", "danger")
            self.append_log(f"Simulation process exited with code {exit_code}.")
            QMessageBox.warning(
                self,
                "Simulation finished with issues",
                "The batch completed with one or more failed or skipped files. "
                "Review Activity for details.",
            )
        self.process = None
        self.refresh_files()

    def process_error(self, error) -> None:
        self.append_log(f"[ERROR] Process error: {error}")
        self.activity_tag.set_state("Error", "danger")
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)


# ===========================================================================
# Review
# ===========================================================================

class ReviewPage(QWidget):
    """One place to confirm what shipped and read what the processes said."""

    def __init__(self, navigate, maya_window, houdini_page, parent=None):
        super().__init__(parent)
        self.navigate = navigate
        self.maya_window = maya_window
        self.houdini_page = houdini_page

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = PageHeader(
            "Stage 04 · Delivery",
            "Review & Delivery",
            "Extraction results, simulation readiness, and the latest process activity.",
        )
        refresh = QPushButton("Refresh")
        refresh.setIcon(T.icon(self, "refresh", "SP_BrowserReload", T.TEXT_MUTED))
        refresh.clicked.connect(self.refresh)
        self.header.add_action(refresh)
        root.addWidget(self.header)

        self.stats = StatBar()
        self.processed_stat = self.stats.add("Export runs", "0", "maya")
        self.success_stat = self.stats.add("Succeeded", "0", "ok")
        self.failed_stat = self.stats.add("Failed", "0", "danger")
        self.houdini_stat = self.stats.add("Templates matched", "0", "houdini")
        root.addWidget(self.stats)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        body_layout.setSpacing(T.SPACE_4)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        maya_card = Card("Maya extraction results", "")
        maya_card.body.setContentsMargins(1, 0, 1, 1)
        open_maya = QPushButton("Open full results")
        open_maya.setObjectName("link")
        open_maya.setCursor(Qt.CursorShape.PointingHandCursor)
        open_maya.clicked.connect(self.open_maya_results)
        maya_card.add_header_action(open_maya)

        self.results_table = QTableWidget(0, 4)
        self.results_table.setHorizontalHeaderLabels(["Shot", "Character", "Status", "Output"])
        configure_table(self.results_table)
        self.results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        results_header = self.results_table.horizontalHeader()
        results_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        results_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        results_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        fixed_column(self.results_table, 2, 134)
        maya_card.body.addWidget(self.results_table, 1)
        attach_empty_state(
            self.results_table,
            "No extraction runs yet",
            "Results appear here as soon as a Maya export starts.",
        )
        split.addWidget(maya_card)

        houdini_card = Card("Houdini activity", "")
        houdini_card.body.setContentsMargins(1, 0, 1, 1)
        open_houdini = QPushButton("Open simulation")
        open_houdini.setObjectName("link")
        open_houdini.setCursor(Qt.CursorShape.PointingHandCursor)
        open_houdini.clicked.connect(lambda: navigate(2))
        houdini_card.add_header_action(open_houdini)

        self._mirrored_log = ""
        self.houdini_summary = QTextEdit()
        self.houdini_summary.setReadOnly(True)
        self.houdini_summary.setObjectName("console")
        self.houdini_summary.setPlaceholderText("No Houdini activity yet.")
        houdini_card.body.addWidget(self.houdini_summary, 1)
        split.addWidget(houdini_card)
        split.setSizes([700, 500])

        body_layout.addWidget(split, 1)
        root.addWidget(body, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2000)
        self.refresh()

    def open_maya_results(self) -> None:
        self.navigate(1)
        window = self.window()
        if isinstance(window, MainWindow):
            window.extract_page.set_tab(2)

    def refresh(self) -> None:
        rows = self.maya_window.export_result_rows()
        succeeded, failed = self.maya_window.result_counts()

        self.results_table.setRowCount(0)
        for shot, character, status, tone, output in rows:
            row = self.results_table.rowCount()
            self.results_table.insertRow(row)
            shot_item = QTableWidgetItem(shot)
            shot_item.setToolTip(shot)
            self.results_table.setItem(row, 0, shot_item)
            self.results_table.setItem(row, 1, QTableWidgetItem(character))
            self.results_table.setCellWidget(row, 2, status_cell(status, tone))
            output_item = QTableWidgetItem(output or "--")
            output_item.setFont(T.mono_font())
            output_item.setToolTip(output)
            self.results_table.setItem(row, 3, output_item)

        self.processed_stat.set_value(len(rows))
        self.success_stat.set_value(succeeded)
        self.failed_stat.set_value(failed)
        self.failed_stat.set_tone("danger" if failed else "")

        total = self.houdini_page.file_table.rowCount()
        matched = self.houdini_page.matched_count()
        self.houdini_stat.set_value(f"{matched} / {total}" if total else "0")

        log = self.houdini_page.log_text.toPlainText()[-12000:]
        if log != self._mirrored_log:
            self._mirrored_log = log
            self.houdini_summary.setHtml(log_html(log))
            bar = self.houdini_summary.verticalScrollBar()
            bar.setValue(bar.maximum())


# ===========================================================================
# Shell
# ===========================================================================

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Cinematic Vellum — Command Deck")
        self.resize(1520, 920)
        self.setMinimumSize(1180, 720)
        self.build_ui()
        self.install_shortcuts()

    def build_ui(self) -> None:
        shell = QWidget()
        shell.setObjectName("appShell")
        self.setCentralWidget(shell)
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = Sidebar(self.navigate)
        self.sidebar.folder_button.clicked.connect(lambda: QDesktopServices.openUrl(ROOT.as_uri()))
        self.sidebar.command_button.clicked.connect(self.show_command_menu)
        layout.addWidget(self.sidebar)

        self.pages = QStackedWidget()
        self.pages.setObjectName("pages")
        layout.addWidget(self.pages, 1)

        self.maya_window = MayaAlembicExporterGUI()
        self.simulate_page = SimulatePage()
        self.overview_page = OverviewPage(self.navigate, self.maya_window, self.simulate_page)
        self.extract_page = ExtractPage(self.maya_window)
        self.review_page = ReviewPage(self.navigate, self.maya_window, self.simulate_page)
        for page in (self.overview_page, self.extract_page, self.simulate_page, self.review_page):
            self.pages.addWidget(page)

        self.status_timer = QTimer(self)
        self.status_timer.timeout.connect(self.refresh_sidebar)
        self.status_timer.start(1500)
        self.navigate(0)
        self.refresh_sidebar()

    def install_shortcuts(self) -> None:
        for index in range(len(STAGES)):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index + 1}"), self)
            shortcut.activated.connect(lambda value=index: self.navigate(value))
        command = QShortcut(QKeySequence("Ctrl+K"), self)
        command.activated.connect(self.show_command_menu)

    def navigate(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        self.sidebar.set_current(index)
        if index == 3:
            self.review_page.refresh()

    def refresh_sidebar(self) -> None:
        """Keep the sidebar's per-stage status honest without opening a page."""
        maya_ready = self.overview_page.maya_runtime_ready()
        houdini_ready = self.simulate_page.hython_path().is_file()
        self.sidebar.set_runtime("maya", maya_ready)
        self.sidebar.set_runtime("houdini", houdini_ready)

        if maya_ready and houdini_ready:
            self.sidebar.set_stage_status(0, "Pipeline online", "ok")
        else:
            self.sidebar.set_stage_status(0, "Runtime attention", "warn")

        queued = self.maya_window.file_table.rowCount()
        assigned = self.maya_window.assigned_row_count()
        if not queued:
            self.sidebar.set_stage_status(1, "No shots scanned", "neutral")
        elif assigned == queued:
            self.sidebar.set_stage_status(1, f"{queued} shots ready", "ok")
        else:
            self.sidebar.set_stage_status(1, f"{assigned} of {queued} assigned", "warn")

        total = self.simulate_page.file_table.rowCount()
        matched = self.simulate_page.matched_count()
        running = (
            self.simulate_page.process is not None
            and self.simulate_page.process.state() != QProcess.ProcessState.NotRunning
        )
        if running:
            self.sidebar.set_stage_status(2, "Simulation running", "running")
        elif not total:
            self.sidebar.set_stage_status(2, "No Alembics staged", "neutral")
        elif matched == total:
            self.sidebar.set_stage_status(2, f"{total} ready to simulate", "ok")
        else:
            self.sidebar.set_stage_status(2, f"{total - matched} unmatched", "warn")

        succeeded, failed = self.maya_window.result_counts()
        if failed:
            self.sidebar.set_stage_status(3, f"{failed} failed", "danger")
        elif succeeded:
            self.sidebar.set_stage_status(3, f"{succeeded} delivered", "ok")
        else:
            self.sidebar.set_stage_status(3, "Nothing delivered yet", "neutral")

    def show_command_menu(self) -> None:
        menu = QMenu(self)
        for index, (number, name, _detail, glyph) in enumerate(STAGES):
            action = menu.addAction(T.glyph(glyph, T.TEXT_DIM), f"Go to {name}")
            action.setShortcut(QKeySequence(f"Ctrl+{index + 1}"))
            action.triggered.connect(lambda _checked=False, value=index: self.navigate(value))
        menu.addSeparator()
        scan = menu.addAction("Scan for Maya files")
        scan.triggered.connect(self.maya_window.scan_maya_files)
        refresh = menu.addAction("Refresh Alembic queue")
        refresh.triggered.connect(self.simulate_page.refresh_files)
        menu.addSeparator()
        open_project = menu.addAction("Open project folder")
        open_project.triggered.connect(lambda: QDesktopServices.openUrl(ROOT.as_uri()))
        open_templates = menu.addAction("Open template library")
        open_templates.setEnabled(TEMPLATES_DIR.is_dir())
        open_templates.triggered.connect(lambda: QDesktopServices.openUrl(TEMPLATES_DIR.as_uri()))
        menu.exec(self.mapToGlobal(self.rect().center()))

    def closeEvent(self, event):
        process = self.simulate_page.process
        if process and process.state() != QProcess.ProcessState.NotRunning:
            answer = QMessageBox.question(
                self,
                "A simulation is running",
                "Stop the active Houdini process and close Command Deck?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            process.kill()
            process.waitForFinished(3000)
        try:
            self.maya_window.stop_export()
        except Exception:
            pass
        event.accept()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Cinematic Vellum — Command Deck")
    app.setOrganizationName("Cinematic Vellum")
    app.setStyle("Fusion")
    T.apply_fonts(app)
    app.setStyleSheet(T.stylesheet())
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
