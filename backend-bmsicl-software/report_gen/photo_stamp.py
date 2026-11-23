"""Remove the large white date-time stamp that GPS camera apps burn into site photos.

The stamp (e.g. "04 Nov 2026, 03:50:21 pm") sits bottom-left over a dark band; the location
text, map thumbnail and the smaller grey Lat/Long + weekday lines are left untouched.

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

# Some GPS camera apps burn a dark, semi-transparent strip with location/map text
# across the bottom of the photo instead of, or alongside, a date-time stamp.
OVERLAY_BOTTOM_FRAC = 0.32
OVERLAY_MIN_HEIGHT_FRAC = 0.06
OVERLAY_MAX_HEIGHT_FRAC = 0.30


def _find_dark_overlay(rgb):
    """Return the (y0, y1) bounds of a bottom camera overlay, or None."""
    height, width, _ = rgb.shape
    if width < MIN_WIDTH_PX:
        return None
    row0 = int(height * (1 - OVERLAY_BOTTOM_FRAC))
    roi = rgb[row0:, :]
    luminance = roi.mean(axis=2)
    dark_fraction = (luminance < 85).mean(axis=1)
    dark_rows = np.nonzero(dark_fraction >= 0.18)[0]
    if len(dark_rows) == 0:
        return None
    bands = _runs(dark_rows, max(2, int(0.008 * height)))
    candidates = []
    for local_y0, local_y1 in bands:
        band_h = local_y1 - local_y0 + 1
        if not (
            OVERLAY_MIN_HEIGHT_FRAC * height
            <= band_h
            <= OVERLAY_MAX_HEIGHT_FRAC * height
        ):
            continue
        y0, y1 = local_y0 + row0, local_y1 + row0
        band = luminance[local_y0 : local_y1 + 1]
        if (
            float(band.mean()) < 105
            and float((luminance[local_y0 : local_y1 + 1] < 130).mean()) > 0.70
        ):
            candidates.append((y0, y1))
    if not candidates:
        return None
    y0, y1 = max(candidates, key=lambda item: item[1] - item[0])
    return y0, y1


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
    """Return a cleaned copy of ``image`` (PIL, upright), or ``None`` if no watermark was found."""
    rgb = np.array(image.convert("RGB"))
    overlay = _find_dark_overlay(rgb)
    if overlay is not None:
        y0, y1 = overlay
        out = rgb.copy()
        if y0 <= 0:
            return None
        # Replace the strip from source lines above it. This removes the camera text,
        # location band and map thumbnail without changing the stored original.
        source_rows = rgb[max(0, y0 - 12) : y0]
        if len(source_rows):
            source = np.tile(source_rows.mean(axis=0, keepdims=True), (y1 - y0 + 1, 1, 1))
            out[y0 : y1 + 1] = source
        return Image.fromarray(out)
    box = _find_stamp(rgb)
    if box is None:
        return None
    return Image.fromarray(_erase(rgb, box))
