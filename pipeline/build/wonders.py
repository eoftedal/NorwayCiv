"""Wonders: UNESCO World Heritage sites and natural superlatives of mainland Norway."""

from __future__ import annotations

import json

from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from .sites import Locator

REQUIRES = ["_world", "no_boundaries", "unesco", "cities.json"]
PRODUCES = ["wonders.json"]

# Natural superlatives of mainland Norway (each the record holder in its category; reference points are
# approximate centres). Curated: these do not come from a dataset, so the Almanac marks them as such.
SUPERLATIVES = [
    ("galdhopiggen", "Galdhøpiggen", "Highest mountain in Norway and Northern Europe (2,469 m)", 8.3125, 61.6365),
    ("jostedalsbreen", "Jostedalsbreen", "Largest glacier in mainland Europe", 7.00, 61.70),
    ("sognefjorden", "Sognefjorden", "Longest and deepest fjord in Norway (205 km, 1,308 m)", 6.60, 61.10),
    ("mjosa", "Mjøsa", "Largest lake in Norway (365 km²)", 10.80, 60.75),
    ("hornindalsvatnet", "Hornindalsvatnet", "Deepest lake in Europe (514 m)", 6.30, 61.94),
    ("saltstraumen", "Saltstraumen", "One of the world's strongest tidal currents", 14.62, 67.23),
    ("nordkapp", "Nordkapp", "The North Cape, on Norway's northernmost road-accessible coast", 25.78, 71.17),
    ("lindesnes", "Lindesnes", "Southernmost point of mainland Norway", 7.05, 57.98),
]


def build():
    world = load_interim("_world")
    bounds = load_interim("no_boundaries")
    unesco = load_interim("unesco")
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    loc = Locator(world, bounds, {c["id"] for c in cities})

    wonders = []
    for row in unesco["rows"]:
        natural = row["category"] in {"Natural", "Mixed"}
        p = row["points"][0]
        wonders.append({
            "id": f"unesco-{row['id']}", "name": row["name"], "short": row["name"].split(" – ")[0],
            "kind": "natural" if natural else "landmark", "rule": "unesco_natural" if natural else "unesco_cultural", "rank": 0,
            "metrics": {"designated": row["year"], "criteria": row["criteria"], "url": row["url"], "transnational": row["transnational"]},
            "cells": None, "curated": False, **loc.geo(p["lon"], p["lat"]),
        })
    for n, (wid, name, text, lon, lat) in enumerate(SUPERLATIVES, 1):
        wonders.append({"id": f"nature-{wid}", "name": name, "short": name, "kind": "natural", "rule": "superlative", "rank": n,
                        "metrics": {"note": text}, "cells": None, "curated": True, **loc.geo(lon, lat)})
    for rule in ("unesco_natural", "unesco_cultural"):
        for rank, w in enumerate(sorted((w for w in wonders if w["rule"] == rule), key=lambda w: (w["metrics"]["designated"] or 9999, w["name"])), 1):
            w["rank"] = rank
    wonders.sort(key=lambda w: (w["rule"], w["rank"]))
    write_web("wonders.json", {
        "version": 1,
        "vintage": {"unesco": "UNESCO World Heritage List, current XML export"},
        "sources": ["unesco"],
        "rules": [
            {"id": "unesco_natural", "kind": "natural", "kinds": ["natural"], "text": "Natural and mixed UNESCO World Heritage properties in mainland Norway. Ranked by inscription year."},
            {"id": "unesco_cultural", "kind": "landmark", "kinds": ["landmark"], "text": "Cultural UNESCO World Heritage properties in mainland Norway. Serial and transnational properties are shown at one Norwegian component point; ranked by inscription year."},
            {"id": "superlative", "kind": "natural", "kinds": ["natural"], "text": "Curated natural superlatives: the highest mountain, largest glacier, longest fjord, largest and deepest lakes, strongest tidal current and the northern and southern extremes of mainland Norway. Positions are approximate reference points."},
        ],
        "national": {"world_heritage_entries": sum(1 for w in wonders if w["id"].startswith("unesco-"))},
        "wonders": wonders,
    })
    print(f"    {len(wonders)} wonders")
