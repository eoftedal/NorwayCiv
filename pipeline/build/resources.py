"""Energy resources on the map: hydropower, pumped storage and wind (NVE) and offshore oil and gas fields (Sodir)."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict

from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from .sites import Locator

REQUIRES = ["_world", "no_boundaries", "nve_energy", "sodir_fields", "cities.json", "states.json"]
PRODUCES = ["resources.json"]

MIN_HYDRO_MW = 100  # per kommune
MIN_PUMPED_MW = 50
MIN_WIND_MW = 50  # per wind farm

TYPES = [
    {"id": "hydro", "name": "Hydropower", "category": "energy", "emoji": "💧", "icon": "r-hydro", "color": "#3fa7d6", "unit": "MW", "source": "nve_energy",
     "description": f"Hydropower plants in operation, summed per kommune, where the kommune total is at least {MIN_HYDRO_MW} MW maximum output."},
    {"id": "pumped_storage", "name": "Pumped storage", "category": "energy", "emoji": "🔋", "icon": "r-pumped-storage", "color": "#2f7fb8", "unit": "MW", "source": "nve_energy",
     "description": f"Pumped-storage hydropower plants in operation of at least {MIN_PUMPED_MW} MW."},
    {"id": "wind", "name": "Wind farm", "category": "energy", "emoji": "🌬️", "icon": "r-wind", "color": "#9fd8cb", "unit": "MW", "source": "nve_energy",
     "description": f"Onshore wind farms in operation of at least {MIN_WIND_MW} MW installed capacity, placed at their kommune."},
    {"id": "oil", "name": "Oil field", "category": "energy", "emoji": "🛢️", "icon": "r-oil", "color": "#3b3b3b", "unit": "MSm³ o.e.", "source": "sodir_fields",
     "description": "Producing offshore fields whose hydrocarbons are mainly oil; value is the year's saleable production in million standard cubic metres of oil equivalents."},
    {"id": "gas", "name": "Gas field", "category": "energy", "emoji": "🔥", "icon": "r-gas", "color": "#f08a24", "unit": "MSm³ o.e.", "source": "sodir_fields",
     "description": "Producing offshore fields whose hydrocarbons are mainly gas or gas/condensate; value is the year's saleable production in million standard cubic metres of oil equivalents."},
]


def build():
    world = load_interim("_world")
    bounds = load_interim("no_boundaries")
    nve = load_interim("nve_energy")
    sodir = load_interim("sodir_fields")
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    loc = Locator(world, bounds, {c["id"] for c in cities})
    kom = loc.by_code
    by_name = {}
    for k in bounds["counties"]:
        for form in k["official"].split(" - "):  # every official language form ("Hábmer - Hamarøy")
            by_name.setdefault(re.sub(r"\s*\([^)]*\)", "", form).strip().lower(), []).append(k)  # "Våler (Innlandet)" -> "våler"
    fylke_by_name = {s["name"].lower(): s["fips"] for s in bounds["states"]}
    items = []

    def kommune_item(type_id, name, code, value, detail):
        lon, lat = loc.kommune_point(code)
        g = loc.geo(lon, lat, kommune=code)
        items.append({"type": type_id, "name": name, **{k: g[k] for k in ("x", "y", "cell")}, "value": round(value),
                      "detail": detail, "state": g["state"], "aav": g["aav"]})

    hydro = defaultdict(list)
    missing = Counter()
    for h in nve["hydro"]:
        if h["kommune"] not in kom:
            missing[h["kommune"]] += 1
            continue
        if h["pumped"]:
            if h["mw"] >= MIN_PUMPED_MW:
                kommune_item("pumped_storage", h["name"], h["kommune"], h["mw"],
                             f"Pumped-storage plant in {kom[h['kommune']]['name']}, {h['owner']}, in operation since {h['year']}.")
            continue
        hydro[h["kommune"]].append(h)
    for code, plants in hydro.items():
        mw = sum(p["mw"] for p in plants)
        if mw < MIN_HYDRO_MW:
            continue
        top = max(plants, key=lambda p: p["mw"])
        gwh = sum(p["gwh"] or 0 for p in plants)
        name = top["name"] if top["mw"] >= mw * 0.5 else f"{kom[code]['name']} hydropower"
        detail = (f"{len(plants)} plant{'s' if len(plants) != 1 else ''} in {kom[code]['name']}, mean production {gwh:,.0f} GWh/year (1991–2020); "
                  f"largest: {top['name']} ({top['mw']:,.0f} MW, {top['owner']}).")
        kommune_item("hydro", name, code, mw, detail)
    if missing:
        print(f"    ! hydro plants with unknown kommune codes: {dict(missing)}")

    for w in nve["wind"]:
        if w["mw"] < MIN_WIND_MW:
            continue
        # Wind farms spanning several kommuner list them all ("Heim, Orkland"); place them in the first.
        first = re.split(r",| – | - ", w["kommune_name"] or "")[0]
        cands = by_name.get(re.sub(r"\s*\([^)]*\)", "", first).strip().lower(), [])
        fips = fylke_by_name.get((w["fylke_name"] or "").split(" - ")[0].lower())
        cands = [k for k in cands if k["state_fips"] == fips] or cands
        if not cands:
            print(f"    ! wind farm {w['name']}: kommune {w['kommune_name']} not found")
            continue
        kommune_item("wind", w["name"], cands[0]["geoid"], w["mw"],
                     f"{w['turbines']} turbines in {cands[0]['name']}, normal production {w['gwh'] or 0:,.0f} GWh/year; {w['owner']}; first phase {w['year']}.")

    year = sodir["year"]
    for f in sodir["fields"]:
        if f["status"] != "Producing" or not f["production"]:
            continue
        x, y = loc.proj(f["lon"], f["lat"])
        cell = loc.grid.cell_at(x, y)
        if cell < 0:
            continue  # beyond the map frame (e.g. the far Barents Sea)
        kind = "oil" if (f["hc"] or "").startswith("OIL") else "gas"
        items.append({"type": kind, "name": f["name"], "x": round(x, 1), "y": round(y, 1), "cell": cell, "value": round(f["production"], 2),
                      "detail": f"{f['hc'].title()} field in the {f['area']}, operated by {f['operator']}; discovered {f['discovered']}; "
                                f"{f['production']:.2f} million Sm³ o.e. sold in {year}.",
                      "state": None, "aav": None})

    order = {t["id"]: n for n, t in enumerate(TYPES)}
    items.sort(key=lambda i: (order[i["type"]], -(i["value"] or 0), i["name"]))
    national, states = {}, defaultdict(dict)
    for t in TYPES:
        subset = [i for i in items if i["type"] == t["id"]]
        national[t["id"]] = {"count": len(subset), "value": round(sum(i["value"] or 0 for i in subset), 1), "unit": t["unit"]}
        by_state = defaultdict(list)
        for i in subset:
            if i["state"]:
                by_state[i["state"]].append(i)
        for st, arr in by_state.items():
            states[st][t["id"]] = {"count": len(arr), "value": round(sum(i["value"] or 0 for i in arr)), "unit": t["unit"]}

    states_doc = json.loads((WEB_DATA / "states.json").read_text())
    for st in states_doc:
        summary = {k: v for k, v in states.get(st["abbr"], {}).items() if v["unit"] == "MW"}
        by_type = {k: v["value"] for k, v in summary.items()}
        st["energy"] = {"unit": "MW", "by_type": by_type, "sites": {k: v["count"] for k, v in summary.items()}, "total": sum(by_type.values()),
                        "note": "Mapped hydro and wind sites meeting the capacity thresholds; zero means no mapped site, not missing data."}
    write_web("states.json", states_doc)
    # resources.json is the declared output and must be written last (states.json is also an input here).
    write_web("resources.json", {
        "types": TYPES, "items": items,
        "summary": {"note": "Totals cover only mapped sites meeting each type's threshold. Offshore fields are on the continental shelf, outside any county.",
                    "national": national, "states": dict(states)},
    })
    print("    " + ", ".join(f"{t}: {v['count']}" for t, v in national.items()))
