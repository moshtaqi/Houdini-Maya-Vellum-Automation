"""Design tokens and the single application stylesheet.

Every surface in the product -- the shell, the Maya extraction workspace, and
the Houdini simulation workspace -- is painted from this one module. Widgets
carry an ``objectName`` and, where a widget has states, a dynamic property;
nothing sets its own colours inline. That is what keeps the three workspaces
looking like one tool.

Reading order:
    Palette   -> the raw colour ramps
    Type      -> families and the type scale
    Metrics   -> spacing, radii, control heights
    STYLE     -> the QSS built from all of the above
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication
from PyQt6.QtWidgets import QStyle, QWidget

try:
    import qtawesome as qta
except ImportError:  # optional dependency; Qt's built-in icons are the fallback
    qta = None


ASSETS = Path(__file__).resolve().parent.parent / "assets"
BRAND_FONT_FILE = ASSETS / "fonts" / "Comfortaa-VariableFont_wght.ttf"
ICONS = ASSETS / "icons"


def _icon_url(name: str) -> str:
    """A style-sheet-safe url() for a bundled SVG.

    Qt style sheets want forward slashes on every platform, and the checkmark
    and carets have to come from real assets: once a sub-control is styled,
    Qt stops drawing the native indicator entirely.
    """
    return (ICONS / name).as_posix()


# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
# A near-neutral ramp with a slight cool cast. Chroma is reserved for meaning:
# a surface is never coloured, only state is.

CANVAS = "#0B0D11"       # application background, behind everything
SUNKEN = "#07090C"       # inputs, consoles, table wells -- reads as "into" the page
SURFACE = "#12151B"      # cards and panels
RAISED = "#171B22"       # rows, chips, hover states
OVERLAY = "#1C212A"      # menus, tooltips, popovers

LINE_SUBTLE = "#1E232C"  # hairlines inside a surface
LINE = "#272D37"         # the default card / panel border
LINE_STRONG = "#343B48"  # input borders, dividers that must be seen

TEXT = "#E6E9EF"         # primary
TEXT_DIM = "#A2AAB8"     # secondary / supporting
TEXT_MUTED = "#6E778A"   # captions, placeholder, non-essential
TEXT_FAINT = "#4A5262"   # disabled

# One interactive accent for the whole product. Every primary action, focus
# ring and selection uses it, so "the important control" always looks the same
# regardless of which stage you are on.
ACCENT = "#2F6BD0"
ACCENT_HOVER = "#3B78DD"
ACCENT_PRESS = "#275CB6"
ACCENT_TEXT = "#7FA8EE"  # accent as foreground on a dark surface
ACCENT_RING = "#4A7FD4"  # focus border
ACCENT_DIM = "#16233C"   # tinted fill: selected rows, accent pills

# DCC identity. Used only as a mark -- an eyebrow, a status dot, a 2px rule --
# never as a button fill, so the two stages read as one product.
MAYA = "#8B80D6"
MAYA_DIM = "#211E33"
MAYA_LINE = "#3A3560"

HOUDINI = "#4CB894"
HOUDINI_DIM = "#102C24"
HOUDINI_LINE = "#255848"

# Semantic state.
OK = "#4FC48E"
OK_DIM = "#102C22"
OK_LINE = "#1F5A43"

WARN = "#E0AE55"
WARN_DIM = "#2C2313"
WARN_LINE = "#5C4822"

DANGER = "#EF7C8C"
DANGER_DIM = "#331A20"
DANGER_LINE = "#6A303A"

RUNNING = ACCENT_TEXT
RUNNING_DIM = ACCENT_DIM
RUNNING_LINE = "#2E4A78"

NEUTRAL = "#97A0B0"
NEUTRAL_DIM = "#1A1E26"
NEUTRAL_LINE = "#2C333F"


# ---------------------------------------------------------------------------
# Type
# ---------------------------------------------------------------------------
# A neutral UI grotesque for everything you read, a mono for anything you would
# copy/paste (paths, node names, logs), and the brand face for the wordmark
# alone. Resolved against the system at startup by :func:`apply_fonts`.

UI_STACK = ("Segoe UI Variable Text", "Segoe UI", "Inter", "Arial")
MONO_STACK = ("Cascadia Mono", "Consolas", "Courier New")
BRAND_FALLBACK = "Segoe UI"

UI_FAMILY = UI_STACK[-1]
MONO_FAMILY = MONO_STACK[-1]
BRAND_FAMILY = BRAND_FALLBACK

# Point sizes. Qt style sheets accept "pt", and pt keeps the UI honest across
# the Windows display-scaling settings a workstation is likely to be on.
FS_DISPLAY = "15pt"   # page title -- a tool, not a landing page
FS_METRIC = "18pt"    # the number in a stat tile
FS_SECTION = "10pt"   # panel / section heading
FS_BODY = "9pt"       # default UI text
FS_LABEL = "8.5pt"    # field labels, table headers
FS_SMALL = "8pt"      # captions, hints
FS_EYEBROW = "7.5pt"  # uppercase kicker above a title
FS_MONO = "8.5pt"


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
# A 4px grid. Values are named for their role rather than their size so a
# change here stays coherent everywhere.

SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16
SPACE_5 = 20
SPACE_6 = 24
SPACE_7 = 32

PAGE_MARGIN = 20
CARD_PADDING = 16
SIDEBAR_WIDTH = 232
CONTROL_HEIGHT = 28
SCROLLBAR_WIDTH = 10
ROW_HEIGHT = 30
ROW_HEIGHT_RICH = 34  # rows that hold chips or buttons

RADIUS_CONTROL = 3
RADIUS_CARD = 4
RADIUS_PILL = 3


def apply_fonts(app) -> None:
    """Resolve the type stacks against the system and set the base app font."""
    global UI_FAMILY, MONO_FAMILY, BRAND_FAMILY

    available = set(QFontDatabase.families())

    for family in UI_STACK:
        if family in available:
            UI_FAMILY = family
            break
    for family in MONO_STACK:
        if family in available:
            MONO_FAMILY = family
            break

    # The brand face is bundled, and is deliberately scoped to the wordmark.
    if BRAND_FONT_FILE.is_file():
        font_id = QFontDatabase.addApplicationFont(str(BRAND_FONT_FILE))
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            BRAND_FAMILY = families[0]

    base = QFont(UI_FAMILY)
    base.setPointSizeF(9.0)
    base.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    app.setFont(base)


def tracked_font(
    point_size: float,
    weight: QFont.Weight = QFont.Weight.DemiBold,
    spacing: float = 0.0,
    family: str | None = None,
) -> QFont:
    """A font with real letter-spacing.

    Qt style sheets silently drop ``letter-spacing``, so the uppercase eyebrows
    and the wordmark have to be tracked from Python or they come out cramped.
    """
    font = QFont(family or UI_FAMILY)
    font.setPointSizeF(point_size)
    font.setWeight(weight)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


def mono_font(point_size: float = 8.5, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(MONO_FAMILY)
    font.setPointSizeF(point_size)
    font.setWeight(weight)
    return font


def figure_font(point_size: float, weight: QFont.Weight = QFont.Weight.DemiBold) -> QFont:
    """A font for counters, with tabular figures so ticking numbers don't jitter."""
    font = QFont(UI_FAMILY)
    font.setPointSizeF(point_size)
    font.setWeight(weight)
    try:  # OpenType feature control landed in Qt 6.7
        font.setFeature("tnum", 1)
    except (AttributeError, TypeError):
        pass
    return font


def set_prop(widget: QWidget, name: str, value) -> None:
    """Set a dynamic property and re-run the style engine for that widget.

    Dynamic properties are how a widget's *state* selects a look
    (``[tone="danger"]``, ``[state="done"]``) without any inline colour.
    """
    widget.setProperty(name, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


# The product's own glyphs: 24px stroke icons in assets/icons, drawn with
# ``stroke="currentColor"`` so one file serves every tone. A name without a
# QtAwesome prefix ("play", "simulate") is looked up here first.
ICON_SIZES = (16, 18, 20, 24, 32, 48)
_icon_cache: dict = {}


def glyph_pixmap(name: str, color: str, size: int) -> QPixmap:
    """One product glyph in one colour, rendered crisp for the screen."""
    from PyQt6.QtSvg import QSvgRenderer

    app = QApplication.instance()
    ratio = app.devicePixelRatio() if app is not None else 1.0
    svg = (ICONS / f"{name}.svg").read_text(encoding="utf-8")
    renderer = QSvgRenderer(QByteArray(svg.replace("currentColor", color).encode("utf-8")))
    pixmap = QPixmap(round(size * ratio), round(size * ratio))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, pixmap.width(), pixmap.height()))
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def glyph(name: str, color: str = TEXT_DIM) -> QIcon:
    """A product glyph as an icon, in every size a button may ask for."""
    key = (name, color)
    if key not in _icon_cache:
        result = QIcon()
        for size in ICON_SIZES:
            result.addPixmap(glyph_pixmap(name, color, size))
        _icon_cache[key] = result
    return _icon_cache[key]


def icon(widget: QWidget, name: str, fallback: str, color: str = TEXT_DIM):
    """A product glyph, else a QtAwesome glyph, else Qt's built-in icon."""
    if "." not in name and (ICONS / f"{name}.svg").is_file():
        return glyph(name, color)
    if qta is not None and "." in name:
        return qta.icon(name, color=color)
    return widget.style().standardIcon(getattr(QStyle.StandardPixmap, fallback))


def stylesheet() -> str:
    """Build the application style sheet from the tokens above."""
    return _QSS.format(
        ui=UI_FAMILY,
        mono=MONO_FAMILY,
        canvas=CANVAS,
        sunken=SUNKEN,
        surface=SURFACE,
        raised=RAISED,
        overlay=OVERLAY,
        line_subtle=LINE_SUBTLE,
        line=LINE,
        line_strong=LINE_STRONG,
        text=TEXT,
        text_dim=TEXT_DIM,
        text_muted=TEXT_MUTED,
        text_faint=TEXT_FAINT,
        accent=ACCENT,
        accent_hover=ACCENT_HOVER,
        accent_press=ACCENT_PRESS,
        accent_text=ACCENT_TEXT,
        accent_ring=ACCENT_RING,
        accent_dim=ACCENT_DIM,
        maya=MAYA,
        maya_dim=MAYA_DIM,
        maya_line=MAYA_LINE,
        houdini=HOUDINI,
        houdini_dim=HOUDINI_DIM,
        houdini_line=HOUDINI_LINE,
        ok=OK,
        ok_dim=OK_DIM,
        ok_line=OK_LINE,
        warn=WARN,
        warn_dim=WARN_DIM,
        warn_line=WARN_LINE,
        danger=DANGER,
        danger_dim=DANGER_DIM,
        danger_line=DANGER_LINE,
        running=RUNNING,
        running_dim=RUNNING_DIM,
        running_line=RUNNING_LINE,
        neutral=NEUTRAL,
        neutral_dim=NEUTRAL_DIM,
        neutral_line=NEUTRAL_LINE,
        fs_display=FS_DISPLAY,
        fs_metric=FS_METRIC,
        fs_section=FS_SECTION,
        fs_body=FS_BODY,
        fs_label=FS_LABEL,
        fs_small=FS_SMALL,
        fs_eyebrow=FS_EYEBROW,
        fs_mono=FS_MONO,
        r_control=RADIUS_CONTROL,
        r_card=RADIUS_CARD,
        r_pill=RADIUS_PILL,
        h_control=CONTROL_HEIGHT,
        sidebar=SIDEBAR_WIDTH,
        gap=SPACE_3,
        i_check=_icon_url("check.svg"),
        i_check_muted=_icon_url("check-muted.svg"),
        i_caret_down=_icon_url("caret-down.svg"),
        i_caret_up=_icon_url("caret-up.svg"),
        i_caret_down_sm=_icon_url("caret-down-sm.svg"),
        i_caret_up_sm=_icon_url("caret-up-sm.svg"),
    )


_QSS = """
/* ===================================================================
   Base
   =================================================================== */
* {{
    font-family: "{ui}";
    font-size: {fs_body};
    outline: 0;
}}
QWidget {{
    background: transparent;
    color: {text};
}}
QMainWindow, QWidget#appShell, QStackedWidget#pages > QWidget {{
    background: {canvas};
}}
QLabel {{ background: transparent; }}
QDialog {{ background: {canvas}; }}

/* ===================================================================
   Typography roles
   =================================================================== */
QLabel#eyebrow {{
    color: {text_muted};
    font-size: {fs_eyebrow};
    font-weight: 700;
}}
QLabel#eyebrow[tone="maya"]    {{ color: {maya}; }}
QLabel#eyebrow[tone="houdini"] {{ color: {houdini}; }}

QLabel#pageTitle {{
    color: {text};
    font-size: {fs_display};
    font-weight: 600;
}}
QLabel#pageSubtitle {{
    color: {text_muted};
    font-size: {fs_small};
}}
QLabel#sectionTitle {{
    color: {text};
    font-size: {fs_section};
    font-weight: 600;
}}
QLabel#fieldLabel {{
    color: {text_dim};
    font-size: {fs_label};
    font-weight: 500;
}}
QLabel#muted, QLabel#hint {{
    color: {text_muted};
    font-size: {fs_small};
}}
QLabel#bodyText {{
    color: {text_dim};
}}
QLabel#codeBlock {{
    background: {sunken};
    border: 1px solid {line_subtle};
    border-radius: {r_control}px;
    color: {text_dim};
    font-family: "{mono}";
    font-size: {fs_mono};
    padding: 9px 10px;
}}
QLabel#monoValue {{
    color: {text_dim};
    font-family: "{mono}";
    font-size: {fs_mono};
}}

/* ===================================================================
   Sidebar -- the product's only navigation
   =================================================================== */
QFrame#sidebar {{
    background: {surface};
    border-right: 1px solid {line};
    max-width: {sidebar}px;
    min-width: {sidebar}px;
}}
QFrame#brandBlock {{
    background: transparent;
    border-bottom: 1px solid {line_subtle};
}}
QLabel#brandMark {{ color: {text}; }}
QLabel#brandSub  {{ color: {text_muted}; font-size: {fs_eyebrow}; font-weight: 600; }}

QLabel#navGroupLabel {{
    color: {text_faint};
    font-size: {fs_eyebrow};
    font-weight: 700;
    padding: 0 4px;
}}

/* A stage entry: index, name, and a live status line. */
QFrame#navItem {{
    background: transparent;
    border: 1px solid transparent;
    border-left: 2px solid transparent;
    border-radius: {r_control}px;
}}
QFrame#navItem:hover {{ background: {raised}; }}
QFrame#navItem[active="true"] {{
    background: {raised};
    border-left-color: {accent};
}}
QLabel#navIndex {{
    color: {text_faint};
    font-family: "{mono}";
    font-size: {fs_mono};
    font-weight: 600;
}}
QLabel#navName {{
    color: {text_dim};
    font-size: {fs_body};
    font-weight: 500;
}}
QLabel#navStatus {{
    color: {text_faint};
    font-size: {fs_small};
}}
QWidget#navItemBody[active="true"] QLabel#navIndex  {{ color: {accent_text}; }}
QWidget#navItemBody[active="true"] QLabel#navName   {{ color: {text}; font-weight: 600; }}
QWidget#navItemBody[active="true"] QLabel#navStatus {{ color: {text_muted}; }}

/* Runtime block pinned to the bottom of the sidebar. */
QFrame#runtimeBlock {{
    background: transparent;
    border: 0;
    border-top: 1px solid {line_subtle};
}}
QLabel#runtimeName {{ color: {text_dim}; font-size: {fs_small}; }}
QLabel#runtimeValue {{
    color: {text_muted};
    font-family: "{mono}";
    font-size: 7.5pt;
}}

/* ===================================================================
   Page frame
   =================================================================== */
QFrame#pageHeader {{
    background: {surface};
    border-bottom: 1px solid {line};
}}
QFrame#activityBar {{
    background: {surface};
    border-top: 1px solid {line};
}}
QFrame#statBar {{
    background: {canvas};
    border-bottom: 1px solid {line};
}}
QFrame#statTile {{
    background: transparent;
    border: 0;
    border-left: 1px solid {line_subtle};
}}
QFrame#statTile[first="true"] {{ border-left: 0; }}
QLabel#statValue {{
    color: {text};
    font-size: {fs_metric};
    font-weight: 600;
}}
QLabel#statValue[tone="ok"]      {{ color: {ok}; }}
QLabel#statValue[tone="warn"]    {{ color: {warn}; }}
QLabel#statValue[tone="danger"]  {{ color: {danger}; }}
QLabel#statValue[tone="maya"]    {{ color: {maya}; }}
QLabel#statValue[tone="houdini"] {{ color: {houdini}; }}
QLabel#statLabel {{
    color: {text_muted};
    font-size: {fs_small};
}}
QLabel#statDelta {{
    color: {text_faint};
    font-size: {fs_small};
}}

/* ===================================================================
   Surfaces
   =================================================================== */
QFrame#card, QFrame#pane {{
    background: {surface};
    border: 1px solid {line};
    border-radius: {r_card}px;
}}
QFrame#cardHeader {{
    background: transparent;
    border-bottom: 1px solid {line_subtle};
}}
QFrame#inset {{
    background: {canvas};
    border: 1px solid {line_subtle};
    border-radius: {r_control}px;
}}
QFrame#hRule {{
    background: {line_subtle};
    max-height: 1px;
    min-height: 1px;
    border: 0;
}}
QFrame#vRule {{
    background: {line_subtle};
    max-width: 1px;
    min-width: 1px;
    border: 0;
}}

/* A row that names a thing and reports its state. */
QFrame#dataRow {{
    background: {canvas};
    border: 1px solid {line_subtle};
    border-radius: {r_control}px;
}}
QFrame#dataRow:hover {{ border-color: {line_strong}; }}

/* ===================================================================
   Status pills and dots
   =================================================================== */
QLabel#pill {{
    border-radius: {r_pill}px;
    padding: 3px 9px;
    font-size: {fs_small};
    font-weight: 600;
}}
QLabel#pill[tone="neutral"] {{ background: {neutral_dim}; color: {neutral}; }}
QLabel#pill[tone="ok"]      {{ background: {ok_dim};      color: {ok};      }}
QLabel#pill[tone="warn"]    {{ background: {warn_dim};    color: {warn};    }}
QLabel#pill[tone="danger"]  {{ background: {danger_dim};  color: {danger};  }}
QLabel#pill[tone="running"] {{ background: {running_dim}; color: {running}; }}
QLabel#pill[tone="maya"]    {{ background: {maya_dim};    color: {maya};    }}
QLabel#pill[tone="houdini"] {{ background: {houdini_dim}; color: {houdini}; }}

/* Square-ish tag for in-table status, so it does not compete with pills. */
QLabel#tag {{
    border-radius: {r_control}px;
    padding: 2px 8px;
    font-size: {fs_small};
    font-weight: 600;
}}
QLabel#tag[tone="neutral"] {{ background: {neutral_dim}; color: {neutral}; }}
QLabel#tag[tone="ok"]      {{ background: {ok_dim};      color: {ok};      }}
QLabel#tag[tone="warn"]    {{ background: {warn_dim};    color: {warn};    }}
QLabel#tag[tone="danger"]  {{ background: {danger_dim};  color: {danger};  }}
QLabel#tag[tone="running"] {{ background: {running_dim}; color: {running}; }}

QLabel#dot {{
    min-width: 6px; max-width: 6px;
    min-height: 6px; max-height: 6px;
    border-radius: 3px;
    background: {text_faint};
}}
QLabel#dot[tone="ok"]      {{ background: {ok}; }}
QLabel#dot[tone="warn"]    {{ background: {warn}; }}
QLabel#dot[tone="danger"]  {{ background: {danger}; }}
QLabel#dot[tone="running"] {{ background: {running}; }}
QLabel#dot[tone="maya"]    {{ background: {maya}; }}
QLabel#dot[tone="houdini"] {{ background: {houdini}; }}

/* Character assignment chip in the shot queue. The remove control lives
   inside the chip's outline so it is unambiguous which chip it drops. */
QFrame#chip {{
    background: {raised};
    border: 1px solid {line_strong};
    border-radius: {r_control}px;
}}
QFrame#chip:hover {{ border-color: #454E5E; }}
QFrame#chip[tone="unset"] {{
    background: transparent;
    border: 1px dashed {line_strong};
}}
QLabel#chipLabel {{
    background: transparent;
    color: {text_dim};
    font-size: {fs_small};
    font-weight: 500;
}}
QFrame#chip[tone="unset"] QLabel#chipLabel {{
    color: {text_faint};
    font-style: italic;
}}

/* ===================================================================
   Buttons
   =================================================================== */
QPushButton {{
    background: {raised};
    border: 1px solid {line_strong};
    border-radius: {r_control}px;
    color: {text_dim};
    font-size: {fs_body};
    font-weight: 500;
    min-height: {h_control}px;
    padding: 0 12px;
}}
QPushButton:hover  {{ background: {overlay}; border-color: #414957; color: {text}; }}
QPushButton:pressed {{ background: {raised}; }}
QPushButton:disabled {{
    background: {surface};
    border-color: {line};
    color: {text_faint};
}}

QPushButton#primary {{
    background: {accent};
    border: 1px solid {accent};
    color: #FFFFFF;
    font-weight: 600;
}}
QPushButton#primary:hover   {{ background: {accent_hover}; border-color: {accent_hover}; }}
QPushButton#primary:pressed {{ background: {accent_press}; border-color: {accent_press}; }}
QPushButton#primary:disabled {{
    background: {surface};
    border-color: {line};
    color: {text_faint};
}}

QPushButton#danger {{
    background: transparent;
    border: 1px solid {danger_line};
    color: {danger};
}}
QPushButton#danger:hover {{ background: {danger_dim}; }}
QPushButton#danger:disabled {{
    background: transparent;
    border-color: {line};
    color: {text_faint};
}}

/* A destructive action that should not shout until you reach for it. */
QPushButton#quietDanger {{
    background: transparent;
    border: 1px solid {line_strong};
    color: {text_muted};
}}
QPushButton#quietDanger:hover {{
    background: {danger_dim};
    border-color: {danger_line};
    color: {danger};
}}
QPushButton#quietDanger:disabled {{
    background: transparent;
    border-color: {line};
    color: {text_faint};
}}

QPushButton#ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: {text_muted};
    padding: 0 8px;
}}
QPushButton#ghost:hover {{ background: {raised}; color: {text}; }}

QPushButton#link {{
    background: transparent;
    border: 0;
    color: {accent_text};
    font-weight: 600;
    min-height: 20px;
    padding: 0 2px;
    text-align: left;
}}
QPushButton#link:hover {{ color: #A6C4F5; }}
QPushButton#link:disabled {{ color: {text_faint}; }}

QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {r_control}px;
    color: {text_muted};
    padding: 5px;
}}
QToolButton:hover {{ background: {raised}; color: {text}; }}
QToolButton#browse {{
    background: {raised};
    border: 1px solid {line_strong};
    min-height: {h_control}px;
    max-height: {h_control}px;
    min-width: {h_control}px;
    max-width: {h_control}px;
}}
QToolButton#browse:hover {{ background: {overlay}; }}

/* Add / remove a character on a queue row. */
QPushButton#characterAddButton, QPushButton#characterRemoveButton {{
    min-width: 18px; max-width: 18px;
    min-height: 18px; max-height: 18px;
    border-radius: {r_control}px;
    padding: 0;
}}
QPushButton#characterAddButton {{
    background: transparent;
    border: 1px dashed {line_strong};
    color: {text_muted};
}}
QPushButton#characterAddButton:hover {{
    background: {accent_dim};
    border: 1px solid {accent_ring};
    color: {accent_text};
}}
QPushButton#characterRemoveButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    color: {text_faint};
    min-width: 14px; max-width: 14px;
    min-height: 14px; max-height: 14px;
}}
QPushButton#characterRemoveButton:hover {{
    background: {danger_dim};
    border-color: {danger_line};
    color: {danger};
}}
QPushButton#characterRemoveButton:disabled {{
    background: transparent;
    border-color: transparent;
    color: {text_faint};
}}

/* ===================================================================
   Segmented control -- the in-page step switcher
   =================================================================== */
QFrame#segmentBar {{
    background: {canvas};
    border-bottom: 1px solid {line};
}}
QFrame#segment {{
    background: transparent;
    border: 0;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    min-height: 46px;
}}
QFrame#segment[state="active"] {{ border-bottom-color: {accent}; }}
QLabel#segmentIndex {{
    background: {raised};
    border: 1px solid {line_strong};
    border-radius: 9px;
    color: {text_muted};
    font-family: "{mono}";
    font-size: 7.5pt;
    font-weight: 700;
    min-width: 18px; max-width: 18px;
    min-height: 18px; max-height: 18px;
}}
QLabel#segmentIndex[state="active"] {{
    background: {accent};
    border-color: {accent};
    color: #FFFFFF;
}}
QLabel#segmentIndex[state="done"] {{
    background: {ok_dim};
    border-color: {ok_line};
    color: {ok};
}}
QLabel#segmentName {{ color: {text_muted}; font-size: {fs_body}; font-weight: 500; }}
QLabel#segmentName[state="active"] {{ color: {text}; font-weight: 600; }}
QLabel#segmentName[state="done"] {{ color: {text_dim}; }}
QLabel#segmentMeta {{ color: {text_faint}; font-size: {fs_small}; }}
QFrame#segment:hover QLabel#segmentName {{ color: {text_dim}; }}

/* The one-line "what to do next" strip under the segments. */
QFrame#guideBar {{
    background: {surface};
    border-bottom: 1px solid {line};
}}
QLabel#guideText {{ color: {text_dim}; font-size: {fs_small}; }}

/* ===================================================================
   Inputs
   =================================================================== */
QLineEdit, QSpinBox, QComboBox, QTextEdit, QPlainTextEdit, QListWidget, QAbstractSpinBox {{
    background: {sunken};
    border: 1px solid {line_strong};
    border-radius: {r_control}px;
    color: {text};
    padding: 4px 8px;
    selection-background-color: {accent};
    selection-color: #FFFFFF;
}}
QLineEdit, QSpinBox, QComboBox, QAbstractSpinBox {{
    min-height: {h_control}px;
    max-height: {h_control}px;
}}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover {{ border-color: #414957; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus,
QTextEdit:focus, QPlainTextEdit:focus, QListWidget:focus {{
    border-color: {accent_ring};
}}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {{
    background: {surface};
    border-color: {line};
    color: {text_faint};
}}
QLineEdit[role="path"] {{
    font-family: "{mono}";
    font-size: {fs_mono};
}}

QComboBox::drop-down {{
    border: 0;
    width: 20px;
}}
QComboBox::down-arrow {{
    image: url("{i_caret_down}");
    width: 10px;
    height: 10px;
    margin-right: 6px;
}}
QComboBox QAbstractItemView {{
    background: {overlay};
    border: 1px solid {line_strong};
    border-radius: {r_control}px;
    color: {text};
    padding: 4px;
    selection-background-color: {accent_dim};
    selection-color: {text};
    outline: 0;
}}

QSpinBox::up-button, QSpinBox::down-button {{
    background: transparent;
    border: 0;
    subcontrol-origin: border;
    width: 16px;
}}
QSpinBox::up-button {{ subcontrol-position: top right; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {raised}; }}
QSpinBox::up-arrow {{
    image: url("{i_caret_up_sm}");
    width: 8px;
    height: 8px;
}}
QSpinBox::down-arrow {{
    image: url("{i_caret_down_sm}");
    width: 8px;
    height: 8px;
}}
QSpinBox::up-arrow:disabled, QSpinBox::down-arrow:disabled {{ image: none; }}

QTextEdit#console, QPlainTextEdit#console {{
    background: {sunken};
    border: 1px solid {line_subtle};
    color: {text_dim};
    font-family: "{mono}";
    font-size: {fs_mono};
    padding: 8px 10px;
}}

QCheckBox {{
    color: {text_dim};
    font-size: {fs_body};
    spacing: 8px;
    padding: 3px 0;
}}
QCheckBox:disabled {{ color: {text_faint}; }}
QCheckBox::indicator {{
    width: 14px; height: 14px;
    background: {sunken};
    border: 1px solid {line_strong};
    border-radius: 3px;
}}
QCheckBox::indicator:hover {{ border-color: {accent_ring}; }}
QCheckBox::indicator:checked {{
    background: {accent};
    border-color: {accent};
    image: url("{i_check}");
}}
QCheckBox::indicator:disabled {{ background: {surface}; border-color: {line}; }}
QCheckBox::indicator:checked:disabled {{
    background: {surface};
    border-color: {line};
    image: url("{i_check_muted}");
}}

/* ===================================================================
   Group boxes -- section containers inside a scrolling settings page
   =================================================================== */
QGroupBox {{
    background: {surface};
    border: 1px solid {line};
    border-radius: {r_card}px;
    color: {text};
    font-size: {fs_section};
    font-weight: 600;
    margin-top: 0;
    padding: 30px 0 0 0;
}}
/* The title sits inside the box, like a Card header -- not cut into the
   border, and with no extra margin pushing boxes further apart than cards. */
QGroupBox::title {{
    subcontrol-origin: padding;
    subcontrol-position: top left;
    left: 16px;
    top: 11px;
    padding: 0;
    color: {text};
}}

/* ===================================================================
   Tables
   =================================================================== */
QTableWidget, QTableView {{
    background: {sunken};
    alternate-background-color: {sunken};
    border: 1px solid {line_subtle};
    border-radius: {r_control}px;
    gridline-color: transparent;
    color: {text_dim};
    padding: 0;
    selection-background-color: {accent_dim};
    selection-color: {text};
}}
QFrame#card QTableWidget, QFrame#card QTableView,
QFrame#pane QTableWidget, QFrame#pane QTableView,
QFrame#card QTextEdit#console, QFrame#card QPlainTextEdit#console {{
    border: 0;
    border-radius: 0;
}}
QTableWidget::item, QTableView::item {{
    border: 0;
    border-bottom: 1px solid {line_subtle};
    padding: 4px 10px;
}}
QTableWidget::item:selected, QTableView::item:selected {{
    background: {accent_dim};
    color: {text};
}}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: {surface};
    color: {text_muted};
    border: 0;
    border-bottom: 1px solid {line_strong};
    border-right: 1px solid {line_subtle};
    font-size: {fs_small};
    font-weight: 600;
    padding: 6px 10px;
    text-align: left;
}}
QHeaderView::section:last {{ border-right: 0; }}
QHeaderView::section:hover {{ color: {text_dim}; }}
QTableCornerButton::section {{
    background: {surface};
    border: 0;
    border-bottom: 1px solid {line_strong};
}}

QListWidget::item {{
    border-radius: 3px;
    padding: 4px 7px;
}}
QListWidget::item:selected {{ background: {accent_dim}; color: {text}; }}
QListWidget::item:hover:!selected {{ background: {raised}; }}
QListWidget[role="mono"] {{
    font-family: "{mono}";
    font-size: {fs_mono};
}}

/* Placeholder shown over an empty table or panel. */
QLabel#emptyTitle {{ color: {text_dim}; font-size: {fs_body}; font-weight: 600; }}
QLabel#emptyBody  {{ color: {text_faint}; font-size: {fs_small}; }}

/* ===================================================================
   Tabs (Houdini inspector)
   =================================================================== */
QTabWidget::pane {{
    background: transparent;
    border: 0;
    border-top: 1px solid {line};
}}
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background: transparent;
    border: 0;
    border-bottom: 2px solid transparent;
    color: {text_muted};
    font-size: {fs_label};
    font-weight: 500;
    margin-right: 4px;
    padding: 8px 10px;
}}
QTabBar::tab:hover {{ color: {text_dim}; }}
QTabBar::tab:selected {{
    color: {text};
    font-weight: 600;
    border-bottom-color: {accent};
}}

/* ===================================================================
   Progress
   =================================================================== */
QProgressBar {{
    background: {sunken};
    border: 1px solid {line_subtle};
    border-radius: 3px;
    color: transparent;
    max-height: 6px;
    min-height: 6px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: {accent};
    border-radius: 2px;
}}
QProgressBar[tone="ok"]::chunk     {{ background: {ok}; }}
QProgressBar[tone="danger"]::chunk {{ background: {danger}; }}

/* ===================================================================
   Chrome
   =================================================================== */
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: {gap}px; }}
QSplitter::handle:vertical {{ height: {gap}px; }}
QSplitter::handle:hover {{ background: {accent_dim}; }}

QScrollArea {{ background: transparent; border: 0; }}

QScrollBar:vertical {{
    background: transparent;
    border: 0;
    margin: 0;
    width: 10px;
}}
QScrollBar::handle:vertical {{
    background: #2E3542;
    border-radius: 3px;
    margin: 2px 3px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: #3D4657; }}
QScrollBar:horizontal {{
    background: transparent;
    border: 0;
    height: 10px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: #2E3542;
    border-radius: 3px;
    margin: 3px 2px;
    min-width: 30px;
}}
QScrollBar::handle:horizontal:hover {{ background: #3D4657; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QMenu {{
    background: {overlay};
    border: 1px solid {line_strong};
    border-radius: {r_card}px;
    padding: 5px;
}}
QMenu::item {{
    border-radius: 3px;
    color: {text_dim};
    padding: 6px 28px 6px 10px;
}}
QMenu::item:selected {{ background: {raised}; color: {text}; }}
QMenu::separator {{
    background: {line};
    height: 1px;
    margin: 5px 6px;
}}

QToolTip {{
    background: {overlay};
    border: 1px solid {line_strong};
    border-radius: {r_control}px;
    color: {text};
    font-size: {fs_small};
    padding: 5px 7px;
}}

QDialogButtonBox QPushButton {{ min-width: 76px; }}
QMessageBox {{ background: {surface}; }}
QMessageBox QLabel {{ color: {text_dim}; }}
"""
