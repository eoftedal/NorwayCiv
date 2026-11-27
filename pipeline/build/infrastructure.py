"""Transport tile improvements: schematic road and rail links plus real airports and ports."""

from __future__ import annotations

import json
import math
import re
import unicodedata

from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from .sites import Locator

REQUIRES = ["_world", "no_boundaries", "no_transport", "cities.json"]
PRODUCES = ["infrastructure.json"]

ROAD_CLASSES = [{"id": "motorway", "name": "European route / motorway"}, {"id": "major", "name": "Major road"}]
RAIL_TIERS = [{"id": "main", "name": "Main line"}, {"id": "secondary", "name": "Secondary line"}]
HUBS = {"L": "Large hub", "M": "Medium hub", "S": "Small hub", "N": "Regional airport"}
# Port names in SSB's cargo statistics that are not a Natural Earth port or a kommune name -> the kommune they are in.
PORT_ALIASES = {"egersund": "eigersund", "kinsarvik": "ullensvang", "maloy": "kinn", "sylte": "fjord", "helgeland havn": "rana",
                "evenestangen": "evenes", "steinesjoen": "bo", "myre oksnes": "oksnes", "risoyhamn": "andoy", "dyroyhavn": "dyroy",
                "lyngseidet": "lyngen", "honningsvag": "nordkapp", "grenland": "porsgrunn", "borg": "fredrikstad", "karmsund": "haugesund",
                "mongstad": "alver", "karsto": "tysvaer", "slagentangen": "tonsberg", "sture": "oygarden", "kollsnes": "oygarden",
                "melkoya": "hammerfest"}


def port_candidates(label):
    """Names to try for a port label like "Listerhavnene (Farsund and Lyngdal)": the label, its parenthesis and their parts."""
    base = re.sub(r"\s*\([^)]*\)", "", label).strip()
    names = [base] + re.findall(r"\(([^)]*)\)", label)
    out = []
    for n in names:
        for part in [n] + re.split(r" and |,|/", n):
            k = norm(part)
            out += [k, PORT_ALIASES.get(k)]
    return [k for k in out if k]


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").replace("ø", "o").replace("Ø", "O").replace("æ", "ae").replace("Æ", "Ae"))
    s = s.encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def road_class(p):
    if p.get("level") == "E" or (p.get("type") == "Major Highway" and (p.get("scalerank") or 99) <= 5):
        return 0
    if p.get("type") in {"Major Highway", "Secondary Highway", "Beltway"} and (p.get("scalerank") or 99) <= 8:
        return 1
    return None


def rail_tier(p):
    rank = p.get("scalerank") or 99
    return 0 if rank <= 6 else 1 if rank <= 9 else None


def projected_samples(line, proj, step_km=1.0):
    pts = [proj(lon, lat) for lon, lat in line]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / step_km))
        for k in range(n):
            t = k / n
            yield x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
    if pts:
        yield pts[-1]


def rasterize(rows, choose, proj, grid, world, named=False):
    """Polylines → unique links between neighbouring hexes, sampled every 1 km (well under the hex radius)."""
    best, names = {}, {}
    for row in rows:
        cls = choose(row["properties"])
        if cls is None:
            continue
        cells = []
        for x, y in projected_samples(row["line"], proj):
            cell = grid.cell_at(x, y)
            if cell >= 0 and (not cells or cells[-1] != cell):
                cells.append(cell)
        for a, b in zip(cells, cells[1:]):
            if b not in grid.neighbours(a):
                continue
            oa, ob = world["owner"][a], world["owner"][b]
            if (oa < 0 and ob < 0) or oa == -2 or ob == -2:
                continue
            key = (min(a, b), max(a, b))
            if key not in best or cls < best[key]:
                best[key] = cls
                p = row["properties"]
                names[key] = (str(p.get("name") or p.get("label") or "").strip() or None) if named else None
    return [[a, b, cls] + ([names[(a, b)]] if names.get((a, b)) else []) for (a, b), cls in sorted(best.items())]


def hub(pax):
    if pax is None:
        return None
    return "L" if pax >= 10_000_000 else "M" if pax >= 2_000_000 else "S" if pax >= 500_000 else "N"


def build():
    world = load_interim("_world")
    bounds = load_interim("no_boundaries")
    trans = load_interim("no_transport")
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    loc = Locator(world, bounds, {c["id"] for c in cities})
    city_by_id = {c["id"]: c for c in cities}
    year = trans["year"]

    roads = rasterize(trans["roads"], road_class, loc.proj, loc.grid, world, named=True)
    rail = rasterize(trans["rail"], rail_tier, loc.proj, loc.grid, world)

    by_ident = {a["ident"]: a for a in trans["airports"]}
    airports = []
    for ident, years in trans["air_passengers"].items():
        base = by_ident.get(ident)
        pax = years.get(str(year)) or years.get(str(year - 1))
        y = year if years.get(str(year)) else year - 1
        if not base or not pax or pax < 20_000:
            continue
        name = trans["airport_labels"].get(ident) or base["name"]
        airports.append({
            "id": base.get("iata") or ident, "name": name,
            "city": base.get("municipality"), "hub": hub(pax), "enplanements": round(pax),
            "enplanements_prev": round(years[str(y - 1)]) if years.get(str(y - 1)) else None,
            "cargo_lbs": None, "year": y, **loc.geo(base["lon"], base["lat"]),
        })
    airports.sort(key=lambda a: -a["enplanements"])

    ne_by_name = {norm(p["name"]): p for p in trans["ne_ports"] if p.get("name")}
    kom_by_name = {norm(form): k for k in bounds["counties"] for form in k["official"].split(" - ")}
    ports = []
    for code, years in trans["port_tons"].items():
        tons = years.get(str(year)) or years.get(str(year - 1))
        if not tons:
            continue
        label = trans["port_labels"].get(code, code)
        base = re.sub(r"\s*\([^)]*\)", "", label).strip()
        point = k = None
        for n in port_candidates(label):
            point = point or ne_by_name.get(n)
            k = k or kom_by_name.get(n)
        if point:
            lon, lat = point["lon"], point["lat"]
        elif k:
            # The kommune's town position (cities.json) rather than its interior point, which can be far inland.
            city = city_by_id.get(k["geoid"])
            lon, lat = loc.proj.inverse(city["x"], city["y"]) if city else (k["lon"], k["lat"])
        else:
            print(f"    ! port without position: {label}")
            continue
        ports.append({"id": code.removeprefix("NO_"), "name": base, "type": "coastal", "rank": 0, "tons": round(tons),
                      "domestic": None, "foreign": None, "imports": None, "exports": None,
                      "year": year if years.get(str(year)) else year - 1, **loc.geo(lon, lat)})
    ports.sort(key=lambda p: -p["tons"])
    for rank, p in enumerate(ports, 1):
        p["rank"] = rank

    write_web("infrastructure.json", {
        "version": 1,
        "vintage": {"roads": "Natural Earth v5.1.2 (1:10m)", "rail": "Natural Earth v5.1.2 (1:10m)",
                    "ports": f"SSB table 10916, {year}", "airports": f"SSB table 08507, {year}; OurAirports positions"},
        "sources": ["no_transport"],
        "rules": {
            "roads": "Natural Earth European routes and the most prominent highways form class 0; other major and secondary highways at "
                     "scale rank 8 or better form class 1. Geometry is schematic map art, not a complete road inventory.",
            "rail": "Natural Earth railways at scale rank 6 or better are main lines, the rest down to rank 9 secondary lines.",
            "ports": "Ports in SSB's annual cargo survey (tonnes loaded and unloaded), positioned by Natural Earth or their namesake kommune. "
                     "Several large Norwegian ports are offshore oil and gas terminals.",
            "airports": "Airports with at least 20,000 passengers (arriving plus departing, all commercial flights) in SSB's statistics. Hub letters are display-size buckets: ≥10 M, ≥2 M, ≥0.5 M passengers.",
        },
        "road_classes": ROAD_CLASSES, "rail_tiers": RAIL_TIERS, "hubs": HUBS,
        "roads": roads, "rail": rail, "ports": ports, "airports": airports, "stations": [],
    })
    print(f"    roads {len(roads)}, rail {len(rail)}, ports {len(ports)}, airports {len(airports)}")
