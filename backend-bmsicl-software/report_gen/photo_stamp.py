"""Remove the date-time stamp and its dark strip that a second app burns into site photos.

Site photos often carry two overlays: the "GPS Map Camera" card (map, address, Lat/Long and its
own date), which is part of the evidence and is never touched, and a later stamp such as
"04 Nov 2026, 04:04:57 pm" at the bottom-left, sitting on a translucent dark strip that runs
across the whole bottom of the photo.

This module removes only that second overlay:
  * the white date-time text is erased, rebuilt from the pixels above and below each glyph;
  * the strip is made transparent again by dividing its darkening out (the strip is a black layer
    of fixed opacity, so the scene under it is recovered up to rounding). Columns where the GPS
    card or any other opaque shape covers the strip are left exactly as they are.

Detection is deliberately conservative: the date-time text must be found, on a dark background,
with a strip under it. Otherwise the caller gets ``None`` back and the photo is used exactly as
uploaded. Stored originals are never modified; only the copy placed on a slide is cleaned.
"""

import numpy as np
from PIL import Image

# Pixels at least this bright (every channel) count as stamp text when locating it.
DETECT_MIN = 225
# Bar used to build the erase mask: the stamp is pure white, so this leaves grey logos alone;
# the mask is then grown by a few pixels so the anti-aliased glyph edges go too.
REF_ROWS = 10  # rows just above the stamp used to judge its background
SMOOTH_STD = 7.0  # luminance spread (std) under which a background counts as smooth
HALO_MARGIN = 30.0  # over a smooth background, pixels this much brighter than it are stamp
FILL_ITERATIONS = 25  # relaxation passes that blend the fill into its surroundings
MASK_MIN = 232

STAMP_MAX_LEFT_FRAC = 0.05  # the stamp starts within this share of the width from the left edge
STAMP_MIN_BOTTOM_FRAC = 0.88  # ...and ends below this share of the photo's height
SEARCH_BOTTOM_FRAC = 0.30  # stamp lives in the bottom 30% of the photo
SEARCH_LEFT_FRAC = 0.50  # ...and the left half
MIN_WIDTH_PX = 240  # smaller images are too coarse to judge reliably

# The strip: a translucent black layer from some row down to the bottom edge of the photo.
STRIP_MIN_HEIGHT_FRAC = 0.04
STRIP_MAX_HEIGHT_FRAC = 0.30
STRIP_DETECT_WIDTH = 400  # the edge is searched on a copy this wide, then refined at full size
STRIP_EDGE_ROWS = 8  # rows compared on either side of the edge
STRIP_MIN_RATIO = 1.3  # the scene above must be this much brighter than the strip under it
STRIP_MIN_DROP = 10  # ...and at least this much brighter in luminance
STRIP_MIN_SCENE = 40  # a dark card (luminance ~20) is not a scene: its columns are left alone
STRIP_MIN_COLUMNS = 0.20  # share of the width that must show the drop (the GPS card hides some)
STRIP_STAMP_COLUMNS = 0.60  # share of the stamp's own columns that must show it
STRIP_BOTTOM_COLUMNS = 0.30  # share of strip columns that must still be darker at the bottom
STRIP_MAX_RECOVERED = 0.20  # ...and at most this share may be clearly brighter there than above
STRIP_MAX_GAIN = 4.0  # never brighten by more than this (the strip is never darker than 75%)
STRIP_CARD_ROWS = 40  # rows above the edge used to tell a dark card from open scene
STRIP_MIN_SPREAD = 8  # brightness range (std) needed across columns to fit the strip layer
STRIP_MIN_SCALE, STRIP_MAX_SCALE = 0.15, 0.85  # how much scene shows through the strip
STRIP_CALIBRATE_ROWS = 6  # rows either side of the edge compared when calibrating a block
STRIP_CAL_MIN, STRIP_CAL_MAX = 0.75, 1.33  # calibration never corrects by more than this
STRIP_KNEE = 6.0  # luminance above the tint at which the tint can be undone with confidence
STRIP_BLOCK_FRAC = 0.02  # columns are judged in blocks this wide (share of the width)
STRIP_CARD_GAP_FRAC = 0.06  # lit islands this narrow inside the card do not split it
STRIP_CARD_MIN_FRAC = 0.08  # the card is at least this share of the photo width
STRIP_SMOOTH_PX = 15 # column mask is majority-filtered over this many columns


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
            if c0 > STAMP_MAX_LEFT_FRAC * width or not (0.10 * width <= span <= 0.45 * width):
                continue
            # The stamp sits in the very bottom-left corner. Other GPS apps print white text
            # higher up (a "Latitude" value, an address); that is evidence and is left alone.
            if row0 + band_bottom < STAMP_MIN_BOTTOM_FRAC * height:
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


def _diffuse_fill(region, hole):
    """Fill ``hole`` (bool, 2-D) in ``region`` (float, H x W x 3) from the surrounding pixels.

    The hole starts as the column-wise interpolation between the pixels above and below it (a
    wall continues cleanly), then each hole pixel is repeatedly replaced by the mean of its four
    neighbours so the fill blends sideways into a logo or map line instead of streaking.
    """
    work = region.copy()
    rows = np.arange(region.shape[0])
    for col in np.nonzero(hole.any(axis=0))[0]:
        known = ~hole[:, col]
        if not known.any():
            work[:, col] = region[~hole].mean(axis=0) if (~hole).any() else 0.0
            continue
        for channel in range(3):  # start from the column's own pixels above and below the glyphs
            work[hole[:, col], col, channel] = np.interp(
                rows[hole[:, col]], rows[known], region[known, col, channel]
            )
    for _ in range(FILL_ITERATIONS):
        padded = np.pad(work, ((1, 1), (1, 1), (0, 0)), mode="edge")
        mean = (padded[:-2, 1:-1] + padded[2:, 1:-1] + padded[1:-1, :-2] + padded[1:-1, 2:]) / 4.0
        work[hole] = mean[hole]
    return work


def _erase(rgb, box):
    """Paint over the stamp glyphs, filling them from the pixels around."""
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
    # Only the stamp's own pure white: a grey logo or map label under it must survive.
    mask = region.min(axis=2) >= MASK_MIN
    # Over a smooth background (a wall) the glyphs' soft halo is far brighter than the background
    # and is erased too; over a textured one (the map thumbnail) it is not, or the logo would go.
    ref = rgb[max(0, ya - REF_ROWS) : ya, xa : xb + 1].astype(np.float32).mean(axis=2)
    if ref.shape[0] >= 3:
        smooth_columns = np.array(
            [ref[:, max(0, c - 4) : c + 5].std() < SMOOTH_STD for c in range(ref.shape[1])]
        )
        background = np.median(ref, axis=0)
        bright = region.astype(np.float32).mean(axis=2) - background[None, :] >= HALO_MARGIN
        mask |= bright & smooth_columns[None, :]
    # Dilate so the glyphs' soft edges and drop shadow go too (square structuring element).
    radius = max(3, int(round(0.0042 * width)))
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
    if not grown.any():
        return rgb

    out = rgb.copy()
    filled = _diffuse_fill(region.astype(np.float32), grown)
    out[ya : yb + 1, xa : xb + 1][grown] = np.clip(np.rint(filled[grown]), 0, 255).astype(np.uint8)
    return out


def _strip_columns(luminance, top):
    """(ratio, darker) per column: scene just above row ``top`` against the strip just under it."""
    above_rows = luminance[max(0, top - STRIP_EDGE_ROWS) : top]
    inside_rows = luminance[top + 1 : top + 1 + STRIP_EDGE_ROWS]
    width = luminance.shape[1]
    # Judge blocks of columns, not single columns: a card's text strokes right above the edge
    # would make single columns look like open scene and brighten them in stripes.
    block = max(6, int(width * STRIP_BLOCK_FRAC))
    tall_rows = luminance[max(0, top - STRIP_CARD_ROWS) : top]
    above = np.empty(width)
    inside = np.empty(width)
    floor = np.empty(width)
    for start in range(0, width, block):
        part = slice(start, start + block)
        above[part] = np.median(above_rows[:, part])
        inside[part] = np.median(inside_rows[:, part])
        # The darker quarter of a taller window: a dark card stays dark behind its text lines,
        # open scene does not.
        floor[part] = np.percentile(tall_rows[:, part], 25)
    ratio = above / np.maximum(inside, 1.0)
    darker = (floor >= STRIP_MIN_SCENE) & (above - inside >= STRIP_MIN_DROP) & (ratio >= STRIP_MIN_RATIO)
    return ratio, darker


def _find_strip(rgb, stamp):
    """Top row of the dark strip under the stamp, or None. The strip must reach the bottom edge."""
    height, width, _ = rgb.shape
    luminance = rgb.mean(axis=2)
    x0, x1, y0, _y1 = stamp
    first = int(height * (1 - STRIP_MAX_HEIGHT_FRAC))
    last = min(y0, int(height * (1 - STRIP_MIN_HEIGHT_FRAC)))
    step = max(1, int(round(width / STRIP_DETECT_WIDTH)))
    best = None
    for row in range(max(first, STRIP_EDGE_ROWS), last + 1, step):
        ratio, darker = _strip_columns(luminance, row)
        if float(darker.mean()) < STRIP_MIN_COLUMNS:
            continue
        if float(darker[x0 : x1 + 1].mean()) < STRIP_STAMP_COLUMNS:
            continue
        score = float(darker.mean()) * float(np.median(ratio[darker]))
        if best is None or score > best[1]:
            best = (row, score)
    if best is None:
        return None
    # Refine at full size: the first dark row is where the luminance drops the most.
    window = range(max(3, best[0] - step - 3), min(height - 3, best[0] + step + 3) + 1)
    top = max(
        window,
        key=lambda row: float(luminance[row - 3 : row].mean() - luminance[row : row + 3].mean()),
    )
    if not (
        STRIP_MIN_HEIGHT_FRAC * height <= height - top <= STRIP_MAX_HEIGHT_FRAC * height
        and top <= y0
    ):
        return None
    # The strip must really run to the bottom edge: the picture must not recover its brightness
    # below the edge (that would be a dark band in the middle, not a strip), and enough open
    # scene must still be darker at the bottom. Columns under the GPS card may be no darker at
    # the bottom than the card itself, so only a share of the columns has to show the drop.
    bottom = np.median(luminance[-max(2, int(height * 0.01)) :], axis=0)
    above = np.median(luminance[max(0, top - STRIP_EDGE_ROWS) : top], axis=0)
    _ratio, darker = _strip_columns(luminance, top)
    if float(((above - bottom) >= STRIP_MIN_DROP)[darker].mean()) < STRIP_BOTTOM_COLUMNS:
        return None
    if float(((bottom - above) > 2 * STRIP_MIN_DROP)[darker].mean()) > STRIP_MAX_RECOVERED:
        return None
    return top


def _snap_edge(profile, guess, radius):
    """Column near ``guess`` where ``profile`` changes the most: the card's exact side edge."""
    low, high = max(3, guess - radius), min(len(profile) - 3, guess + radius)
    if low > high:
        return guess
    return max(
        range(low, high + 1),
        key=lambda col: abs(float(profile[col : col + 3].mean() - profile[col - 3 : col].mean())),
    )


def _find_card_span(luminance, top, unlit):
    """(left, right) columns [left, right) of the GPS card, or None.

    The card is the widest stretch of columns that do not get lightened, allowing small lit
    islands inside it (text strokes right above the strip's edge). Its sides are then snapped to
    the exact pixel, so the lightened background and the original card meet on the card's edge.
    """
    width = len(unlit)
    runs = _runs(np.nonzero(unlit)[0], int(width * STRIP_CARD_GAP_FRAC))
    runs = [run for run in runs if run[1] - run[0] + 1 >= STRIP_CARD_MIN_FRAC * width]
    if not runs:
        return None
    first, last = max(runs, key=lambda run: run[1] - run[0])
    rows = luminance[max(0, top - STRIP_CARD_ROWS) : max(1, top - 2)]
    profile = np.median(rows, axis=0)
    radius = max(4, int(width * STRIP_BLOCK_FRAC))
    left = _snap_edge(profile, first, radius) if first > 0 else 0
    right = _snap_edge(profile, last + 1, radius) if last + 1 < width else width
    return (left, right) if right - left >= STRIP_CARD_MIN_FRAC * width else None


def _fit_overlay(rgb, top, lit):
    """(scale, offset) per channel of the strip layer: strip = scene * scale + offset, or None.

    The strip is a tinted translucent layer (for example dark navy at about two thirds opacity),
    not pure black, so one brightness factor would leave a colour cast. The layer is fitted from
    the scene just above the strip's edge against the strip just under it, across the columns
    that show open scene, so it follows each photo's own strip.
    """
    width = rgb.shape[1]
    block = max(6, int(width * STRIP_BLOCK_FRAC))
    above_all, inside_all = [], []
    for start in range(0, width, block):
        part = slice(start, start + block)
        if not lit[part].all():
            continue
        above_all.append(np.median(rgb[max(0, top - STRIP_EDGE_ROWS) : top, part].reshape(-1, 3), axis=0))
        inside_all.append(np.median(rgb[top + 2 : top + 2 + STRIP_EDGE_ROWS, part].reshape(-1, 3), axis=0))
    if len(above_all) < 3:
        return None
    above, inside = np.array(above_all, dtype=float), np.array(inside_all, dtype=float)
    scale, offset = np.empty(3), np.empty(3)
    for channel in range(3):
        x, y = above[:, channel], inside[:, channel]
        if x.std() < STRIP_MIN_SPREAD:
            return None  # too little brightness range to tell the opacity from the tint
        keep = np.ones(len(x), bool)
        for _ in range(2):  # fit, drop blocks where the scene itself changed at the edge, refit
            slope, intercept = np.polyfit(x[keep], y[keep], 1)
            residual = np.abs(y - (slope * x + intercept))
            limit = max(3.0, 2.5 * float(np.median(residual[keep])))
            keep = residual <= limit
            if keep.sum() < 3:
                return None
        if not (STRIP_MIN_SCALE <= slope <= STRIP_MAX_SCALE):
            return None
        scale[channel], offset[channel] = slope, max(float(intercept), 0.0)
    return scale, offset


def _lighten_strip(rgb, top):
    """Make the strip transparent: undo its tint and opacity over the whole bottom of the photo.

    The strip is one translucent layer on top of everything below it: the scene, the map and the
    GPS card. Undoing it everywhere (with one fitted layer, not a per-column guess) restores the
    scene and lifts the card's lower lines to the same brightness as the rest of the card. The
    3x3 smoothing that hides magnified JPEG blockiness is skipped over the card, so its text stays
    sharp.
    """
    height, width, _ = rgb.shape
    luminance = rgb.mean(axis=2)
    ratio, darker = _strip_columns(luminance, top)
    smooth = np.convolve(darker.astype(float), np.ones(STRIP_SMOOTH_PX) / STRIP_SMOOTH_PX, "same")
    lit = smooth >= 0.5
    if not lit.any():
        return rgb
    fitted = _fit_overlay(rgb, top, lit)
    if fitted is None:  # not enough to fit a tint: a plain brightness factor
        gain = float(np.clip(np.median(ratio[darker]), 1.0, STRIP_MAX_GAIN))
        fitted = (np.full(3, 1.0 / gain), np.zeros(3))
    scale, offset = fitted
    strip = rgb[top:].astype(np.float32)
    exact = (strip - offset) / scale  # the strip's tint and opacity undone
    # The recovered brightness as one grey value: no colour cast where the channels disagree.
    plain = np.repeat(
        np.maximum(strip - offset, 0.0).mean(axis=2, keepdims=True) / float(np.mean(scale)), 3, axis=2
    )
    # Where the scene was darker than the strip's own tint, the scene is gone from the pixel and
    # undoing the tint would invent a colour cast: fade to the plain factor there.
    weight = np.clip((strip - offset).min(axis=2, keepdims=True) / STRIP_KNEE, 0.0, 1.0)
    lifted = weight * exact + (1.0 - weight) * plain
    # Undoing a strong darkening magnifies JPEG blockiness; a light 3x3 smoothing hides it.
    padded = np.pad(lifted, ((1, 1), (1, 1), (0, 0)), mode="edge")
    rows_count, cols_count = lifted.shape[:2]
    smoothed = sum(
        padded[dy : dy + rows_count, dx : dx + cols_count] for dy in range(3) for dx in range(3)
    ) / 9.0
    card = _find_card_span(luminance, top, ~lit)
    if card is None:
        # No separate card box: the strip is one uniform layer, so restore every column (a narrow
        # gap of columns that look dark must not be left behind as a dark block).
        result = smoothed.copy()
    else:
        left, right = card
        result = smoothed.copy()
        result[:, left:right] = lifted[:, left:right]  # card text stays sharp
    # Calibrate each block of columns against the picture directly above the strip, so the restored
    # strip continues it in colour and brightness (a map thumbnail, a wall, grass), whatever
    # the strip layer's fit got slightly wrong there. The card is left as restored.
    if top >= STRIP_CALIBRATE_ROWS and rows_count > STRIP_CALIBRATE_ROWS + 3:
        block = max(6, int(width * STRIP_BLOCK_FRAC))
        factors = np.ones((width, 3), dtype=np.float32)
        for start in range(0, width, block):
            part = slice(start, min(start + block, width))
            if card is not None and part.start < card[1] and part.stop > card[0]:
                continue
            above = np.median(rgb[top - STRIP_CALIBRATE_ROWS : top, part].reshape(-1, 3), axis=0)
            below = np.median(result[3 : 3 + STRIP_CALIBRATE_ROWS, part].reshape(-1, 3), axis=0)
            factors[part] = np.clip(above / np.maximum(below, 1.0), STRIP_CAL_MIN, STRIP_CAL_MAX)
        kernel = np.ones(block) / block  # blend neighbouring blocks so no vertical seams appear
        for channel in range(3):
            factors[:, channel] = np.convolve(
                np.pad(factors[:, channel], block // 2, mode="edge"), kernel, "same"
            )[block // 2 : block // 2 + width]
        if card is not None:
            factors[card[0] : card[1]] = 1.0
        result = result * factors[None, :, :]
    # The strip's edge is soft by a row or two: rebuild those rows between the scene above and
    # the restored strip below, so no line is left where the strip used to start.
    seam = min(2, rows_count - 3)
    if seam > 0 and top > 0:
        above_row = rgb[top - 1].astype(np.float32)
        below_row = result[seam]
        for index in range(seam):
            blend = (index + 1) / (seam + 1)
            result[index] = above_row * (1 - blend) + below_row * blend
    out = rgb.copy()
    out[top:] = np.clip(np.rint(result), 0, 255).astype(np.uint8)
    return out


def remove_timestamp_stamp(image):
    """Return a cleaned copy of image (PIL, upright), or None if no stamp was found.

    The size never changes and nothing is cropped. The GPS Map Camera card is left as it is.
    """
    rgb = np.array(image.convert("RGB"))
    stamp = _find_stamp(rgb)
    if stamp is None:
        return None
    cleaned = _erase(rgb, stamp)
    top = _find_strip(cleaned, stamp)
    if top is not None:
        cleaned = _lighten_strip(cleaned, top)
    return Image.fromarray(cleaned)
