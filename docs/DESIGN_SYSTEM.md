# Design System

Every surface in the product is painted from `ui/theme.py` and assembled from
`ui/widgets.py`. Nothing else sets a colour, a font, or a spacing value.

## The rule

A widget declares **what it is** with `setObjectName`, and **what state it is
in** with a dynamic property. The style sheet decides how that looks.

```python
tag = Tag("Matched", "ok")          # objectName "tag", property tone="ok"
T.set_prop(chip, "tone", "unset")   # re-polishes the widget after the change
```

Never call `setStyleSheet` on a widget. If a look cannot be expressed with an
object name plus a property, add a rule to `ui/theme.py` instead — that is the
only place a colour is allowed to appear.

## Tokens

`ui/theme.py` is ordered palette → type → metrics → QSS.

| Group | What it covers |
| --- | --- |
| `CANVAS` / `SUNKEN` / `SURFACE` / `RAISED` / `OVERLAY` | The five depths. Surfaces are never coloured. |
| `LINE_SUBTLE` / `LINE` / `LINE_STRONG` | Hairlines, card borders, input borders. |
| `TEXT` / `TEXT_DIM` / `TEXT_MUTED` / `TEXT_FAINT` | The four text weights. |
| `ACCENT*` | The single interactive colour: primary actions, focus, selection. |
| `MAYA*` / `HOUDINI*` | DCC identity. Marks only — an eyebrow, a dot, a rule. Never a button fill. |
| `OK` / `WARN` / `DANGER` / `RUNNING` / `NEUTRAL` | State, each with a `_DIM` fill and a `_LINE` border. |
| `SPACE_1..7`, `PAGE_MARGIN`, `CARD_PADDING`, `ROW_HEIGHT*` | A 4px grid. |

Two rules keep this coherent:

- **Chroma means something.** A coloured thing is reporting state. If a
  surface is coloured for decoration, the signal is gone.
- **One accent.** Start Export and Start Simulation are the same blue, so
  "the button that does the thing" is recognisable on any screen.

## Type

Three faces, each with a job:

- **UI** — `Segoe UI Variable Text`, falling back through `Segoe UI` → `Inter`
  → `Arial`. Everything you read.
- **Mono** — `Cascadia Mono` → `Consolas`. Anything you would copy: paths,
  Maya node names, Houdini node paths, filenames, logs, worker ids.
- **Brand** — bundled Comfortaa, scoped to the sidebar wordmark and nowhere
  else.

Counters use `T.figure_font()`, which requests tabular figures so a number
does not shift as it ticks up. Uppercase eyebrows use `T.tracked_font()`:
Qt style sheets silently drop `letter-spacing`, so tracking has to come from
Python.

## Components

`ui/widgets.py` holds the pieces every page is built from.

| Component | Use it for |
| --- | --- |
| `PageHeader` | Kicker, title, subtitle, and right-aligned actions. Every page. |
| `StatBar` / `StatTile` | The counter strip directly under the header. |
| `Card` | A titled panel with a header row and a `body` layout. |
| `DataRow` | A named row that reports a value and a state. |
| `Pill` / `Tag` / `Dot` | State, at three sizes: header, table cell, indicator. |
| `PathField` | A labelled folder path, mono, with browse and a full-path tooltip. |
| `NavItem` | A sidebar stage: index, name, live status. |
| `SegmentBar` / `Segment` | An in-page workflow step switcher. |
| `GuideBar` | One line of "what this step is for" plus the forward action. |
| `EmptyState` | What an empty table says instead of showing a void. |

Helpers worth knowing:

- `configure_table(table, row_height)` — the table conventions in one call:
  left-aligned headers, no grid, whole-row selection.
- `fixed_column(table, index, width)` — required for any column holding a cell
  **widget**; `ResizeToContents` measures items only and will clip a tag.
- `attach_empty_state(table, title, body)` — an overlay that shows and hides
  itself with the row count.
- `status_cell(text, tone)` — a `Tag` padded onto a row's baseline. The tag
  stays reachable as `holder.tag`, so a row's state is read from the property
  rather than parsed out of its label.
- `log_color(line)` / `log_html(text)` — severity tinting for process output.

## Icons

Everything comes from `assets/icons/*.svg`:

- **Product glyphs** -- the four stage icons (`overview`, `extract`,
  `simulate`, `review`) and the action set (`play`, `stop`, `refresh`,
  `folder-open`, `terminal`, `chevron-up`/`-down`, `camera`, `template`,
  `check-circle`, `warning`, `settings`). One drawing grammar: 24 px grid,
  2 px padding, 1.75 stroke, round caps and joins, corner radius 2, no fills
  but small accent dots, `stroke="currentColor"`.
- Use them through `T.icon(widget, "play", fallback, colour)`, or
  `T.glyph(name, colour)` / `T.glyph_pixmap(name, colour, size)` where there
  is no widget. The colour is a theme token, never a literal: the SVG is
  recoloured at render time, so one file serves every tone, and it is
  rendered at the screen's pixel ratio so it stays crisp on high-DPI.
- A name with a QtAwesome prefix (`fa6s.*`) still resolves through
  QtAwesome, and the fallback is a Qt standard icon, so nothing crashes on a
  missing glyph -- but add a product glyph rather than reaching for one.
- **Sub-control assets** -- the checkbox tick and the combo/spin carets --
  are referenced by the style sheet. Once a sub-control is styled, Qt stops
  drawing the native indicator, so these have to come from real files.

A new glyph should be drawn to the grammar above and checked next to the
others at 16-20 px on `SURFACE` before it is used.

## Layout

- Page margin 20, card padding 16, section gap 12–16.
- Control height 28. Table rows 30, or 34 when the row holds chips or buttons.
- Radii: 3 for controls, pills and tags; 4 for cards. Tight radii read as
  technical; large ones read as consumer. Status pills and tags are a tinted
  fill with no outline.
- One gap between panels everywhere (`SPACE_3`, which splitter gutters use
  too), and `PAGE_MARGIN` around every page body.
- Never nest a border just inside another: a table or console that fills a
  card takes the card's border as its own. Group box titles sit inside the
  box, not cut into its border.
- Two columns beat one long stack on any settings screen. A TD should be able
  to see the whole configuration without scrolling on a 1080p display.

## Adding a screen

1. `PageHeader` at the top, primary action right.
2. `StatBar` under it, four counters at most.
3. Body at `PAGE_MARGIN`, built from `Card`s.
4. Every table through `configure_table` and `attach_empty_state`.
5. No `setStyleSheet` anywhere.
