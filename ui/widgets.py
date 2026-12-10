"""Shared components.

These are the parts every workspace is assembled from. A page that needs a
title bar, a row of counters, a card, or a status chip takes it from here
rather than hand-rolling one, which is what keeps the Overview, the Maya
extraction workspace and the Houdini simulation workspace visually identical
in everything except their content.
"""

from __future__ import annotations

from html import escape

from PyQt6.QtCore import QEvent, QObject, Qt, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QTableWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme as T


# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------

def hrule(parent: QWidget | None = None) -> QFrame:
    rule = QFrame(parent)
    rule.setObjectName("hRule")
    rule.setFrameShape(QFrame.Shape.NoFrame)
    return rule


def vrule(height: int = 18, parent: QWidget | None = None) -> QFrame:
    rule = QFrame(parent)
    rule.setObjectName("vRule")
    rule.setFrameShape(QFrame.Shape.NoFrame)
    rule.setFixedHeight(height)
    return rule


def reserve_bold_width(label: QLabel, weight: QFont.Weight = QFont.Weight.DemiBold) -> QLabel:
    """Reserve enough width for the label's *heaviest* state.

    Nav entries and workflow steps go semibold when active. Qt does not re-run
    the parent layout for a style-sheet-driven weight change, so without a
    reserved width the text clips the moment it is selected.
    """
    heavy = QFont(label.font())
    heavy.setWeight(weight)
    label.setMinimumWidth(QFontMetrics(heavy).horizontalAdvance(label.text()) + 2)
    return label


def eyebrow(text: str, tone: str = "") -> QLabel:
    """An uppercase kicker. Tracked from Python -- QSS drops letter-spacing."""
    label = QLabel(text.upper())
    label.setObjectName("eyebrow")
    label.setFont(T.tracked_font(7.5, QFont.Weight.Bold, spacing=0.9))
    if tone:
        T.set_prop(label, "tone", tone)
    return label


class Pill(QLabel):
    """A rounded status chip for headers and panels."""

    def __init__(self, text: str = "", tone: str = "neutral", parent=None):
        super().__init__(text, parent)
        self.setObjectName("pill")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        T.set_prop(self, "tone", tone)

    def set_state(self, text: str, tone: str) -> None:
        self.setText(text)
        self.set_tone(tone)


class Tag(QLabel):
    """A squarer status chip, for use inside table cells."""

    def __init__(self, text: str = "", tone: str = "neutral", parent=None):
        super().__init__(text, parent)
        self.setObjectName("tag")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        T.set_prop(self, "tone", tone)

    def set_state(self, text: str, tone: str) -> None:
        self.setText(text)
        T.set_prop(self, "tone", tone)


class Dot(QLabel):
    """A 6px state indicator."""

    def __init__(self, tone: str = "neutral", parent=None):
        super().__init__(parent)
        self.setObjectName("dot")
        self.setFixedSize(6, 6)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        T.set_prop(self, "tone", tone)


class ClickableFrame(QFrame):
    """A frame that behaves like a button.

    Navigation entries and workflow segments need a button's behaviour but a
    panel's internal structure (an index, a name and a live status line), which
    a ``QPushButton`` cannot host because its children would swallow the click.
    """

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


# ---------------------------------------------------------------------------
# Counters
# ---------------------------------------------------------------------------

class StatTile(QFrame):
    """One number and what it counts, optionally with a qualifier beneath."""

    def __init__(self, label: str, value: str = "0", tone: str = "", detail: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("statTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(T.SPACE_5, T.SPACE_3, T.SPACE_5, T.SPACE_3)
        layout.setSpacing(1)

        self.value_label = QLabel(value)
        self.value_label.setObjectName("statValue")
        # Tabular figures keep the counters from jittering as they tick up.
        self.value_label.setFont(T.figure_font(18))
        if tone:
            T.set_prop(self.value_label, "tone", tone)

        self.caption = QLabel(label)
        self.caption.setObjectName("statLabel")

        layout.addWidget(self.value_label)
        layout.addWidget(self.caption)

        self.detail_label = QLabel(detail)
        self.detail_label.setObjectName("statDelta")
        self.detail_label.setVisible(bool(detail))
        layout.addWidget(self.detail_label)

    def set_value(self, value) -> None:
        self.value_label.setText(str(value))

    def set_tone(self, tone: str) -> None:
        T.set_prop(self.value_label, "tone", tone)

    def set_detail(self, text: str) -> None:
        self.detail_label.setText(text)
        self.detail_label.setVisible(bool(text))


class StatBar(QFrame):
    """The strip of counters that sits directly under every page header."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("statBar")
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(T.PAGE_MARGIN - T.SPACE_5, 0, T.PAGE_MARGIN, 0)
        self._layout.setSpacing(0)
        self._tiles: list[StatTile] = []
        self._trailing = QHBoxLayout()
        self._trailing.setContentsMargins(0, 0, 0, 0)
        self._trailing.setSpacing(T.SPACE_2)
        self._layout.addStretch(1)
        self._layout.addLayout(self._trailing)

    def add(self, label: str, value: str = "0", tone: str = "", detail: str = "") -> StatTile:
        tile = StatTile(label, value, tone, detail)
        if not self._tiles:
            T.set_prop(tile, "first", "true")
        self._layout.insertWidget(len(self._tiles), tile)
        self._tiles.append(tile)
        return tile

    def add_trailing(self, widget: QWidget) -> QWidget:
        self._trailing.addWidget(widget)
        return widget


# ---------------------------------------------------------------------------
# Page frame
# ---------------------------------------------------------------------------

class PageHeader(QFrame):
    """Identity and primary actions, identical on every page.

    ``kicker`` names the stage and its DCC, ``title`` names the screen, and
    everything added through :meth:`add_action` lands on the right, so the
    primary control is always in the same place.
    """

    def __init__(self, kicker: str, title: str, subtitle: str = "", tone: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("pageHeader")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(T.PAGE_MARGIN, T.SPACE_3, T.PAGE_MARGIN, T.SPACE_3)
        layout.setSpacing(T.SPACE_3)

        titles = QVBoxLayout()
        titles.setSpacing(1)

        kicker_row = QHBoxLayout()
        kicker_row.setSpacing(6)
        kicker_row.setContentsMargins(0, 0, 0, 0)
        self.dot = Dot(tone or "neutral")
        kicker_row.addWidget(self.dot)
        kicker_row.addWidget(eyebrow(kicker, tone))
        kicker_row.addStretch()
        titles.addLayout(kicker_row)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("pageTitle")
        titles.addWidget(self.title_label)

        if subtitle:
            self.subtitle_label = QLabel(subtitle)
            self.subtitle_label.setObjectName("pageSubtitle")
            titles.addWidget(self.subtitle_label)

        layout.addLayout(titles)
        layout.addStretch(1)

        self.actions = QHBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.setSpacing(T.SPACE_2)
        layout.addLayout(self.actions)

    def add_action(self, widget: QWidget) -> QWidget:
        self.actions.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return widget

    def add_action_spacing(self, width: int = T.SPACE_2) -> None:
        self.actions.addSpacing(width)


class Card(QFrame):
    """A titled panel. ``body`` is the layout callers fill."""

    def __init__(self, title: str = "", meta: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.header: QFrame | None = None
        if title:
            self.header = QFrame()
            self.header.setObjectName("cardHeader")
            head = QHBoxLayout(self.header)
            head.setContentsMargins(T.CARD_PADDING, 10, T.CARD_PADDING, 10)
            head.setSpacing(T.SPACE_2)
            self.title_label = QLabel(title)
            self.title_label.setObjectName("sectionTitle")
            head.addWidget(self.title_label)
            self.meta_label = QLabel(meta)
            self.meta_label.setObjectName("muted")
            head.addWidget(self.meta_label)
            head.addStretch(1)
            self.header_actions = QHBoxLayout()
            self.header_actions.setContentsMargins(0, 0, 0, 0)
            self.header_actions.setSpacing(T.SPACE_2)
            head.addLayout(self.header_actions)
            outer.addWidget(self.header)

        self.body = QVBoxLayout()
        self.body.setContentsMargins(
            T.CARD_PADDING, T.SPACE_3 if title else T.CARD_PADDING, T.CARD_PADDING, T.CARD_PADDING
        )
        self.body.setSpacing(T.SPACE_3)
        outer.addLayout(self.body, 1)

    def set_meta(self, text: str) -> None:
        if self.header is not None:
            self.meta_label.setText(text)

    def add_header_action(self, widget: QWidget) -> QWidget:
        if self.header is not None:
            self.header_actions.addWidget(widget)
        return widget


class DataRow(QFrame):
    """A labelled row that reports a value and a state."""

    def __init__(self, label: str, value: str = "", tone: str = "neutral", parent=None):
        super().__init__(parent)
        self.setObjectName("dataRow")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(T.SPACE_3, T.SPACE_2, T.SPACE_2, T.SPACE_2)
        layout.setSpacing(T.SPACE_2)

        self.name = QLabel(label)
        self.name.setObjectName("fieldLabel")
        layout.addWidget(self.name)
        layout.addStretch(1)

        self.detail = QLabel("")
        self.detail.setObjectName("monoValue")
        layout.addWidget(self.detail)

        self.pill = Pill(value, tone)
        layout.addWidget(self.pill)

    def set_state(self, value: str, tone: str, detail: str = "") -> None:
        self.pill.set_state(value, tone)
        self.detail.setText(detail)


class EmptyState(QWidget):
    """The 'nothing here yet, and here is how to change that' block."""

    def __init__(self, title: str, body: str = "", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(T.SPACE_5, T.SPACE_5, T.SPACE_5, T.SPACE_5)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("emptyTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_label)

        self.body_label = QLabel(body)
        self.body_label.setObjectName("emptyBody")
        self.body_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body_label.setWordWrap(True)
        self.body_label.setVisible(bool(body))
        layout.addWidget(self.body_label)

    def set_text(self, title: str, body: str = "") -> None:
        self.title_label.setText(title)
        self.body_label.setText(body)
        self.body_label.setVisible(bool(body))


class _OverlayKeeper(QObject):
    """Keeps a table's empty-state overlay centred and in sync with row count."""

    def __init__(self, table: QAbstractItemView, overlay: EmptyState):
        super().__init__(table)
        self.table = table
        self.overlay = overlay
        table.viewport().installEventFilter(self)
        model = table.model()
        if model is not None:
            model.rowsInserted.connect(self.sync)
            model.rowsRemoved.connect(self.sync)
            model.modelReset.connect(self.sync)
        self.sync()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.reposition()
        return False

    def reposition(self) -> None:
        viewport = self.table.viewport()
        self.overlay.setGeometry(0, 0, viewport.width(), viewport.height())

    def sync(self, *_) -> None:
        model = self.table.model()
        empty = model is None or model.rowCount() == 0
        self.overlay.setVisible(empty)
        if empty:
            self.reposition()
            self.overlay.raise_()


def configure_table(table: QTableWidget, row_height: int = T.ROW_HEIGHT, stretch_last: bool = False) -> QTableWidget:
    """Apply the product's table conventions in one call.

    Header labels read left-to-right like the cells beneath them, the grid is
    off (row separators carry the structure instead), and rows are selected
    whole because every row is one shot or one export.
    """
    header = table.horizontalHeader()
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    header.setHighlightSections(False)
    header.setStretchLastSection(stretch_last)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(row_height)
    table.setShowGrid(False)
    table.setAlternatingRowColors(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setWordWrap(False)
    return table


def fixed_column(table: QTableWidget, index: int, width: int) -> None:
    """Pin a column to an explicit width.

    ``ResizeToContents`` measures items, not cell widgets, so any column that
    holds a status tag has to be sized by hand or the tag gets clipped to the
    header's width.
    """
    table.horizontalHeader().setSectionResizeMode(index, QHeaderView.ResizeMode.Fixed)
    table.setColumnWidth(index, width)


def status_cell(text: str, tone: str) -> QWidget:
    """A status tag padded to sit on a table row's text baseline.

    The tag stays reachable as ``holder.tag`` so a row's state can be read back
    without parsing its label.
    """
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(10, 0, 10, 0)
    layout.setSpacing(0)
    tag = Tag(text, tone)
    layout.addWidget(tag)
    layout.addStretch(1)
    holder.tag = tag
    return holder


def log_color(line: str) -> str:
    """The colour one line of DCC output should be printed in.

    A thirty-shot batch produces a lot of text; tinting the two severities that
    matter makes a failure findable by scrolling rather than by reading.
    """
    upper = line.upper()
    if "[ERROR]" in upper or "TRACEBACK" in upper:
        return T.DANGER
    if "[WARNING]" in upper or "SKIP" in upper:
        return T.WARN
    if line.startswith("==") or "COMPLETE" in upper or "SUCCESS" in upper:
        return T.OK
    return T.TEXT_DIM


def log_html(text: str) -> str:
    """Render a block of process output as severity-tinted HTML."""
    rows = []
    for line in text.splitlines():
        rows.append(
            f'<div style="color:{log_color(line)};white-space:pre;">{escape(line) or "&nbsp;"}</div>'
        )
    return "".join(rows)


def attach_empty_state(table: QTableWidget, title: str, body: str = "") -> EmptyState:
    """Show ``title``/``body`` over ``table`` whenever it has no rows."""
    overlay = EmptyState(title, body, table.viewport())
    overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    keeper = _OverlayKeeper(table, overlay)
    overlay.keeper = keeper  # keep the filter alive alongside the overlay
    return overlay


# ---------------------------------------------------------------------------
# Fields
# ---------------------------------------------------------------------------

class PathField(QWidget):
    """A labelled folder path with a browse button.

    Paths are shown in the mono face: a TD reads these character by character
    when a share is wrong, and a proportional font makes that harder.
    """

    changed = pyqtSignal()

    def __init__(self, label: str, placeholder: str = "", hint: str = "", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        caption = QLabel(label)
        caption.setObjectName("fieldLabel")
        layout.addWidget(caption)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setProperty("role", "path")
        self.edit.editingFinished.connect(self.changed)
        self.edit.textChanged.connect(self._sync_tooltip)

        self.button = QToolButton()
        self.button.setObjectName("browse")
        self.button.setIcon(T.icon(self, "folder-open", "SP_DirOpenIcon", T.TEXT_MUTED))
        self.button.setToolTip(f"Browse for {label.lower()}")
        self.button.clicked.connect(self.browse)

        row.addWidget(self.edit, 1)
        row.addWidget(self.button)
        layout.addLayout(row)

        if hint:
            note = QLabel(hint)
            note.setObjectName("hint")
            note.setWordWrap(True)
            layout.addWidget(note)

    def browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select folder", self.edit.text().strip())
        if folder:
            self.edit.setText(folder)
            self.changed.emit()

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, value: str) -> None:
        self.edit.setText(value)

    def _sync_tooltip(self, value: str) -> None:
        # A production share path is longer than any field it will fit in.
        self.edit.setToolTip(value or self.edit.placeholderText())


# ---------------------------------------------------------------------------
# Navigation and workflow
# ---------------------------------------------------------------------------

class NavItem(ClickableFrame):
    """A stage in the sidebar: index, name, and a live one-line status."""

    def __init__(self, index: str, name: str, parent=None, glyph: str | None = None):
        super().__init__(parent)
        self.setObjectName("navItem")
        self.glyph = glyph
        layout = QHBoxLayout(self)
        layout.setContentsMargins(9, 6, 9, 6)
        layout.setSpacing(9)

        self.body = QWidget()
        self.body.setObjectName("navItemBody")
        body_layout = QHBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(9)

        # A stage with a glyph shows it in place of its number; the number
        # stays in the tooltip and the Ctrl+N shortcut.
        self.index_label = QLabel("" if glyph else index)
        self.index_label.setObjectName("navIndex")
        self.index_label.setFixedWidth(18 if glyph else 14)
        body_layout.addWidget(
            self.index_label, 0,
            Qt.AlignmentFlag.AlignVCenter if glyph else Qt.AlignmentFlag.AlignTop)

        text_column = QVBoxLayout()
        text_column.setContentsMargins(0, 0, 0, 0)
        text_column.setSpacing(0)
        self.name_label = QLabel(name)
        self.name_label.setObjectName("navName")
        reserve_bold_width(self.name_label)
        self.status_label = QLabel("")
        self.status_label.setObjectName("navStatus")
        text_column.addWidget(self.name_label)
        text_column.addWidget(self.status_label)
        body_layout.addLayout(text_column, 1)

        self.dot = Dot("neutral")
        body_layout.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)

        layout.addWidget(self.body, 1)
        self.set_active(False)

    def set_active(self, active: bool) -> None:
        T.set_prop(self, "active", "true" if active else "false")
        T.set_prop(self.body, "active", "true" if active else "false")
        if self.glyph:
            tone = T.ACCENT_TEXT if active else T.TEXT_MUTED
            self.index_label.setPixmap(T.glyph_pixmap(self.glyph, tone, 18))

    def set_status(self, text: str, tone: str = "neutral") -> None:
        self.status_label.setText(text)
        self.dot.set_tone(tone)


class Segment(ClickableFrame):
    """One step of an in-page workflow."""

    def __init__(self, index: str, name: str, parent=None):
        super().__init__(parent)
        self.setObjectName("segment")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, T.SPACE_2, T.SPACE_5, T.SPACE_2)
        layout.setSpacing(9)

        self.index_label = QLabel(index)
        self.index_label.setObjectName("segmentIndex")
        self.index_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.index_label, 0, Qt.AlignmentFlag.AlignVCenter)

        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.name_label = QLabel(name)
        self.name_label.setObjectName("segmentName")
        reserve_bold_width(self.name_label)
        self.meta_label = QLabel("")
        self.meta_label.setObjectName("segmentMeta")
        column.addWidget(self.name_label)
        column.addWidget(self.meta_label)
        layout.addLayout(column)

        self.set_state("idle")

    def set_state(self, state: str) -> None:
        """``state`` is one of ``idle``, ``done`` or ``active``."""
        T.set_prop(self, "state", state)
        T.set_prop(self.index_label, "state", state)
        T.set_prop(self.name_label, "state", state)

    def set_meta(self, text: str) -> None:
        self.meta_label.setText(text)


class SegmentBar(QFrame):
    """The step switcher that replaces a page's tab bar."""

    selected = pyqtSignal(int)

    def __init__(self, steps: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("segmentBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(T.PAGE_MARGIN, 0, T.PAGE_MARGIN, 0)
        layout.setSpacing(0)

        self.segments: list[Segment] = []
        for position, (index, name) in enumerate(steps):
            segment = Segment(index, name)
            segment.clicked.connect(lambda value=position: self.selected.emit(value))
            layout.addWidget(segment)
            self.segments.append(segment)

        layout.addStretch(1)
        self.trailing = QHBoxLayout()
        self.trailing.setContentsMargins(0, 0, 0, 0)
        self.trailing.setSpacing(T.SPACE_2)
        layout.addLayout(self.trailing)

    def add_trailing(self, widget: QWidget) -> QWidget:
        self.trailing.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return widget

    def set_current(self, current: int, completed=lambda index: False) -> None:
        for index, segment in enumerate(self.segments):
            if index == current:
                segment.set_state("active")
            elif completed(index):
                segment.set_state("done")
            else:
                segment.set_state("idle")

    def set_meta(self, index: int, text: str) -> None:
        if 0 <= index < len(self.segments):
            self.segments[index].set_meta(text)


class GuideBar(QFrame):
    """One line of "here is what this step is for", plus the forward action."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("guideBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(T.PAGE_MARGIN, 7, T.PAGE_MARGIN, 7)
        layout.setSpacing(T.SPACE_3)

        self.text = QLabel("")
        self.text.setObjectName("guideText")
        self.text.setWordWrap(True)
        self.text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.text, 1)

        self.actions = QHBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.setSpacing(T.SPACE_2)
        layout.addLayout(self.actions)

    def add_action(self, widget: QWidget) -> QWidget:
        self.actions.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return widget

    def set_text(self, text: str) -> None:
        self.text.setText(text)
