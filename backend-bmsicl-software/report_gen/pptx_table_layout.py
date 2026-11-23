"""Measured layout for full-table slides: font size, column widths, column parts and row pages.

Pure calculation, no python-pptx. Widths come from the table font's advance widths, kept with
the table area and spacing in a ``TableProfile`` (Calibri by default). PowerPoint does the final
wrapping, so every estimate carries a small safety margin.

Original cell text is never shortened, rewritten or repeated: a row too tall for one slide is
cut only between grapheme clusters at a line start, and its pieces join back to the exact
original. Continuation markers and repeated project names are identifiers, kept apart from
content (``RowPiece.identifiers`` / ``Page.caption``).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

import regex

# Table area on the 13.333" x 7.5" slide, in inches.
TABLE_LEFT = 0.35
TABLE_TOP = 1.1
TABLE_WIDTH = 12.6
TABLE_BOTTOM = 7.15
CELL_MARGIN_X = 0.08
CELL_MARGIN_Y = 0.05
MIN_FONT_SIZE = 12
MIN_COLUMN_WIDTH = 0.4
# Words longer than this (about 38 letters, e.g. text without spaces) are broken between
# grapheme clusters anyway, as PowerPoint does, so they don't widen a column's minimum.
LONG_WORD_EM = 18.0
# A column is comfortable when its typical long value (90th percentile) needs this many lines,
# up to COMFORT_MAX_WIDTH: wider text simply wraps into a taller row, so one long remark never
# forces a column split. Spare width still goes to long text afterwards.
COMFORT_LINES = 3
COMFORT_PERCENTILE = 0.9
COMFORT_MAX_WIDTH = 3.0
MAX_COLUMN_SHARE = 0.45
WIDTH_SAFETY = 1.06
LINE_HEIGHT = 1.22  # Calibri single spacing, in em
TALL_LINE_HEIGHT = 1.5  # text set in a fallback font (Hindi, emoji, CJK)
ROW_PADDING = 0.03  # extra inches per row on top of the cell margins
CAPTION_GAP = 0.04
# A continuation caption must leave room for at least this many lines of content.
MIN_CONTINUED_LINES = 3
BLANK_VALUES = ("", "—")
CONTINUED = "(contd.)"

# Calibri advance widths in 1/1000 em for ASCII 32-126 (Carlito is metric-compatible).
_ASCII_REGULAR = (
    226, 326, 401, 498, 507, 715, 682, 221, 303, 303, 498, 498, 250, 306, 252, 386, 507, 507,
    507, 507, 507, 507, 507, 507, 507, 507, 268, 268, 498, 498, 498, 463, 894, 579, 544, 533,
    615, 488, 459, 631, 623, 252, 319, 520, 420, 855, 646, 662, 517, 673, 543, 459, 487, 642,
    567, 890, 519, 487, 468, 307, 386, 307, 498, 498, 291, 479, 525, 423, 525, 498, 305, 471,
    525, 230, 239, 455, 230, 799, 525, 527, 525, 525, 349, 391, 335, 525, 452, 715, 433, 453,
    395, 314, 460, 314, 498,
)
_ASCII_BOLD = (
    226, 326, 438, 498, 507, 729, 705, 233, 312, 312, 498, 498, 258, 306, 267, 430, 507, 507,
    507, 507, 507, 507, 507, 507, 507, 507, 276, 276, 498, 498, 498, 463, 898, 606, 561, 529,
    630, 488, 459, 637, 631, 267, 331, 547, 423, 874, 659, 676, 532, 686, 563, 473, 495, 653,
    591, 906, 551, 520, 478, 325, 430, 325, 498, 498, 300, 494, 537, 418, 537, 503, 316, 474,
    537, 246, 255, 480, 246, 813, 537, 538, 537, 537, 355, 399, 347, 537, 473, 745, 459, 474,
    397, 344, 475, 344, 498,
)
# (regular, bold) for common non-ASCII characters in the register.
_EXTRA_WIDTHS = {
    " ": (226, 226), "–": (498, 498), "—": (905, 905), "‘": (250, 258), "’": (250, 258),
    "“": (418, 435), "”": (418, 435), "•": (498, 498), "…": (690, 711), "₹": (507, 507),
    "°": (339, 342), "×": (498, 498), "÷": (498, 498), "±": (498, 498), "≤": (498, 498),
    "≥": (498, 498), "€": (507, 507), "£": (507, 507), "©": (834, 834), "®": (507, 507),
    "™": (705, 720), "½": (671, 691), "¼": (636, 658), "¾": (675, 702),
}
# Per spacing letter in a fallback font; measured against Nirmala UI for Hindi this
# overestimates by ~17% overall and is never more than 4% short on a word.
_FALLBACK_EM = 0.65
_WIDE_EM = 1.0
_EMOJI_EM = 1.4
_TAB_EM = 4 * 0.226
_NEWLINES = ("\n", "\r\n", "\r", "\v", " ", " ")
_CLUSTER = regex.compile(r"\X")


@dataclass(frozen=True, eq=False)
class TableProfile:
    """Table area, spacing and font metrics of one table design.

    Compared and hashed by identity: a profile is part of the cached measurements' keys, so
    hashing must not walk the width tables, and each design keeps its own cache entries.
    """

    table_top: float
    table_width: float
    table_bottom: float
    cell_margin_x: float
    cell_margin_y: float
    row_padding: float
    caption_gap: float
    min_column_width: float
    width_safety: float
    line_height: float
    tall_line_height: float
    tab_em: float
    ascii_regular: tuple  # 1/1000 em for ASCII 32-126
    ascii_bold: tuple
    extra_widths: dict  # (regular, bold) for common non-ASCII characters
    header_delta: int  # header font size relative to the body size
    blank_values: tuple
    even_columns: bool = False  # share spare width evenly, so long text wraps instead of widening


CALIBRI_PROFILE = TableProfile(
    table_top=TABLE_TOP,
    table_width=TABLE_WIDTH,
    table_bottom=TABLE_BOTTOM,
    cell_margin_x=CELL_MARGIN_X,
    cell_margin_y=CELL_MARGIN_Y,
    row_padding=ROW_PADDING,
    caption_gap=CAPTION_GAP,
    min_column_width=MIN_COLUMN_WIDTH,
    width_safety=WIDTH_SAFETY,
    line_height=LINE_HEIGHT,
    tall_line_height=TALL_LINE_HEIGHT,
    tab_em=_TAB_EM,
    ascii_regular=_ASCII_REGULAR,
    ascii_bold=_ASCII_BOLD,
    extra_widths=_EXTRA_WIDTHS,
    header_delta=-1,
    blank_values=BLANK_VALUES,
)


def is_blank(value, profile=CALIBRI_PROFILE):
    return str(value or "").strip() in profile.blank_values


def header_size(size, profile=CALIBRI_PROFILE):
    return max(int(size) + profile.header_delta, MIN_FONT_SIZE)


def _char_width(ch, bold, profile=CALIBRI_PROFILE):
    """(em, tall) for one code point."""
    code = ord(ch)
    if 32 <= code <= 126:
        return (profile.ascii_bold if bold else profile.ascii_regular)[code - 32] / 1000, False
    pair = profile.extra_widths.get(ch)
    if pair:
        return pair[1 if bold else 0] / 1000, False
    if ch == "\t":
        return profile.tab_em, False
    category = unicodedata.category(ch)
    if category in ("Mn", "Me", "Cf", "Cc"):
        return 0.0, False
    base = unicodedata.normalize("NFD", ch)[0]
    if base != ch and 32 <= ord(base) <= 126:
        return _char_width(base, bold, profile)[0], False
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return _WIDE_EM, True
    return _FALLBACK_EM, True


@lru_cache(maxsize=8192)
def _cluster_width(cluster, bold, profile=CALIBRI_PROFILE):
    """(em, tall) for one grapheme cluster; an emoji sequence counts as one glyph."""
    if any(
        ch in "️⃣" or (ord(ch) >= 0x1F000 and unicodedata.category(ch) == "So")
        for ch in cluster
    ):
        return _EMOJI_EM, True
    em, tall = 0.0, False
    for ch in cluster:
        width, wide = _char_width(ch, bold, profile)
        em += width
        tall = tall or wide
    return em, tall


@lru_cache(maxsize=4096)
def _tokens(text, bold, profile=CALIBRI_PROFILE):
    """Grapheme clusters of ``text`` as (offset, length, kind, em, tall).

    ``kind`` is word, space or newline; "\\r\\n" is a single cluster, so it is never cut.
    """
    out = []
    for match in _CLUSTER.finditer(text):
        cluster = match.group()
        if cluster in _NEWLINES:
            kind = "newline"
        elif cluster.isspace():
            kind = "space"
        else:
            kind = "word"
        em, tall = _cluster_width(cluster, bold, profile)
        out.append((match.start(), len(cluster), kind, em, tall))
    return tuple(out)


@lru_cache(maxsize=4096)
def _words(text, bold, profile=CALIBRI_PROFILE):
    """(longest word em up to LONG_WORD_EM, longest paragraph em, tall) of ``text``."""
    words = []
    longest_line = word = line = 0.0
    tall = False
    for _offset, _length, kind, em, wide in _tokens(text, bold, profile):
        tall = tall or wide
        if kind == "word":
            word += em
            line += em
            continue
        words.append(word)
        word = 0.0
        if kind == "newline":
            longest_line, line = max(longest_line, line), 0.0
        else:
            line += em
    words.append(word)
    longest_word = max((w for w in words if w <= LONG_WORD_EM), default=0.0)
    return longest_word, max(longest_line, line), tall


@lru_cache(maxsize=16384)
def wrap_lines(text, width_in, size, bold=False, profile=CALIBRI_PROFILE):
    """Line start offsets of ``text`` word-wrapped into ``width_in`` inches at ``size`` pt.

    Breaks at spaces like PowerPoint; a word wider than the line is broken between grapheme
    clusters. Every offset returned is a grapheme-cluster boundary. Returns (starts, tall).
    """
    # The tolerance keeps a word that exactly fills its column from being split by rounding.
    limit = max(width_in, 0.01) * 72 / (size * profile.width_safety) + 1e-9
    starts = [0]
    tall = False
    line = pending = 0.0
    has_content = False
    word = []

    def place(clusters):
        nonlocal line, pending, has_content
        total = sum(em for _offset, em in clusters)
        if has_content and line + pending + total > limit:
            starts.append(clusters[0][0])
            line = pending = 0.0
            has_content = False
        if line + pending + total <= limit:
            line += pending + total
            pending = 0.0
            has_content = True
            return
        for offset, em in clusters:
            if has_content and line + pending + em > limit:
                starts.append(offset)
                line = pending = 0.0
                has_content = False
            line += pending + em
            pending = 0.0
            has_content = True

    for offset, length, kind, em, wide in _tokens(text, bold, profile):
        tall = tall or wide
        if kind == "word":
            word.append((offset, em))
            continue
        if word:
            place(word)
            word = []
        if kind == "newline":
            starts.append(offset + length)
            line = pending = 0.0
            has_content = False
        else:
            pending += em
    if word:
        place(word)
    return tuple(starts), tall


def _line_height(size, tall, profile=CALIBRI_PROFILE):
    return size * (profile.tall_line_height if tall else profile.line_height) / 72


def text_height(text, width, size, bold=False, profile=CALIBRI_PROFILE):
    """Inches a cell ``width`` wide needs for ``text`` (margins included)."""
    starts, tall = wrap_lines(str(text), width - 2 * profile.cell_margin_x, size, bold, profile)
    lines = len(starts) * _line_height(size, tall, profile)
    return lines + 2 * profile.cell_margin_y + profile.row_padding


def _caption_height(text, size, profile=CALIBRI_PROFILE):
    starts, tall = wrap_lines(
        text, profile.table_width - 2 * profile.cell_margin_x, size, False, profile
    )
    lines = len(starts) * _line_height(size, tall, profile)
    return lines + 2 * profile.cell_margin_y + profile.caption_gap


@dataclass
class _ColumnText:
    """Size-independent measurements of one column (ems)."""

    header_word: float
    value_word: float
    line_max: float
    line_typical: float
    has_values: bool = True
    profile: TableProfile = CALIBRI_PROFILE

    def widths(self, size):
        """(minimum, comfortable, preferred, has_values) in inches at ``size`` pt."""
        profile = self.profile
        safety = profile.width_safety
        pad = 2 * profile.cell_margin_x
        header_pt = self.header_word * header_size(size, profile)
        value_pt = self.value_word * size
        minimum = max(profile.min_column_width, max(header_pt, value_pt) * safety / 72 + pad)
        cap = MAX_COLUMN_SHARE * profile.table_width
        preferred = max(minimum, min(self.line_max * size * safety / 72 + pad, cap))
        typical = self.line_typical * size * safety / 72 / COMFORT_LINES + pad
        comfortable = max(minimum, min(typical, preferred, COMFORT_MAX_WIDTH))
        return minimum, comfortable, preferred, self.has_values


def _measure_column(header, values, profile=CALIBRI_PROFILE):
    header_word, _line, _tall = _words(str(header), True, profile)
    lines = []
    value_word = 0.0
    for value in values:
        if is_blank(value, profile):
            continue
        word, line, _tall = _words(str(value), False, profile)
        value_word = max(value_word, word)
        lines.append(line)
    lines.sort()
    # Lower-rank percentile: with two or more values the single longest is never "typical".
    typical = lines[int(COMFORT_PERCENTILE * (len(lines) - 1))] if lines else 0.0
    longest = lines[-1] if lines else 0.0
    return _ColumnText(header_word, value_word, longest, typical, bool(lines), profile)


def _level(widths, columns, extra):
    """Raise the narrowest of ``columns`` to one common width, using up ``extra``."""
    ordered = sorted(widths[col] for col in columns)
    for count in range(len(ordered), 0, -1):
        level = (extra + sum(ordered[:count])) / count
        if level >= ordered[count - 1]:
            break
    for col in columns:
        widths[col] = max(widths[col], level)


def _fit(columns, total, fixed=None, even=False):
    """Widths ({col: inches}) filling ``total``; None when comfortable widths don't fit.

    ``columns`` maps column -> (minimum, comfortable, preferred, has_values); ``fixed`` keeps
    the given widths (pinned columns repeat with the same width on every part). ``even`` levels
    the columns with the spare width instead of giving it to those with the longest text.
    """
    fixed = fixed or {}
    widths = {col: fixed.get(col, sizes[1]) for col, sizes in columns.items()}
    extra = total - sum(widths.values())
    if extra < -1e-9:
        return None
    flexible = [col for col in columns if col not in fixed]
    if even and flexible and extra > 0:
        _level(widths, flexible, extra)
        return widths
    want = {col: columns[col][2] - widths[col] for col in flexible if columns[col][2] > widths[col]}
    if want and extra > 0:
        give = min(extra, sum(want.values()))
        share = sum(want.values())
        for col, amount in want.items():
            widths[col] += give * amount / share
        extra -= give
    if extra > 1e-9 and flexible:
        # Every column has what it wants: spread the rest so the table spans the slide,
        # over columns with real content (blank-only columns keep their header width).
        takers = [col for col in flexible if columns[col][3]] or flexible
        base = sum(widths[col] for col in takers)
        for col in takers:
            widths[col] += extra * widths[col] / base
    return widths


@dataclass
class Part:
    columns: list  # column indexes, in display order
    widths: list  # inches, same order


@dataclass
class RowPiece:
    index: int  # source row
    piece: int  # 0-based piece of that row
    cells: list  # display text per column (content piece, identifier or "")
    identifiers: set = field(default_factory=set)  # columns whose text is an identifier
    pieces: int = 1


@dataclass
class Page:
    font_size: int
    rows: list
    caption: str = ""  # identifier shown above the table on a continuation slide
    continued: bool = False  # a row continues here and no Sl. No. column carries the marker


@dataclass
class TablePlan:
    font_size: int
    parts: list
    headers: list
    pages: list = field(default_factory=list)
    has_band: bool = False
    profile: TableProfile = CALIBRI_PROFILE

    def header_height(self, part, size):
        profile = self.profile
        heights = [
            text_height(
                self.headers[col], width, header_size(size, profile), bold=True, profile=profile
            )
            for col, width in zip(part.columns, part.widths)
        ]
        return max(heights or [0.0])

    def band_height(self, size):
        if not self.has_band:
            return 0.0
        profile = self.profile
        line = _line_height(header_size(size, profile), False, profile)
        return line + 2 * profile.cell_margin_y + profile.row_padding

    def render(self, page, part):
        """Slide fields for one page of one column part."""
        size = page.font_size
        profile = self.profile
        rows = []
        heights = []
        identifier_cells = []
        refs = []
        for r_index, piece in enumerate(page.rows):
            cells = [piece.cells[col] for col in part.columns]
            rows.append(cells)
            heights.append(
                max(
                    text_height(text, width, size, profile=profile)
                    for text, width in zip(cells, part.widths)
                )
            )
            identifier_cells.extend(
                [r_index, c_index]
                for c_index, col in enumerate(part.columns)
                if col in piece.identifiers
            )
            refs.append({"index": piece.index, "piece": piece.piece, "pieces": piece.pieces})
        if not page.rows:
            heights = [
                max(text_height("—", width, size, profile=profile) for width in part.widths)
            ]
        caption_height = _caption_height(page.caption, size, profile) if page.caption else 0
        return {
            "headers": [self.headers[col] for col in part.columns],
            "rows": rows,
            "col_widths": [round(width, 4) for width in part.widths],
            "font_size": size,
            "header_height": round(self.header_height(part, size), 4),
            "band_height": round(self.band_height(size), 4),
            "row_heights": [round(height, 4) for height in heights],
            "identifier_cells": identifier_cells,
            "row_refs": refs,
            "caption": page.caption,
            "caption_height": round(caption_height, 4),
        }


def _column_runs(columns, groups):
    runs = []
    for col in columns:
        if runs and groups[col] == groups[runs[-1][0]]:
            runs[-1].append(col)
        else:
            runs.append([col])
    return runs


def _split(sizes, pinned, groups, total, even=False):
    """Column parts by width: pinned columns on every part, related columns kept together."""
    comfortable = {col: values[1] for col, values in sizes.items()}
    room = total - sum(comfortable[col] for col in pinned)
    rest = [col for col in sizes if col not in pinned]
    if not rest or any(comfortable[col] > room + 1e-9 for col in rest):
        return None
    parts, current, used = [], [], 0.0
    for run in _column_runs(rest, groups):
        width = sum(comfortable[col] for col in run)
        if current and used + width > room + 1e-9:
            parts.append(current)
            current, used = [], 0.0
        if width <= room + 1e-9:
            current += run
            used += width
            continue
        for col in run:
            if current and used + comfortable[col] > room + 1e-9:
                parts.append(current)
                current, used = [], 0.0
            current.append(col)
            used += comfortable[col]
    if current:
        parts.append(current)
    fixed = {col: comfortable[col] for col in pinned}
    out = []
    for part in parts:
        columns = list(pinned) + part
        widths = _fit({col: sizes[col] for col in columns}, total, fixed, even)
        out.append(Part(columns, [widths[col] for col in columns]))
    return out


def _squeezed(sizes, pinned, total):
    """Last resort: every non-pinned column on its own part at its minimum width."""
    rest = [col for col in sizes if col not in pinned] or list(pinned)
    out = []
    for col in rest:
        columns = list(pinned) + ([col] if col not in pinned else [])
        minimums = {c: sizes[c][0] for c in columns}
        scale = min(1.0, total / sum(minimums.values()))
        out.append(Part(columns, [minimums[c] * scale for c in columns]))
    return out


def _plan_columns(texts, start_size, pinned, groups, profile=CALIBRI_PROFILE, sl_col=None):
    """D1: shrink from the selected size to 12pt to fit one slide; only then split by width."""
    columns = list(range(len(texts)))
    floor = min(start_size, MIN_FONT_SIZE)
    total = profile.table_width
    even = profile.even_columns
    for size in range(start_size, floor - 1, -1):
        sizes = {col: texts[col].widths(size) for col in columns}
        # An even share would make the Sl. No. column as wide as the others.
        kept = {sl_col: sizes[sl_col][1]} if even and sl_col is not None else None
        widths = _fit(sizes, total, kept, even)
        if widths is not None:
            return size, [Part(columns, [widths[col] for col in columns])]
    for size in range(start_size, floor - 1, -1):
        sizes = {col: texts[col].widths(size) for col in columns}
        parts = _split(sizes, pinned, groups, total, even)
        if parts:
            return size, parts
    sizes = {col: texts[col].widths(floor) for col in columns}
    return floor, _squeezed(sizes, pinned, total)


def plan_table(
    headers,
    rows,
    *,
    font_size,
    max_rows,
    pinned=(),
    groups=None,
    sl_col=None,
    name_col=None,
    row_labels=None,
    has_band=False,
    profile=CALIBRI_PROFILE,
):
    """Font size, column parts and row pages for one full-table slide definition.

    ``rows`` hold display strings (blank already shown as "—"). ``row_labels`` name each row
    for continuation identifiers when the Name of Project column is not on the slide.
    """
    headers = [str(header) for header in headers]
    rows = [[str(value) for value in row] for row in rows]
    count = len(headers)
    groups = list(groups) if groups and len(groups) == count else [None] * count
    pinned = [col for col in pinned if 0 <= col < count]
    texts = [
        _measure_column(headers[col], [row[col] for row in rows], profile) for col in range(count)
    ]
    size, parts = _plan_columns(texts, int(font_size), pinned, groups, profile, sl_col)
    plan = TablePlan(size, parts, headers, has_band=has_band, profile=profile)
    plan.pages = _paginate(
        plan, rows, max(int(max_rows or 1), 1), sl_col, name_col, row_labels or []
    )
    return plan


def _column_widths(parts):
    """Width of every column; a column has the same width on each part it appears in."""
    out = {}
    for part in parts:
        for col, width in zip(part.columns, part.widths):
            out.setdefault(col, width)
    return out


def _available(plan, size, caption=""):
    profile = plan.profile
    header = max(plan.header_height(part, size) for part in plan.parts)
    room = profile.table_bottom - profile.table_top - header - plan.band_height(size)
    if caption:
        room -= _caption_height(caption, size, profile)
    return room


def _row_height(row, widths, size, profile=CALIBRI_PROFILE):
    return max(text_height(row[col], width, size, profile=profile) for col, width in widths.items())


def _paginate(plan, rows, max_rows, sl_col, name_col, labels):
    """Pages shared by every column part, so a slide and its "(contd.)" show the same rows."""
    widths = _column_widths(plan.parts)
    size = plan.font_size
    room = _available(plan, size)
    pages, current, used = [], [], 0.0

    def close():
        nonlocal current, used
        if current:
            pages.append(Page(size, current))
        current, used = [], 0.0

    for index, row in enumerate(rows):
        height = _row_height(row, widths, size, plan.profile)
        if height > room + 1e-9:
            close()
            pages.extend(_tall_row(plan, index, row, widths, sl_col, name_col, labels))
            continue
        if height <= room + 1e-9:
            if current and (used + height > room + 1e-9 or len(current) >= max_rows):
                close()
            current.append(RowPiece(index, 0, list(row)))
            used += height
            continue
        close()
        pages.extend(_tall_row(plan, index, row, widths, sl_col, name_col, labels))
    close()
    return pages or [Page(size, [])]


def _tall_row(plan, index, row, widths, sl_col, name_col, labels):
    """D3: a row taller than an empty slide. Smaller sizes first (to 12pt), then continue its
    text on further slides. Pieces are cut at line starts, so they join to the exact original."""
    profile = plan.profile
    margin_x = profile.cell_margin_x
    for size in range(plan.font_size - 1, MIN_FONT_SIZE - 1, -1):
        if _row_height(row, widths, size, profile) <= _available(plan, size) + 1e-9:
            return [Page(size, [RowPiece(index, 0, list(row))])]
    size = min(plan.font_size, MIN_FONT_SIZE)
    label = labels[index] if index < len(labels) and labels[index] else ""
    if not label:
        label = next(
            (
                value
                for col, value in enumerate(row)
                if col != sl_col and not is_blank(value, profile)
            ),
            "",
        )
    lines = {
        col: wrap_lines(row[col], width - 2 * margin_x, size, False, profile)
        for col, width in widths.items()
    }
    position = {col: 0 for col in widths}

    def left(col):
        return col is not None and col in position and position[col] < len(lines[col][0])

    caption_text = "Continued: " + (f"{row[sl_col]}. " if sl_col is not None else "") + label
    pieces = []
    while not pieces or any(left(col) for col in widths):
        k = len(pieces)
        cells = [""] * len(row)
        identifiers = set()
        caption = ""
        if k:
            # The marker replaces Sl. No. only once its own text is fully shown.
            if sl_col is not None and not left(sl_col):
                cells[sl_col] = f"{row[sl_col]} {CONTINUED}"
                identifiers.add(sl_col)
            if name_col is None or left(name_col):
                caption = caption_text
        if k and name_col is not None and not left(name_col):
            label_height = text_height(label, widths[name_col], size, profile=profile)
            if label_height <= _available(plan, size) + 1e-9:
                cells[name_col] = label
                identifiers.add(name_col)
            else:
                caption = caption_text
        # Only a project name longer than a whole slide can crowd out the content; then the
        # Sl. No. marker / "(contd.)" title identifies the row instead of the caption.
        tall_lines = MIN_CONTINUED_LINES * _line_height(size, True, profile)
        if caption and _available(plan, size, caption) < tall_lines:
            caption = ""
        room = _available(plan, size, caption)
        for col, width in widths.items():
            if col in identifiers:
                continue
            starts, tall = lines[col]
            first = position[col]
            if first >= len(starts):
                continue
            usable = room - 2 * profile.cell_margin_y - profile.row_padding
            capacity = max(int(usable / _line_height(size, tall, profile) + 1e-9), 1)
            last = min(len(starts), first + capacity)
            text = row[col]
            while True:
                end = starts[last] if last < len(starts) else len(text)
                piece = text[starts[first]:end]
                # A piece ending in a line break shows one more (empty) line.
                inner = width - 2 * margin_x
                if last - first <= 1 or (
                    len(wrap_lines(piece, inner, size, False, profile)[0]) <= capacity
                ):
                    break
                last -= 1
            cells[col] = piece
            position[col] = last
        pieces.append(
            Page(
                size,
                [RowPiece(index, k, cells, identifiers)],
                caption=caption,
                continued=bool(k) and sl_col not in identifiers,
            )
        )
    for page in pieces:
        page.rows[0].pieces = len(pieces)
    return pieces
