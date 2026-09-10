"""Trace district polygons from report-gen/biharmap.png and emit SVG path JSON."""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "report-gen" / "biharmap.png"
OUT_JSON = (
    ROOT
    / "frontend"
    / "src"
    / "app"
    / "workspaces"
    / "reports-workspace"
    / "reports-pages"
    / "hub"
    / "bihar-districts.json"
)
OUT_PNG = ROOT / "frontend" / "src" / "assets" / "maps" / "biharmap.png"

DISTRICTS = {
    "Araria": (87.46, 26.15),
    "Arwal": (84.69, 25.25),
    "Aurangabad": (84.37, 24.75),
    "Banka": (86.73, 24.88),
    "Begusarai": (86.13, 25.42),
    "Bhagalpur": (87.0, 25.24),
    "Bhojpur": (84.65, 25.46),
    "Buxar": (83.98, 25.56),
    "Darbhanga": (85.9, 26.15),
    "East Champaran": (85.0, 26.65),
    "Gaya Ji": (85.0, 24.8),
    "Gopalganj": (84.15, 26.47),
    "Jamui": (86.22, 24.92),
    "Jehanabad": (84.99, 25.21),
    "Kaimur": (83.61, 25.05),
    "Katihar": (87.58, 25.54),
    "Khagaria": (86.5, 25.5),
    "Kishanganj": (87.95, 26.1),
    "Lakhisarai": (86.09, 25.17),
    "Madhepura": (86.8, 25.92),
    "Madhubani": (86.07, 26.37),
    "Munger": (86.47, 25.37),
    "Muzaffarpur": (85.39, 26.12),
    "Nalanda": (85.46, 25.2),
    "Nawada": (85.54, 24.88),
    "Patna": (85.14, 25.61),
    "Purnea": (87.48, 25.78),
    "Rohtas": (84.0, 24.95),
    "Saharsa": (86.6, 25.88),
    "Samastipur": (85.89, 25.86),
    "Saran": (84.75, 25.86),
    "Sheikhpura": (85.85, 25.14),
    "Sheohar": (85.3, 26.52),
    "Sitamarhi": (85.5, 26.6),
    "Siwan": (84.36, 26.22),
    "Supaul": (86.6, 26.12),
    "Vaishali": (85.22, 25.68),
    "West Champaran": (84.35, 27.08),
}

SHIFT8 = ((-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1))


def dilate(mask: np.ndarray, steps: int = 1) -> np.ndarray:
    out = mask.copy()
    for _ in range(steps):
        nxt = out.copy()
        nxt[1:] |= out[:-1]
        nxt[:-1] |= out[1:]
        nxt[:, 1:] |= out[:, :-1]
        nxt[:, :-1] |= out[:, 1:]
        out = nxt
    return out


def erode(mask: np.ndarray, steps: int = 1) -> np.ndarray:
    out = mask.copy()
    for _ in range(steps):
        nxt = out.copy()
        nxt[1:] &= out[:-1]
        nxt[:-1] &= out[1:]
        nxt[:, 1:] &= out[:, :-1]
        nxt[:, :-1] &= out[:, 1:]
        out = nxt
    return out


def fill_holes(blob: np.ndarray) -> np.ndarray:
    ys, xs = np.where(blob)
    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())
    crop = blob[y0 : y1 + 1, x0 : x1 + 1]
    inv = ~crop
    h, w = inv.shape
    seeds = [(0, x) for x in range(w)] + [(h - 1, x) for x in range(w)]
    seeds += [(y, 0) for y in range(h)] + [(y, w - 1) for y in range(h)]
    outside = flood(inv, seeds)
    solid = crop | (inv & ~outside)
    full = np.zeros_like(blob)
    full[y0 : y1 + 1, x0 : x1 + 1] = solid
    return full


def wipe_labels(gray: np.ndarray, regions: list[dict]) -> Image.Image:
    rgb = np.array(Image.open(SRC).convert("RGB"))
    dark = gray < 200
    for region in regions:
        solid = fill_holes(region["blob"])
        border = region["blob"] & ~erode(region["blob"], 2)
        letters = dilate(solid & dark, 2) & ~dilate(border, 1)
        rgb[letters] = (255, 255, 255)
    return Image.fromarray(rgb)


def flood(open_mask: np.ndarray, seeds: list[tuple[int, int]]) -> np.ndarray:
    h, w = open_mask.shape
    filled = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()
    for y, x in seeds:
        if 0 <= y < h and 0 <= x < w and open_mask[y, x] and not filled[y, x]:
            filled[y, x] = True
            q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and open_mask[ny, nx] and not filled[ny, nx]:
                filled[ny, nx] = True
                q.append((ny, nx))
    return filled


def components(open_mask: np.ndarray, min_area: int) -> list[np.ndarray]:
    h, w = open_mask.shape
    seen = np.zeros((h, w), dtype=bool)
    regions: list[np.ndarray] = []
    ys, xs = np.where(open_mask)
    for y, x in zip(ys.tolist(), xs.tolist()):
        if seen[y, x]:
            continue
        blob = flood(open_mask, [(y, x)])
        seen |= blob
        if int(blob.sum()) >= min_area:
            regions.append(blob)
    regions.sort(key=lambda b: int(b.sum()), reverse=True)
    return regions


def trace_outer(mask: np.ndarray) -> list[tuple[int, int]]:
    padded = np.pad(mask, 1, constant_values=False)
    ys, xs = np.where(padded)
    start_i = int(np.argmin(ys * padded.shape[1] + xs))
    sy, sx = int(ys[start_i]), int(xs[start_i])
    y, x = sy, sx
    incoming = 4  # came from the west, so start search after west
    path: list[tuple[int, int]] = []
    for _ in range(40000):
        path.append((x - 1, y - 1))
        start_dir = (incoming + 6) % 8  # back-left of arrival
        found = None
        for k in range(8):
            d = (start_dir + k) % 8
            dy, dx = SHIFT8[d]
            ny, nx = y + dy, x + dx
            if padded[ny, nx]:
                found = (ny, nx, d)
                break
        if found is None:
            break
        y, x, incoming = found
        if (y, x) == (sy, sx) and len(path) > 8:
            break
    return path


def rdp(points: list[tuple[int, int]], eps: float) -> list[tuple[int, int]]:
    pts = np.asarray(points, dtype=float)
    if len(pts) < 3:
        return points

    def _rdp(start: int, end: int) -> list[int]:
        if end <= start + 1:
            return [start, end]
        a = pts[start]
        b = pts[end]
        ab = b - a
        den = float(np.linalg.norm(ab)) or 1.0
        seg = pts[start + 1 : end]
        t = np.clip(((seg - a) * ab).sum(axis=1) / (den * den), 0, 1)
        dist = np.linalg.norm(seg - (a + t[:, None] * ab), axis=1)
        i = int(np.argmax(dist))
        if dist[i] <= eps:
            return [start, end]
        mid = start + 1 + i
        left = _rdp(start, mid)
        right = _rdp(mid, end)
        return left[:-1] + right

    keep = _rdp(0, len(pts) - 1)
    simplified = [points[i] for i in keep]
    if simplified[0] != simplified[-1]:
        simplified.append(simplified[0])
    return simplified


def path_d(points: list[tuple[int, int]]) -> str:
    if not points:
        return ""
    parts = [f"M{points[0][0]} {points[0][1]}"]
    for x, y in points[1:]:
        parts.append(f"L{x} {y}")
    parts.append("Z")
    return "".join(parts)


def assign_names(regions: list[dict]) -> None:
    names = list(DISTRICTS)
    lons = np.array([DISTRICTS[n][0] for n in names])
    lats = np.array([DISTRICTS[n][1] for n in names])
    geo_x = (lons - lons.min()) / (lons.max() - lons.min())
    geo_y = (lats.max() - lats) / (lats.max() - lats.min())
    cxs = np.array([r["cx"] for r in regions], dtype=float)
    cys = np.array([r["cy"] for r in regions], dtype=float)
    img_x = (cxs - cxs.min()) / (cxs.max() - cxs.min())
    img_y = (cys - cys.min()) / (cys.max() - cys.min())
    dx = geo_x[:, None] - img_x[None, :]
    dy = geo_y[:, None] - img_y[None, :]
    cost = np.hypot(dx, dy)
    n = len(names)
    used_r: set[int] = set()
    used_c: set[int] = set()
    assign = [-1] * n
    order = sorted(((cost[i, j], i, j) for i in range(n) for j in range(n)))
    for _, i, j in order:
        if i in used_r or j in used_c:
            continue
        assign[i] = j
        used_r.add(i)
        used_c.add(j)
    improved = True
    while improved:
        improved = False
        for i in range(n):
            for k in range(i + 1, n):
                j, l = assign[i], assign[k]
                if cost[i, l] + cost[k, j] + 1e-9 < cost[i, j] + cost[k, l]:
                    assign[i], assign[k] = l, j
                    improved = True
    for i, j in enumerate(assign):
        regions[j]["name"] = names[i]
        regions[j]["match"] = float(cost[i, j])


def main() -> None:
    gray = np.array(Image.open(SRC).convert("L"))
    h, w = gray.shape
    wall = gray < 210
    wall = dilate(wall, 1)
    open_mask = ~wall
    seeds = []
    for x in range(w):
        seeds.append((0, x))
        seeds.append((h - 1, x))
    for y in range(h):
        seeds.append((y, 0))
        seeds.append((y, w - 1))
    exterior = flood(open_mask, seeds)
    interior = open_mask & ~exterior
    blobs = components(interior, min_area=500)
    print(f"image {w}x{h} interior blobs={len(blobs)} areas={[int(b.sum()) for b in blobs[:50]]}")
    # Largest white region is the page background trapped inside the map frame.
    if len(blobs) >= 2 and blobs[0].sum() > blobs[1].sum() * 2:
        blobs = blobs[1:]
    if len(blobs) < 38:
        raise SystemExit(f"expected at least 38 districts, got {len(blobs)}")
    blobs = blobs[:38]
    regions = []
    for blob in blobs:
        ys, xs = np.where(blob)
        path = rdp(trace_outer(blob), eps=1.8)
        regions.append(
            {
                "cx": float(xs.mean()),
                "cy": float(ys.mean()),
                "area": int(blob.sum()),
                "d": path_d(path),
                "blob": blob,
            }
        )
    assign_names(regions)
    payload = {
        "width": w,
        "height": h,
        "districts": [
            {
                "name": r["name"],
                "cx": round(r["cx"], 1),
                "cy": round(r["cy"], 1),
                "fs": round(max(13, min(20, 11 + r["area"] ** 0.5 / 20)), 1),
                "d": r["d"],
            }
            for r in sorted(regions, key=lambda item: item["name"])
        ],
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, separators=(",", ":")))
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    wipe_labels(gray, regions).save(OUT_PNG)
    for r in sorted(regions, key=lambda item: item["name"]):
        print(f"{r['name']:16} match={r['match']:.3f} area={r['area']:6d} cx={r['cx']:.0f} cy={r['cy']:.0f}")
    print("wrote", OUT_JSON, "bytes", OUT_JSON.stat().st_size)
    print("wrote", OUT_PNG)


if __name__ == "__main__":
    main()
