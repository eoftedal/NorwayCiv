"""Industry specialisation ("districts") for City View, from SSB workplace employment per kommune."""

import json

from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["ssb_employment", "cities.json"]
PRODUCES = ["districts.json"]

# District catalogue over SSB's 17 SIC2007 groups (keys as in ssb_employment). "naics" is the inherited field name.
CATALOG = [
    {"id": "campus", "name": "Campus", "icon": "d-campus", "color": "#4a7bd0", "naics": ["education", "information", "professional"],
     "sub": {"education": "Education", "information": "Tech & media", "professional": "Professional & scientific"},
     "badge": {"id": "scientific", "label": "Knowledge city", "labels": {"education": "University town", "information": "Tech city", "professional": "Consulting city"}},
     "description": "Education, information and communication, and professional and scientific services."},
    {"id": "commercial_hub", "name": "Commercial hub", "icon": "d-commercial-hub", "color": "#c49a3a", "naics": ["finance"],
     "sub": {"finance": "Finance and insurance"}, "badge": {"id": "commercial", "label": "Finance city", "labels": {}}, "description": "Finance and insurance."},
    {"id": "industrial_zone", "name": "Industrial zone", "icon": "d-industrial-zone", "color": "#8a6a4a", "naics": ["manufacturing", "mining"],
     "sub": {"manufacturing": "Manufacturing", "mining": "Oil, gas & mining"},
     "badge": {"id": "industrial", "label": "Factory town", "labels": {"mining": "Oil town", "manufacturing": "Factory town"}},
     "description": "Manufacturing, mining, and oil and gas extraction and its services."},
    {"id": "harbor", "name": "Harbor", "icon": "d-harbor", "color": "#2f6f9a", "naics": ["transportation"],
     "sub": {"transportation": "Shipping & transport"}, "badge": {"id": "maritime", "label": "Transport hub", "labels": {}},
     "description": "Transport and storage: shipping, ports, rail, road and air."},
    {"id": "theater_square", "name": "Theater square", "icon": "d-theater-square", "color": "#9c4a86", "naics": ["arts"],
     "sub": {"arts": "Arts, recreation & other services"}, "badge": {"id": "cultural", "label": "Arts town", "labels": {}},
     "description": "Arts, entertainment, recreation and other services."},
    {"id": "entertainment_complex", "name": "Entertainment complex", "icon": "d-entertainment-complex", "color": "#d06a3a", "naics": ["accommodation"],
     "sub": {"accommodation": "Hotels & restaurants"}, "badge": {"id": "entertainment", "label": "Tourist town", "labels": {}},
     "description": "Accommodation and food services."},
    {"id": "government_plaza", "name": "Government plaza", "icon": "d-government-plaza", "color": "#667a8a", "naics": ["public_admin"],
     "sub": {"public_admin": "Public administration & defence"}, "badge": {"id": "governmental", "label": "Government town", "labels": {}},
     "description": "Public administration and defence."},
    {"id": "aqueduct", "name": "Aqueduct & dam", "icon": "d-aqueduct", "color": "#3a8a9c", "naics": ["utilities"],
     "sub": {"utilities": "Power, water & waste"}, "badge": {"id": "utility", "label": "Power town", "labels": {}},
     "description": "Electricity (largely hydropower), water supply and waste management."},
]
RULE = {"min_lq": 1.25, "min_jobs": 200, "min_share": 0.02, "max_per_city": 5, "badge_lq": 2.0, "badge_share": 0.05,
        "text": "A district appears when its industries have at least 1.25 times the national share of jobs and either 200 jobs or 2% of the kommune's jobs."}


def city_row(rows, nat, industries):
    total, ntotal = rows.get("total") or 0, nat.get("total") or 0
    if not total or not ntotal:
        return None
    top = []
    for code in industries:
        emp, nemp = rows.get(code) or 0, nat.get(code) or 0
        if emp >= 100 and nemp:
            top.append({"naics": code, "emp": round(emp), "lq": round(emp / total / (nemp / ntotal), 2), "avg_pay": None,
                        "oty_pct": None, "suppressed": 0, "lower_bound": False})
    top.sort(key=lambda x: -x["lq"])
    districts = []
    for cat in CATALOG:
        emp = sum(rows.get(c) or 0 for c in cat["naics"])
        nemp = sum(nat.get(c) or 0 for c in cat["naics"])
        if emp <= 0 or nemp <= 0:
            continue
        share = emp / total
        lq = share / (nemp / ntotal)
        subs = sorted(((rows.get(c) or 0) / total / ((nat.get(c) or 0) / ntotal), c, rows.get(c) or 0)
                      for c in cat["naics"] if (rows.get(c) or 0) > 0 and (nat.get(c) or 0) > 0)
        slq, sub, semp = subs[-1] if subs else (None, None, None)
        if lq >= RULE["min_lq"] and (emp >= RULE["min_jobs"] or share >= RULE["min_share"]):
            districts.append({"id": cat["id"], "lq": round(lq, 2), "emp": round(emp), "share": round(share, 4), "avg_pay": None,
                              "sub": sub, "sub_lq": round(slq, 2) if slq else None, "sub_emp": round(semp) if semp else None,
                              "sub_lower_bound": False, "via": "broad", "strength": round(emp - emp / lq), "suppressed": 0, "lower_bound": False})
    districts.sort(key=lambda d: -d["strength"])
    districts = districts[: RULE["max_per_city"]]
    badge = None
    for d in sorted(districts, key=lambda d: not (d["lq"] >= RULE["badge_lq"] and d["share"] >= RULE["badge_share"])):
        if not (d["lq"] >= RULE["badge_lq"] and d["share"] >= RULE["badge_share"]):
            break
        cat = next(c for c in CATALOG if c["id"] == d["id"])
        label = cat["badge"]["labels"].get(d["sub"], cat["badge"]["label"]) if d["sub"] and (d["sub_lq"] or 0) >= RULE["badge_lq"] else cat["badge"]["label"]
        badge = {"id": cat["badge"]["id"], "label": label, "district": d["id"], "basis": "ssb",
                 "text": f"{cat['name']}: {d['lq']:.1f}× the national share of jobs"}
        break
    return {"emp": round(total), "avg_pay": None, "top": top[:8], "districts": districts, "badge": badge}


def build():
    emp = load_interim("ssb_employment")
    industries = {k: v for k, v in emp["industries"].items() if k != "unspecified"}
    nat = emp["workplace"]["0"]
    ids = [c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())]
    cities = {i: city_row(emp["workplace"].get(i, {}), nat, industries) for i in ids}
    write_web("districts.json", {
        "version": 1, "vintage": f"SSB employment by place of work, 4th quarter {emp['year']}", "year": emp["year"], "sources": ["ssb_employment"],
        "rule": RULE, "catalog": CATALOG,
        "industries": {k: {"title": v, "us_emp": round(nat.get(k) or 0)} for k, v in industries.items()},
        "national": {"emp": round(nat.get("total") or 0), "avg_pay": None}, "cities": cities, "counties": {},
    })
    badges = sum(1 for c in cities.values() if c and c["badge"])
    print(f"    {len(cities)} cities, {badges} with a city-type badge")


def check(web_dir):
    p = web_dir / "districts.json"
    if not p.exists():
        return [("NOTE", "districts.json missing (optional layer)")]
    d = json.loads(p.read_text())
    ids = [c["id"] for c in json.loads((web_dir / "cities.json").read_text())]
    cities = d.get("cities") or {}
    missing = [i for i in ids if i not in cities]
    bad = [cid for cid, row in cities.items() if row is not None and not (isinstance(row.get("districts"), list) and isinstance(row.get("top"), list))]
    if missing or bad:
        return [("FAIL", f"districts.json: missing {missing[:5]}, malformed {bad[:5]}")]
    return [("PASS", f"districts.json: {sum(v is not None for v in cities.values())}/{len(ids)} cities")]
