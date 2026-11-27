"""Norwegian fylker (counties) and kommuner (municipalities), 2024 division.

Kartverket's administrative units, as simplified and coastline-clipped GeoJSON from the
robhop/fylker-og-kommuner repository, pinned to a commit so the content cannot change.
"""

from __future__ import annotations

import json
import math
from datetime import date

from ..core.geo import Albers, Shape, geojson_rings
from ..core.source import Source, SourceInfo

COMMIT = "ae8782500090144c2b74d6bb2a89365a7ff2236d"
BASE = f"https://raw.githubusercontent.com/robhop/fylker-og-kommuner/{COMMIT}"
FILES = {"fylker": "Fylker-M.geojson", "kommuner": "Kommuner-M.geojson"}
# Current official names and codes: SSB's KLASS classifications of fylker (104) and kommuner (131) on the fetch date.
KLASS = "https://data.ssb.no/api/klass/v1/classifications/{id}/codesAt.json?date={date}"

# Short display codes for the 15 fylker of the 2024 division.
FYLKE_ABBR = {
    "03": "OSL", "11": "ROG", "15": "MRO", "18": "NLD", "31": "ØST", "32": "AKH", "33": "BUS", "34": "INN",
    "39": "VFO", "40": "TEL", "42": "AGD", "46": "VLD", "50": "TRØ", "55": "TRO", "56": "FIN",
}


def short_name(official: str) -> str:
    """First form of an official multilingual name ("Trondheim - Tråante" -> "Trondheim").

    Kommuner in the Sámi administrative area list their names in Norwegian, Sámi and Kven in the order the
    kommune chose; the first form is the primary one. The full official name is kept as `official`.
    """
    return official.split(" - ")[0].strip()


def ring_area_centroid(ring, proj):
    """Signed area (km²) and centroid of a lon/lat ring, computed in the equal-area projection."""
    pts = [proj(lon, lat) for lon, lat in ring]
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    a /= 2
    if abs(a) < 1e-12:
        return 0.0, pts[0]
    return a, (cx / (6 * a), cy / (6 * a))


def interior_point(rings, proj):
    """A point inside the largest ring: its centroid when inside, else the nearest interior lattice point."""
    best = max(rings, key=lambda r: abs(ring_area_centroid(r, proj)[0]))
    _, (cx, cy) = ring_area_centroid(best, proj)
    shape = Shape([[proj(lon, lat) for lon, lat in r] for r in rings])
    if shape.contains(cx, cy):
        return proj.inverse(cx, cy)
    x0, y0, x1, y1 = shape.bbox
    step = max((x1 - x0), (y1 - y0)) / 60 or 0.1
    cand = []
    y = y0 + step / 2
    while y < y1:
        x = x0 + step / 2
        while x < x1:
            if shape.contains(x, y):
                cand.append((x, y))
            x += step
        y += step
    if not cand:
        return proj.inverse(cx, cy)
    x, y = min(cand, key=lambda p: math.dist(p, (cx, cy)))
    return proj.inverse(x, y)


class NorwegianBoundaries(Source):
    info = SourceInfo(
        id="no_boundaries",
        title="Fylker og kommuner (Norwegian counties and municipalities)",
        publisher="Kartverket, simplified by robhop/fylker-og-kommuner",
        homepage="https://github.com/robhop/fylker-og-kommuner",
        license="CC BY 4.0 (Kartverket)",
        description="Outlines of the 15 fylker and 357 kommuner in force since 2024 (Kartverket), with current official names and "
        "codes from SSB's KLASS classifications 104 and 131, checked to match. Outlines are clipped to the coastline "
        f"and simplified (medium quality). Pinned to commit {COMMIT[:7]}. Kommune land area and an interior "
        "reference point are computed from these outlines in the map's equal-area projection.",
        used_for=["Map land and borders", "Fylke and kommune lookup", "Kommune land area"],
    )

    def fetch(self, force=False):
        for name in FILES.values():
            self.download(f"{BASE}/{name}", f"{COMMIT[:7]}/{name}", force=force)
        today = date.today().isoformat()
        for key, cid in (("fylker", 104), ("kommuner", 131)):
            self.download(KLASS.format(id=cid, date=today), f"klass_{key}.json", force=force)

    def _current(self, key):
        """{code: official name} in force on the fetch date, without SSB's 'unknown' codes."""
        with open(self.raw_dir / f"klass_{key}.json", encoding="utf-8") as f:
            return {c["code"]: c["name"] for c in json.load(f)["codes"] if c["code"] not in ("99", "9999")}

    def _features(self, key):
        with open(self.raw_dir / COMMIT[:7] / FILES[key], encoding="utf-8") as f:
            return json.load(f)["features"]

    def process(self):
        proj = Albers()
        fylker, kommuner = self._current("fylker"), self._current("kommuner")
        states = []
        for f in self._features("fylker"):
            p = f["properties"]
            states.append({
                "fips": p["fylkesnummer"], "abbr": FYLKE_ABBR[p["fylkesnummer"]],
                "name": short_name(fylker[p["fylkesnummer"]]), "official": fylker[p["fylkesnummer"]],
                "rings": geojson_rings(f["geometry"]),
            })
        counties = []
        for f in self._features("kommuner"):
            p = f["properties"]
            rings = geojson_rings(f["geometry"])
            # Outer rings are counter-clockwise in RFC 7946 and holes clockwise, so the signed sum is the net area.
            area = abs(sum(ring_area_centroid(r, proj)[0] for r in rings))
            lon, lat = interior_point(rings, proj)
            counties.append({
                "geoid": p["kommunenummer"], "name": short_name(kommuner[p["kommunenummer"]]), "official": kommuner[p["kommunenummer"]],
                "state_fips": p["kommunenummer"][:2],
                "area_km2": round(area, 1), "lon": round(lon, 5), "lat": round(lat, 5), "rings": rings,
            })
        # The outlines must describe exactly the current division; a reform since the extract would show up here.
        for what, have, want in (("fylker", {s["fips"] for s in states}, set(fylker)), ("kommuner", {c["geoid"] for c in counties}, set(kommuner))):
            if have != want:
                raise RuntimeError(f"{what} outlines do not match the current KLASS division: "
                                   f"missing {sorted(want - have)}, retired {sorted(have - want)}")
        print(f"    {len(states)} fylker, {len(counties)} kommuner (codes match the current KLASS division)")
        return {
            "vintage": "Kartverket administrative units, 2024 division",
            "_files": [f"{COMMIT[:7]}/{n}" for n in FILES.values()] + ["klass_fylker.json", "klass_kommuner.json"],
            "states": sorted(states, key=lambda s: s["name"]),
            "counties": sorted(counties, key=lambda c: c["geoid"]),
        }
