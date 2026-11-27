"""Citizen mix for City View, from SSB register statistics per kommune."""

import json

from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["ssb_population", "ssb_employment", "ssb_education", "ssb_immigration", "cities.json"]
PRODUCES = ["citizens.json"]

FIGURES = {"workforce": 20, "age": 10, "education": 10, "nativity": 10}

# Keys are the City View's figure kinds (see web/js/render/art/people.js); labels say what they are here:
# employed residents grouped by the industry they work in (SSB publishes industry, not occupation, per kommune).
WORKFORCE = {
    "farmer": (["agriculture"], "Agriculture, forestry & fishing"),
    "maker": (["manufacturing", "mining", "utilities"], "Industry, oil & energy"),
    "builder": (["construction"], "Construction"),
    "service": (["retail", "transportation", "accommodation", "admin", "arts"], "Trade, transport & services"),
    "engineer": (["information", "professional"], "Tech, property & professional services"),
    "executive": (["finance"], "Finance & insurance"),
    "clerk": (["public_admin"], "Public administration"),
    "scholar": (["education"], "Education"),
    "healer": (["health"], "Health & social work"),
}
GROUPS = {
    "workforce": [{"key": k, "label": label} for k, (_i, label) in WORKFORCE.items()],
    "age": [{"key": "child", "label": "Under 18"}, {"key": "young", "label": "18–29"}, {"key": "midlife", "label": "30–66"},
            {"key": "elder", "label": "67 or older"}],
    "education": [{"key": "less_than_hs", "label": "Basic school (grunnskole)"}, {"key": "high_school", "label": "Upper secondary (videregående)"},
                  {"key": "some_college", "label": "Vocational college (fagskole)"}, {"key": "bachelors", "label": "University, up to 4 years"},
                  {"key": "graduate", "label": "University, over 4 years"}],
    "nativity": [{"key": "born_in_state", "label": "No immigrant background"}, {"key": "native_abroad", "label": "Norwegian-born to immigrant parents"},
                 {"key": "foreign_born", "label": "Immigrant"}],
}
EDU = {"less_than_hs": "basic", "high_school": "upper_secondary", "some_college": "vocational", "bachelors": "higher_short", "graduate": "higher_long"}


def largest_remainder(counts, keys, n):
    total = sum(counts.get(k, 0) for k in keys)
    if total <= 0:
        return None
    raw = [counts.get(k, 0) / total * n for k in keys]
    out = [int(v) for v in raw]
    for i in sorted(range(len(keys)), key=lambda i: (-(raw[i] - int(raw[i])), i))[: n - sum(out)]:
        out[i] += 1
    return dict(zip(keys, out))


def pack(counts, row, extra=None):
    keys = [g["key"] for g in GROUPS[row]]
    total = sum(counts.get(k, 0) for k in keys)
    if total <= 0:
        return None
    rounded = {k: int(round(counts.get(k, 0))) for k in keys}
    out = {"total": sum(rounded.values()), "counts": rounded, "shares": {k: round(counts.get(k, 0) / total, 4) for k in keys},
           "figures": largest_remainder(counts, keys, FIGURES[row])}
    out.update(extra or {})
    return out


def region_row(code, pop, emp, edu, imm):
    p = pop["regions"].get(code) or {}
    jobs = emp["resident_jobs"].get(code) or {}
    e = edu["regions"].get(code) or {}
    im = imm["regions"].get(code) or {}
    workforce = {k: sum(jobs.get(i) or 0 for i in inds) for k, (inds, _l) in WORKFORCE.items()}
    education = {k: e.get(src) or 0 for k, src in EDU.items()}
    population = p.get("population") or 0
    first, second = im.get("immigrants") or 0, im.get("born_to_immigrants") or 0
    nativity = {"born_in_state": max(0, population - first - second), "native_abroad": second, "foreign_born": first}
    ed_total = sum(education.values())
    return {
        "workforce": pack(workforce, "workforce"),
        "age": pack(p.get("age_bands") or {}, "age"),
        "education": pack(education, "education", {"bachelors_plus": round((education["bachelors"] + education["graduate"]) / ed_total, 4) if ed_total else None}),
        "nativity": pack(nativity, "nativity", {"foreign_born": round(first / population, 4) if population else None}),
    }


def specialists(city, national):
    out = []
    for row_id, groups in GROUPS.items():
        row, nat = city.get(row_id), national.get(row_id)
        if not row or not nat:
            continue
        for g in groups:
            share, base = row["shares"].get(g["key"]), nat["shares"].get(g["key"])
            if share is None or not base or (share < 0.01 and base < 0.01):
                continue
            ratio = share / base
            if ratio >= 1.5 or ratio <= 0.67:
                out.append({"row": row_id, "key": g["key"], "share": round(share, 4), "national": round(base, 4), "ratio": round(ratio, 2)})
    high = sorted((s for s in out if s["ratio"] >= 1.5), key=lambda s: -s["ratio"])[:4]
    low = sorted((s for s in out if s["ratio"] <= 0.67), key=lambda s: s["ratio"])[:2]
    return high + low


def build():
    pop, emp = load_interim("ssb_population"), load_interim("ssb_employment")
    edu, imm = load_interim("ssb_education"), load_interim("ssb_immigration")
    city_ids = [c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())]
    national = region_row("0", pop, emp, edu, imm)
    cities = {}
    for code in city_ids:
        row = region_row(code, pop, emp, edu, imm)
        # Small kommuner have small counts; SSB publishes them unsuppressed, so every kommune is kept.
        row["specialists"] = specialists(row, national)
        row["reliable"] = (pop["regions"].get(code) or {}).get("population", 0) >= 2000
        cities[code] = row
    write_web("citizens.json", {
        "version": 1,
        "vintage": f"SSB population {pop['year']}, employment Q4 {emp['year']}, education {edu['year']}, immigration {imm['year']}",
        "year": pop["year"],
        "sources": ["ssb_population", "ssb_employment", "ssb_education", "ssb_immigration"],
        "figures": FIGURES,
        "rows": {
            "workforce": f"Employed residents (15–74) by the industry they work in, 4th quarter {emp['year']}",
            "age": f"Residents by age band, 1 January {pop['year']}",
            "education": f"Highest completed education of residents aged 16+, {edu['year']} (unknown excluded)",
            "nativity": f"Residents by immigrant background, 1 January {imm['year']}",
        },
        "groups": GROUPS,
        "rule": {"specialist_high": 1.5, "specialist_low": 0.67, "min_share": 0.01, "max_high": 4, "max_low": 2,
                 "text": "Standout citizens are categories at least 1.5 times the national share; underrepresented categories are at most two-thirds of it."},
        "national": national,
        "cities": cities,
    })
    print(f"    {len(cities)} cities")


def check(web_dir):
    path = web_dir / "citizens.json"
    if not path.exists():
        return [("NOTE", "citizens.json missing (optional layer)")]
    data = json.loads(path.read_text())
    city_ids = [c["id"] for c in json.loads((web_dir / "cities.json").read_text())]
    errors = []
    for cid in ["national"] + city_ids:
        row = data["national"] if cid == "national" else (data.get("cities") or {}).get(cid)
        if row is None:
            errors.append(f"{cid}: missing")
            continue
        for row_id, n in FIGURES.items():
            r = row.get(row_id)
            if r is None:
                errors.append(f"{cid}/{row_id}: missing row")
                continue
            if r["total"] != sum(r["counts"].values()) or sum(r["figures"].values()) != n or abs(sum(r["shares"].values()) - 1) > 0.01:
                errors.append(f"{cid}/{row_id}: inconsistent totals, figures or shares")
    if errors:
        return [("FAIL", "citizens.json: " + "; ".join(errors[:4]) + (f" … (+{len(errors) - 4})" if len(errors) > 4 else ""))]
    return [("PASS", f"citizens.json: {len(city_ids)} cities, {len(FIGURES)} rows each, counts and figures consistent")]
