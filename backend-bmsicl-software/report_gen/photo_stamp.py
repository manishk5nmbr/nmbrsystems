"""Remove the GPS block that camera apps burn into the bottom of site photos.

The block is a dark, often translucent band holding the date-time (e.g. "04 Nov 2026,
03:50:21 pm"), the Lat/Lng line, the location text and sometimes a map thumbnail. It is cropped
off, so the photo ends at the scene above it and nothing is painted in. If only a white date-time stamp is found (no band), just the stamp is
erased.

Detection is deliberately conservative: when the stamp is not found with confidence the caller
gets ``None`` back and the photo is used exactly as uploaded. Stored
originals are never modified; only the copy placed on a slide is cleaned.
"""

import numpy as np
from PIL import Image

# Pixels at least this bright (every channel) count as stamp text when locating it.
DETECT_MIN = 225
# Lower bar used to build the erase mask so anti-aliased glyph edges go too.
MASK_MIN = 170

SEARCH_BOTTOM_FRAC = 0.30  # stamp lives in the bottom 30% of the photo
SEARCH_LEFT_FRAC = 0.50  # ...and the left half
MIN_WIDTH_PX = 240  # smaller images are too coarse to judge reliably

# GPS camera apps burn a block into the bottom of the photo: a dark, often translucent band
# holding the date-time, "Lat / Lng" and location text (and sometimes a map thumbnail). The whole
# block is removed. It is told apart from a dark floor, road, shadow or night scene by all of:
# a hard horizontal edge across most of the width where the scene gets darker, the same
# darkening all the way to the bottom edge, and light text inside the band.
BLOCK_MIN_HEIGHT_FRAC = 0.06
BLOCK_MAX_HEIGHT_FRAC = 0.40
BLOCK_DETECT_WIDTH = 400  # edges are searched on a copy this wide, then refined at full size
BLOCK_EDGE_ROWS = 10  # rows above the edge that are compared with the band
BLOCK_MIN_DROP = 14  # luminance the band must be darker than the scene above it
BLOCK_MIN_COLUMNS = 0.60  # share of columns that must show that drop
BLOCK_BOTTOM_FRAC = 0.03  # the darkening must still hold in this share of rows at the bottom
BLOCK_TEXT_MIN = 215  # every channel at least this bright counts as text
BLOCK_MAX_TEXT_ROW_SHARE = 0.5  # a row of text never lights more than half the width
BLOCK_TEXT_SHARE = (0.002, 0.30)  # share of the band's pixels that are text


def _band_edge(small):
    """Row of the scene-to-band edge in a luminance copy, or None. Returns (row, score)."""
    rows = small.shape[0]
    first = max(BLOCK_EDGE_ROWS, int(rows * (1 - BLOCK_MAX_HEIGHT_FRAC)))
    last = int(rows * (1 - BLOCK_MIN_HEIGHT_FRAC))
    bottom = np.median(small[-max(2, int(rows * BLOCK_BOTTOM_FRAC)) :], axis=0)
    best = None
    for row in range(first, last + 1):
        above = np.median(small[row - BLOCK_EDGE_ROWS : row], axis=0)
        inside = np.median(small[row : row + BLOCK_EDGE_ROWS], axis=0)  # just below the edge
        drop = above - inside
        columns = float((drop >= BLOCK_MIN_DROP).mean())
        if columns < BLOCK_MIN_COLUMNS:
            continue
        if float(((above - bottom) >= BLOCK_MIN_DROP).mean()) < BLOCK_MIN_COLUMNS:
            continue
        score = columns * float(np.median(drop))
        if best is None or score > best[1]:
            best = (row, score)
    return best


def _find_gps_block(rgb):
    """Top row of the GPS block that runs to the bottom of the photo, or None."""
    height, width, _ = rgb.shape
    if width < MIN_WIDTH_PX:
        return None
    luminance = rgb.mean(axis=2)
    scale = min(1.0, BLOCK_DETECT_WIDTH / width)
    step = max(1, int(round(1 / scale)))
    small = luminance[::step, ::step]
    found = _band_edge(small)
    if found is None:
        return None
    # Refine to the exact row at full size: the row with the sharpest drop near the estimate.
    centre = found[0] * step
    window = range(max(3, centre - 2 * step - 6), min(height - 3, centre + 2 * step + 6) + 1)
    top = max(
        window,
        key=lambda row: float(luminance[row - 3 : row].mean() - luminance[row : row + 3].mean()),
    )
    top = max(top - 2, 0)  # the edge is soft; take a little of the scene with it
    band_height = height - top
    if not (BLOCK_MIN_HEIGHT_FRAC * height <= band_height <= BLOCK_MAX_HEIGHT_FRAC * height):
        return None
    text = rgb[top:].min(axis=2) >= BLOCK_TEXT_MIN
    text &= ~_solid_shapes(text, width)  # thin strokes only: bright stripes are not text
    text[text.mean(axis=1) > BLOCK_MAX_TEXT_ROW_SHARE] = False  # nor is a slice of a stripe
    low, high = BLOCK_TEXT_SHARE
    if not (low <= float(text.mean()) <= high):
        return None
    return top


def _erase_block(rgb, top):
    """The photo without the block: cropped at its top edge, so no pixel is invented.

    The slide fits a photo into its box by the photo's own size, so a shorter photo is fine.
    """
    return rgb[:top].copy()


# Some apps ("GPS Map Camera") draw a floating card instead of a full-width band: a map
# thumbnail and a dark card with several left-aligned lines of light text, a small app label above
# it and a dark footer below. On a dark (night) photo there is no edge to find, so the card is
# found by its text: three or more left-aligned lines of light strokes on a dark surround.
CARD_SEARCH_FRAC = 0.45  # the card is in the bottom 45% of the photo
CARD_TEXT_MIN = 110  # luminance of a text stroke
CARD_SURROUND_MAX = 110  # ... on a surround (box average) no brighter than this
CARD_BOX_FRAC = 0.04  # box-average window, as a share of the photo width
CARD_MIN_LINES = 3
CARD_LEFT_TOLERANCE_FRAC = 0.06  # lines of one card start this close to each other
CARD_MIN_LINE_WIDTH_FRAC = 0.08
CARD_MAX_LINE_FILL = 0.60  # a line is strokes with gaps, not a solid bright blob
CARD_MIN_LINE_HEIGHT_FRAC = 0.012
CARD_MAX_LINE_HEIGHT_FRAC = 0.06
CARD_LINE_GAP_FRAC = 0.10  # lines of one card are at most this far apart vertically
CARD_MAX_HEIGHT_FRAC = 0.42
CARD_PAD_FRAC = 0.04  # card margin above its first text line
CARD_MAX_RUN_RATIO = 0.8  # mean horizontal length of a stroke, as a share of the line height
CARD_THICK_FRAC = 0.012  # a filled shape is at least this wide and tall; text strokes are thinner
CARD_EDGE_MARGIN_FRAC = 0.02
CARD_MAX_LINE_WIDTH_FRAC = 0.85
CARD_MAX_COLOUR = 40  # max channel spread of a text stroke (white and grey are near 0)
CARD_WHITE_MIN = 215  # a line holds some near-white strokes
CARD_MIN_WHITE_LINES = 2
CARD_ROW_MIN_FRAC = 0.012  # a text row has at least this share of the width as stroke pixels
CARD_LINE_PEAK_FRAC = 0.25  # a line extends over rows with this share of its strongest row


def _split_lines(counts, minimum):
    """(first, last) rows of each text line in a per-row stroke count.

    Text lines in a card touch each other, so rows are not just grouped by gaps: the strongest
    remaining row anchors a line, which spreads over the neighbouring rows that are at least a
    quarter as strong. Repeated until no row reaches ``minimum``.
    """
    left = counts.astype(float).copy()
    lines = []
    while left.max() >= minimum:
        peak = int(left.argmax())
        floor = max(minimum, CARD_LINE_PEAK_FRAC * left[peak])
        first = last = peak
        while first > 0 and left[first - 1] >= floor:
            first -= 1
        while last < len(left) - 1 and left[last + 1] >= floor:
            last += 1
        lines.append((first, last))
        left[first : last + 1] = 0
    return sorted(lines)


def _box_mean(values, size):
    """Mean over a size x size window (edges padded), via an integral image."""
    half = size // 2
    padded = np.pad(values, half, mode="edge").astype(np.float64)
    integral = np.pad(padded.cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    rows, cols = values.shape
    total = (
        integral[size : size + rows, size : size + cols]
        - integral[:rows, size : size + cols]
        - integral[size : size + rows, :cols]
        + integral[:rows, :cols]
    )
    return total / (size * size)


def _solid_shapes(mask, width):
    """Where ``mask`` holds filled shapes, not thin strokes.

    Text strokes are thin. Anything that survives an opening is a filled shape (a lit window, a
    pale wall course, a stripe): it must not count as text, or its outline would pass for letters.
    """
    size = max(7, int(width * CARD_THICK_FRAC)) | 1
    return _box_mean(_box_mean(mask, size) >= 0.999, size) > 0


def _mean_run(mask):
    """Mean length of the horizontal runs of True in a 2-D mask."""
    padded = np.pad(mask, ((0, 0), (1, 0)))
    starts = int((padded[:, 1:] & ~padded[:, :-1]).sum())
    return float(mask.sum()) / starts if starts else 0.0


def _card_lines(rgb):
    """[(top, bottom, left, right)] of light text lines in the bottom of the photo (full-size rows)."""
    height, width, _ = rgb.shape
    row0 = int(height * (1 - CARD_SEARCH_FRAC))
    region = rgb[row0:].astype(np.int16)
    luminance = region.mean(axis=2)
    box = max(5, int(width * CARD_BOX_FRAC)) | 1
    # Overlay text is neutral white/grey: coloured bricks, grass or lamps are not text.
    neutral = (region.max(axis=2) - region.min(axis=2)) <= CARD_MAX_COLOUR
    light = (luminance >= CARD_TEXT_MIN) & neutral
    strokes = (
        light & ~_solid_shapes(light, width) & (_box_mean(luminance, box) <= CARD_SURROUND_MAX)
    )
    counts = strokes.sum(axis=1)
    lines = []
    for first, last in _split_lines(counts, max(4, int(CARD_ROW_MIN_FRAC * width))):
        line_height = last - first + 1
        if not (
            CARD_MIN_LINE_HEIGHT_FRAC * height <= line_height <= CARD_MAX_LINE_HEIGHT_FRAC * height
        ):
            continue
        part = strokes[first : last + 1]
        columns = np.nonzero(part.any(axis=0))[0]
        left, right = int(columns[0]), int(columns[-1])
        if right - left < CARD_MIN_LINE_WIDTH_FRAC * width:
            continue
        # Card text has a margin on both sides; a "line" touching an edge or running across
        # nearly the whole photo is scenery (a wall, scaffolding, a fence), not text.
        if left < CARD_EDGE_MARGIN_FRAC * width or right > (1 - CARD_EDGE_MARGIN_FRAC) * width:
            continue
        if right - left > CARD_MAX_LINE_WIDTH_FRAC * width:
            continue
        if float(part[:, left : right + 1].mean()) > CARD_MAX_LINE_FILL:
            continue
        if _mean_run(part) > CARD_MAX_RUN_RATIO * line_height:  # filled shapes, not thin strokes
            continue
        bright = float(luminance[first : last + 1][part].max()) >= CARD_WHITE_MIN
        lines.append((first + row0, last + row0, left, right, bright))
    return lines


def _find_card(rgb):
    """Top row of a GPS card (text lines, label and footer), or None. The crop keeps the scene."""
    height, width, _ = rgb.shape
    if width < MIN_WIDTH_PX:
        return None
    lines = _card_lines(rgb)
    tolerance = CARD_LEFT_TOLERANCE_FRAC * width
    best = []
    for anchor in lines:  # lines that start where this one does and follow it closely
        group = [anchor]
        for line in lines:
            if line is anchor or abs(line[2] - anchor[2]) > tolerance:
                continue
            group.append(line)
        group.sort()
        chain = [group[0]]
        for line in group[1:]:
            if line[0] - chain[-1][1] <= CARD_LINE_GAP_FRAC * height:
                chain.append(line)
        if len(chain) > len(best):
            best = chain
    if len(best) < CARD_MIN_LINES or sum(line[4] for line in best) < CARD_MIN_WHITE_LINES:
        return None
    top = best[0][0]
    # The app label ("GPS Map Camera") sits just above the card, often right-aligned: take it too.
    for line in sorted(lines, key=lambda item: item[0], reverse=True):
        if line[1] < top and top - line[1] <= CARD_LINE_GAP_FRAC * height:
            top = line[0]
    top = max(top - int(CARD_PAD_FRAC * height), 0)
    card_height = height - top
    if not (BLOCK_MIN_HEIGHT_FRAC * height <= card_height <= CARD_MAX_HEIGHT_FRAC * height):
        return None
    return top


def _runs(indices, max_gap):
    """Group sorted integer indices into (start, end) runs allowing gaps <= max_gap."""
    runs = []
    if len(indices) == 0:
        return runs
    start = prev = int(indices[0])
    for value in indices[1:]:
        value = int(value)
        if value - prev > max_gap + 1:
            runs.append((start, prev))
            start = value
        prev = value
    runs.append((start, prev))
    return runs


def _find_stamp(rgb):
    """Return (x0, x1, y0, y1) of the date-time stamp, or None when not confidently found."""
    height, width, _ = rgb.shape
    if width < MIN_WIDTH_PX:
        return None
    row0 = int(height * (1 - SEARCH_BOTTOM_FRAC))
    col1 = int(width * SEARCH_LEFT_FRAC)
    roi = rgb[row0:, :col1]
    white = roi.min(axis=2) >= DETECT_MIN

    row_counts = white.sum(axis=1)
    active_rows = np.nonzero(row_counts >= max(3, 0.012 * width))[0]
    bands = _runs(active_rows, max(1, int(0.006 * width)))

    candidates = []
    for band_top, band_bottom in bands:
        band_h = band_bottom - band_top + 1
        if not (0.006 * width <= band_h <= 0.035 * width):
            continue
        band = white[band_top : band_bottom + 1]
        cols = np.nonzero(band.any(axis=0))[0]
        for c0, c1 in _runs(cols, max(2, int(0.018 * width))):
            span = c1 - c0 + 1
            if c0 > 0.15 * width or not (0.10 * width <= span <= 0.45 * width):
                continue
            box = band[:, c0 : c1 + 1]
            fill = float(box.mean())
            glyph_runs = len(_runs(np.nonzero(box.any(axis=0))[0], 0))
            if not (0.06 <= fill <= 0.5) or glyph_runs < 8:
                continue
            # Text must sit on a dark band, not on a bright wall / sky.
            patch = roi[band_top : band_bottom + 1, c0 : c1 + 1]
            luminance = patch.mean(axis=2)
            background = luminance[~box]
            if background.size == 0 or float(background.mean()) > 120:
                continue
            candidates.append((band_top + row0, band_bottom + row0, c0, c1))
    if not candidates:
        return None
    # The date-time stamp is the lowest large white line.
    y0, y1, x0, x1 = max(candidates, key=lambda item: item[1])
    return x0, x1, y0, y1


def _erase(rgb, box):
    """Paint over the stamp glyphs, rebuilding each column from the pixels above/below."""
    height, width, _ = rgb.shape
    x0, x1, y0, y1 = box
    pad_y = max(3, int(round(0.008 * width)))  # covers descenders such as the "p" in "pm"
    pad_x = max(2, int(round(0.004 * width)))
    ya, yb = max(0, y0 - pad_y), min(height - 1, y1 + pad_y)
    # The smaller grey weekday line starts right after the date ends, so never erase past
    # the date's own right edge (a couple of px for its anti-aliasing only).
    right_edge = max(2, int(round(0.002 * width)))
    xa, xb = max(0, x0 - pad_x), min(width - 1, x1 + right_edge)

    region = rgb[ya : yb + 1, xa : xb + 1]
    mask = region.min(axis=2) >= MASK_MIN
    # Dilate so the glyphs' soft edges and drop shadow go too (square structuring element).
    radius = max(2, int(round(0.003 * width)))
    grown = np.zeros_like(mask)
    h_r, w_r = mask.shape
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            src_y = slice(max(0, -dy), h_r - max(0, dy))
            dst_y = slice(max(0, dy), h_r - max(0, -dy))
            src_x = slice(max(0, -dx), w_r - max(0, dx))
            dst_x = slice(max(0, dx), w_r - max(0, -dx))
            grown[dst_y, dst_x] |= mask[src_y, src_x]
    grown[:, xb - xa + 1 :] = False

    out = rgb.copy()
    rows = np.arange(ya, yb + 1)
    for local_x in np.nonzero(grown.any(axis=0))[0]:
        col_mask = grown[:, local_x]
        x = xa + local_x
        for r0, r1 in _runs(np.nonzero(col_mask)[0], 0):
            above, below = ya + r0 - 1, ya + r1 + 1
            if above < 0 and below >= height:
                continue
            if above < 0:
                above = below
            if below >= height:
                below = above
            top_px = rgb[above, x].astype(float)
            bottom_px = rgb[below, x].astype(float)
            span = max(below - above, 1)
            for y in rows[r0 : r1 + 1]:
                t = (y - above) / span
                out[y, x] = np.clip(top_px * (1 - t) + bottom_px * t, 0, 255)
    return out


def remove_timestamp_stamp(image):
    """Return a cleaned copy of image (PIL, upright), or None if no watermark was found.

    A GPS block (a dark band, or a floating card, with date, Lat/Lng and location text) is
    cropped off whole. Failing that,
    a white date-time stamp on its own is erased and the rest of the photo is kept.
    """
    rgb = np.array(image.convert("RGB"))
    top = _find_gps_block(rgb)
    if top is None:
        top = _find_card(rgb)
    if top is not None:
        return Image.fromarray(_erase_block(rgb, top))
    box = _find_stamp(rgb)
    if box is None:
        return None
    return Image.fromarray(_erase(rgb, box))
