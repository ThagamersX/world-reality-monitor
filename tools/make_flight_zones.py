#!/usr/bin/env python3
"""Makes scanner/flight_zones.json: simplified country borders for the flight watch.

Only needed again when you add a country to the flight watch. The borders come from
Natural Earth (public domain), 1:50 million scale, simplified to keep the file small.

Usage:  python tools/make_flight_zones.py <ne_50m_admin_0_countries.geojson> [ISO3 ...]
Download: https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

DEFAULT = ["IRN", "VEN", "CUB", "PRK", "SYR", "KGD"]
# Parts of a country, cut out by a box (lon_min, lon_max, lat_min, lat_max).
PARTS = {"KGD": ("RUS", "Kaliningrad", (19.0, 23.0, 54.0, 56.0))}
TOLERANCE_DEG = 0.03      # simplification: about 3 km
MIN_RING_AREA = 0.01      # drop tiny islands (square degrees)


def _perp(p, a, b) -> float:
    (x, y), (x1, y1), (x2, y2) = p, a, b
    dx, dy = x2 - x1, y2 - y1
    if dx == dy == 0:
        return ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
    return abs(dy * x - dx * y + x2 * y1 - y2 * x1) / (dx * dx + dy * dy) ** 0.5


def simplify(pts: list, tol: float) -> list:
    """Douglas-Peucker."""
    if len(pts) < 3:
        return pts
    i, dmax = 0, 0.0
    for k in range(1, len(pts) - 1):
        d = _perp(pts[k], pts[0], pts[-1])
        if d > dmax:
            i, dmax = k, d
    if dmax <= tol:
        return [pts[0], pts[-1]]
    return simplify(pts[: i + 1], tol)[:-1] + simplify(pts[i:], tol)


def area(ring: list) -> float:
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]))) / 2


def main() -> int:
    src = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    wanted = sys.argv[2:] or DEFAULT
    out = {"_comment": "Simplified borders (Natural Earth 1:50m, public domain). Made by tools/make_flight_zones.py.",
           "zones": {}}
    jobs = []
    for f in src["features"]:
        a3 = f["properties"]["ADM0_A3"]
        if a3 in wanted:
            jobs.append((a3, f["properties"]["NAME"], f, None))
        for code, (parent, name, box) in PARTS.items():
            if code in wanted and a3 == parent:
                jobs.append((code, name, f, box))
    for code, name, f, box in jobs:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        if box:
            polys = [p for p in polys if all(box[0] <= x <= box[1] and box[2] <= y <= box[3] for x, y in p[0])]
        rings = []
        for poly in polys:
            outer = [tuple(p) for p in poly[0]]
            if area(outer) < MIN_RING_AREA:
                continue
            s = simplify(outer, TOLERANCE_DEG)
            rings.append([[round(x, 3), round(y, 3)] for x, y in s])
        out["zones"][code] = {"name": name, "rings": rings}
        print(f"{code} {name}: {len(rings)} ring(s), {sum(len(r) for r in rings)} points")
    dest = Path(__file__).resolve().parent.parent / "scanner" / "flight_zones.json"
    dest.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"-> {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
