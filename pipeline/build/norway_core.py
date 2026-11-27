"""Norway core: cities, fylker, national yields, the kommune table and lenses.

Keeps the original usaciv web contracts with Norwegian concepts:
fylke → state, kommune → county, and kommune → city (one banner per kommune; most kommuner are
named after their main town). Employment, population, income and the like are published per
kommune by Statistics Norway, so city values are direct. Value added (the Gold yield) is published
per county in SSB's regional accounts and is allocated to kommuner by workplace employment; the
outputs mark it as an estimate.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, write_web
from ..sources.ssb import carry_forward

REQUIRES = ["_world", "no_boundaries", "natural_earth", "ssb_population", "ssb_employment", "ssb_income",
            "ssb_immigration", "ssb_education", "ssb_regional_accounts", "ssb_election", "ssb_kommune_changes"]
PRODUCES = ["cities.json", "states.json", "nation.json", "counties.json", "lenses.json"]

INDUSTRIES = {
    "agriculture": "Agriculture, forestry & fishing", "mining": "Mining, oil & gas extraction",
    "manufacturing": "Manufacturing", "utilities": "Electricity, water & waste", "construction": "Construction",
    "retail": "Wholesale & retail trade", "transportation": "Transport & storage",
    "accommodation": "Accommodation & food", "information": "Information & communication",
    "finance": "Finance & insurance", "professional": "Real estate, professional, scientific & technical",
    "admin": "Administrative & support services", "public_admin": "Public administration & defence",
    "education": "Education", "health": "Health & social work", "arts": "Arts, recreation & other services",
    "unspecified": "Unspecified",
}

# Value added groups from SSB regional accounts (table 11713), non-overlapping and summing to the total.
GVA_INDUSTRIES = {
    "agriculture": (["pub2X01_02"], "Agriculture & forestry"),
    "fishing": (["pub2X03"], "Fishing & aquaculture"),
    "oil_mining": (["pub2X05", "nr2X06_09"], "Oil, gas & mining"),
    "manufacturing": (["nr23ind"], "Manufacturing"),
    "power_utilities": (["pub2X35", "pub2X36_39"], "Power, water & waste"),
    "construction": (["pub2X41_43"], "Construction"),
    "trade": (["pub2X45_47"], "Wholesale & retail trade"),
    "transport": (["pub2X49B", "pub2X50A", "pub2X49A_52", "pub2X53"], "Transport & shipping"),
    "accommodation": (["pub2X55_56"], "Accommodation & food"),
    "information": (["pub2X58_63"], "Information & communication"),
    "finance": (["pub2X64_66"], "Finance & insurance"),
    "real_estate": (["pub2X68A", "pub2X68B"], "Real estate & housing"),
    "professional_admin": (["pub2X69_75", "pub2X77_82"], "Professional & business services"),
    "public": (["pub2X84", "pub2X85", "pub2X86_88"], "Public administration, education & health"),
    "arts_other": (["pub2X90_97"], "Arts & other services"),
}

# The regional accounts use the 2020–2023 county division. Each current fylke -> the region it was part of.
ACCOUNTS_REGION = {
    "03": "03", "11": "11", "15": "15", "18": "18", "34": "34", "42": "42", "46": "46", "50": "50",
    "31": "30", "32": "30", "33": "30", "39": "38", "40": "38", "55": "54", "56": "54",
}

YIELDS = [
    {"key": "food", "icon": "y-food", "emoji": "🐟", "label": "Food", "color": "#7fbf3f", "unit": "workers", "industries": ["agriculture"],
     "description": "Jobs in agriculture, forestry, fishing and aquaculture (SIC2007 01–03), by place of work."},
    {"key": "production", "icon": "y-production", "emoji": "⚙️", "label": "Production", "color": "#d9823b", "unit": "workers",
     "industries": ["manufacturing", "construction", "mining"],
     "description": "Jobs in manufacturing, construction, and mining and oil and gas extraction (SIC2007 05–33, 41–43), by place of work."},
    {"key": "gold", "icon": "y-gold", "emoji": "💰", "label": "Gold", "color": "#f2c94c", "unit": "nok", "industries": [],
     "description": "Value added at basic prices in current kroner (SSB regional accounts). County totals are allocated to "
                    "kommuner by workplace employment, so kommune values are estimates. Offshore oil and gas on the "
                    "Continental Shelf belongs to no county and is not on the map."},
    {"key": "science", "icon": "y-science", "emoji": "🔬", "label": "Science", "color": "#4fa3e0", "unit": "workers",
     "industries": ["professional", "information"],
     "description": "Jobs in information and communication plus real estate, professional, scientific and technical "
                    "activities (SIC2007 58–63, 68–75), by place of work."},
    {"key": "culture", "icon": "y-culture", "emoji": "🎭", "label": "Culture", "color": "#b07ce0", "unit": "workers", "industries": ["arts"],
     "description": "Jobs in arts, entertainment, recreation and other service activities (SIC2007 90–99), by place of work."},
]

PARTY_NAMES = {"ap": "Labour (Ap)", "frp": "Progress (FrP)", "h": "Conservative (H)", "sp": "Centre (Sp)", "sv": "Socialist Left (SV)",
               "r": "Red (R)", "mdg": "Green (MDG)", "krf": "Christian Democratic (KrF)", "v": "Liberal (V)"}

METRO_MIN = 50000  # a kommune this size or larger counts as a major city (banner size, rankings)


def ratio(num, den, digits=4):
    return round(num / den, digits) if num is not None and den else None


def percentile(vals, p):
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return None
    k = (len(vals) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return vals[lo] if lo == hi else vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


def jobsum(jobs, keys):
    """Sum of the given industries' jobs; None only when every one of them is confidential (null) in SSB's table."""
    vals = [jobs.get(k) for k in keys]
    return None if all(v is None for v in vals) else round(sum(v or 0 for v in vals))


def yields_from(jobs, gold):
    return {
        "food": jobsum(jobs, ["agriculture"]),
        "production": jobsum(jobs, ["manufacturing", "construction", "mining"]),
        "gold": round(gold) if gold is not None else None,
        "science": jobsum(jobs, ["professional", "information"]),
        "culture": jobsum(jobs, ["arts"]),
    }


def build():
    world = load_interim("_world")
    bounds = load_interim("no_boundaries")
    ne = load_interim("natural_earth")
    pop = load_interim("ssb_population")
    emp = load_interim("ssb_employment")
    inc = load_interim("ssb_income")
    imm = load_interim("ssb_immigration")
    edu = load_interim("ssb_education")
    acc = load_interim("ssb_regional_accounts")
    elec = load_interim("ssb_election")
    grid = HexGrid(**world["grid"])
    proj = MapProjection(**world["projection"])
    county_ids = world["counties"]
    state_ids = world["states"]
    kmeta = {c["geoid"]: c for c in bounds["counties"]}
    fylke = {s["fips"]: s for s in bounds["states"]}
    pop_years = pop["years"]
    pop_year = pop["year"]
    # Older population figures sit on the kommune codes of their own year: carry them onto today's kommuner.
    changes = load_interim("ssb_kommune_changes")["changes"]
    carried = {}
    for y in pop_years[:-1]:
        vals = {k: r["series"].get(str(y)) for k, r in pop["regions"].items() if len(k) == 4 and k != "9999" and r["series"].get(str(y))}
        carried[str(y)] = carry_forward(vals, y, changes)

    # --- per-kommune statistics ------------------------------------------------------------------------
    def education_shares(code):
        e = edu["regions"].get(code)
        if not e:
            return None, None
        tot = e.get("total")
        return ratio((e.get("higher_short") or 0) + (e.get("higher_long") or 0), tot), ratio(e.get("higher_long"), tot)

    # Table 08092 has kommune and national rows only: fylke counts are the sum of their kommuner.
    for fips in state_ids:
        votes = Counter()
        for code, row in elec["regions"].items():
            if len(code) == 4 and code[:2] == fips:
                votes.update(row)
        if votes:
            elec["regions"].setdefault(fips, dict(votes))

    def election_shares(code):
        e = elec["regions"].get(code)
        if not e or not e.get("valid"):
            return {}
        return {p: round(e.get(p, 0) / e["valid"], 4) for p in PARTY_NAMES}

    def stats(code):
        p = pop["regions"].get(code, {})
        population = p.get("population")
        series = {y: carried[y].get(code) for y in carried}
        series[str(pop_year)] = population
        w = emp["workplace"].get(code, {})
        jobs = {k: w.get(k) for k in INDUSTRIES}  # None = confidential in SSB's table, not zero
        higher, higher_long = education_shares(code)
        im = imm["regions"].get(code, {})
        first = series.get(str(pop_years[0]))
        return {
            "population": population,
            "pop_series": {y: v for y, v in series.items() if v} or None,
            "growth": round(population / first - 1, 4) if population and first else None,
            "seniors": ratio(p.get("seniors"), population),
            "children": ratio(p.get("children"), population),
            "employed": w.get("total"),
            "jobs": jobs,
            "employed_residents": emp["residents"].get(code),
            "median_income": (inc["regions"].get(code) or {}).get("median_income"),
            "immigrants": round(im["immigrants_share"], 4) if im.get("immigrants_share") is not None else None,
            "born_to_immigrants": round(im["born_to_immigrants_share"], 4) if im.get("born_to_immigrants_share") is not None else None,
            "higher_education": higher, "higher_education_long": higher_long,
            "election": election_shares(code),
        }

    kom = {code: stats(code) for code in county_ids}

    def region_shares(code):
        """Seniors, immigrants, higher education and 2025 votes for a fylke ("03") or the whole country ("0")."""
        p = pop["regions"].get(code, {})
        higher, _ = education_shares(code)
        im = imm["regions"].get(code, {})
        return {"seniors": ratio(p.get("seniors"), p.get("population")), "children": ratio(p.get("children"), p.get("population")),
                "immigrants": round(im["immigrants_share"], 4) if im.get("immigrants_share") is not None else None,
                "higher_education": higher, "votes": election_shares(code) or None}
    missing_pop = [c for c in county_ids if not kom[c]["population"]]
    if missing_pop:
        print(f"    ! kommuner without population: {missing_pop}")

    # --- value added: county accounts -> kommuner by workplace employment -----------------------------------
    va = acc["value_added_mnok"]
    group_jobs = Counter()
    for code in county_ids:
        group_jobs[ACCOUNTS_REGION[code[:2]]] += kom[code]["employed"] or 0
    for code in county_ids:
        region = ACCOUNTS_REGION[code[:2]]
        share = (kom[code]["employed"] or 0) / group_jobs[region] if group_jobs[region] else 0
        total = va.get(region, {}).get("nr23_6")
        kom[code]["gdp"] = round(total * 1e6 * share) if total is not None else None
        kom[code]["gdp_by_industry"] = {
            k: round(sum(va.get(region, {}).get(n) or 0 for n in nace) * 1e6 * share) for k, (nace, _l) in GVA_INDUSTRIES.items()
        }
    acc_year = acc["year"]

    # --- city (kommune) positions: the largest Natural Earth town inside the kommune, else an interior point ---
    shapes = [Shape([[proj(lon, lat) for lon, lat in r] for r in kmeta[c]["rings"]]) for c in county_ids]
    kidx = ShapeIndex(shapes, cell_km=40)
    town = {}
    for pl in sorted(ne["places"], key=lambda p: -(p.get("pop") or 0)):
        x, y = proj(pl["lon"], pl["lat"])
        k = kidx.locate(x, y)
        if k >= 0 and county_ids[k] not in town:
            town[county_ids[k]] = (x, y, pl["name"])

    owner = world["owner"]
    land_cells = [i for i, o in enumerate(owner) if o >= 0]

    def nearest_cell(x, y, pool, exclude=()):
        best, bd = None, None
        for i in pool:
            if i in exclude:
                continue
            cx, cy = grid.center(*grid.col_row(i))
            d = (cx - x) ** 2 + (cy - y) ** 2
            if bd is None or d < bd:
                best, bd = i, d
        return best

    kom_cells = defaultdict(list)
    for i, k in enumerate(world["county"]):
        if k >= 0 and owner[i] >= 0:
            kom_cells[county_ids[k]].append(i)

    # --- cities ------------------------------------------------------------------------------------------
    order = sorted((c for c in county_ids if kom[c]["population"]), key=lambda c: -kom[c]["population"])
    used = set()
    cities = []
    for code in order:
        s = kom[code]
        m = kmeta[code]
        if code in town:
            x, y, _ = town[code]
        else:
            x, y = proj(m["lon"], m["lat"])
        cell = grid.cell_at(x, y)
        if cell < 0 or owner[cell] < 0 or cell in used:
            cell = nearest_cell(x, y, kom_cells.get(code) or land_cells, used) or nearest_cell(x, y, land_cells, used)
        used.add(cell)
        cx, cy = grid.center(*grid.col_row(cell))
        own = kom_cells.get(code, [])
        footprint = sorted(sorted(own, key=lambda i: (grid.center(*grid.col_row(i))[0] - cx) ** 2 + (grid.center(*grid.col_row(i))[1] - cy) ** 2)[:24])
        if cell not in footprint:
            footprint = sorted(set(footprint[:23]) | {cell})
        abbr = fylke[m["state_fips"]]["abbr"]
        cities.append({
            "id": code, "name": m["name"], "full": f"{m['official']} kommune", "states": [abbr],
            "metro": s["population"] >= METRO_MIN, "capital": code == "0301",
            "x": round(x, 1), "y": round(y, 1), "cell": cell,
            "population": s["population"], "employed": s["employed"], "yields": yields_from(s["jobs"], s["gdp"]),
            "jobs": s["jobs"], "median_income": s["median_income"], "median_rent": None, "home_value": None,
            "unemployment": None, "rent_burden": None, "poverty": None,
            "gdp": s["gdp"], "gdp_year": acc_year, "gdp_by_industry": s["gdp_by_industry"], "gdp_estimated": list(GVA_INDUSTRIES),
            "gdp_undisclosed": None,
            "growth": s["growth"], "growth_years": [pop_years[0], pop_year] if s["growth"] is not None else None,
            "seniors": s["seniors"], "immigrants": s["immigrants"], "higher_education": s["higher_education"],
            "counties": [code], "pop_series": s["pop_series"], "footprint": footprint, "ranks": {}, "peers": [],
        })
    for metric in ["population", "gdp", "food", "production", "gold", "science", "culture"]:
        vals = [((c["yields"].get(metric) if metric in c["yields"] else c.get(metric)), c) for c in cities]
        vals = sorted(((v, c) for v, c in vals if v is not None), key=lambda z: -z[0])
        for rank, (_, c) in enumerate(vals, 1):
            c["ranks"][metric] = rank
    for rank, c in enumerate(sorted((c for c in cities if c.get("gdp") and c.get("population")), key=lambda c: -c["gdp"] / c["population"]), 1):
        c["ranks"]["gdp_per_capita"] = rank
    for rank, c in enumerate(sorted((c for c in cities if c.get("growth") is not None), key=lambda c: -c["growth"]), 1):
        c["ranks"]["growth"] = rank
    for c in cities:
        for key in ["population", "gdp", "gdp_per_capita", "growth", "food", "production", "gold", "science", "culture"]:
            c["ranks"].setdefault(key, None)
        c["peers"] = [o["id"] for o in sorted((o for o in cities if o is not c), key=lambda o: abs(math.log(o["population"] / c["population"])))[:5]]

    # --- fylker ------------------------------------------------------------------------------------------
    def aggregate(codes):
        jobs, gva = Counter(), Counter()
        popn = employed = gdp = 0
        inc_w = inc_n = 0.0
        series = Counter()
        for code in codes:
            s = kom[code]
            popn += s["population"] or 0
            employed += s["employed"] or 0
            gdp += s["gdp"] or 0
            jobs.update({k: v for k, v in s["jobs"].items() if v is not None})
            gva.update(s["gdp_by_industry"])
            for y, v in (s["pop_series"] or {}).items():
                series[y] += v
        return popn, employed, gdp, dict(jobs), dict(gva), dict(series)

    states = []
    for fips in state_ids:
        f = fylke[fips]
        codes = [c for c in county_ids if c[:2] == fips]
        popn, employed, gdp, jobs, gva, series = aggregate(codes)
        p = pop["regions"].get(fips, {})
        first = (p.get("series") or {}).get(str(pop_years[0]))
        growth = round(p["population"] / first - 1, 4) if p.get("population") and first else None
        direct = emp["workplace"].get(fips)  # SSB's own fylke row: no suppressed cells lost in the sum
        if direct:
            jobs = {k: direct.get(k) for k in INDUSTRIES}
        states.append({
            "fips": fips, "abbr": f["abbr"], "name": f["name"], "population": p.get("population") or popn,
            "employed": (direct or {}).get("total") or employed, "jobs": jobs, "yields": yields_from(jobs, gdp),
            "median_income": (inc["regions"].get(fips) or {}).get("median_income"), "median_rent": None, "home_value": None,
            "unemployment": None, "rent_burden": None, "poverty": None,
            "gdp": gdp, "gdp_year": acc_year, "gdp_estimated": fips in {"31", "32", "33", "39", "40", "55", "56"},
            "growth": growth, "growth_years": [pop_years[0], pop_year] if growth is not None else None,
            "pop_series": {y: v for y, v in (p.get("series") or series).items() if v},
            **region_shares(fips),
            "gdp_by_industry": gva, "ranks": {}, "label": None, "land": None, "energy": None,
        })
    for key in ["food", "production", "gold", "science", "culture"]:
        for rank, s in enumerate(sorted((s for s in states if s["yields"].get(key) is not None), key=lambda s: -s["yields"][key]), 1):
            s["ranks"][key] = rank
    for s in states:
        for key in ["food", "production", "gold", "science", "culture"]:
            s["ranks"].setdefault(key, None)  # confidential yield (e.g. Oslo's agriculture jobs): no rank
    land_keys = ["forest", "crop", "heath", "wetland", "ice", "developed"]
    for si, s in enumerate(states):
        cells = [i for i, o in enumerate(owner) if o == si]
        s["land"] = {k: round(sum(world["pct"][k][i] for i in cells) / 100 / len(cells), 4) if cells else 0 for k in land_keys}

    # --- nation ------------------------------------------------------------------------------------------
    popn, employed, gdp, jobs, gva, series = aggregate(county_ids)
    if emp["workplace"].get("0"):
        jobs = {k: emp["workplace"]["0"].get(k) for k in INDUSTRIES}
    shelf = va.get("23", {}).get("nr23_6")
    svalbard = va.get("21", {}).get("nr23_6")
    national = pop["regions"].get("0", {})
    first = (national.get("series") or {}).get(str(pop_years[0]))
    nation_obj = {
        "population": national.get("population") or popn, "employed": emp["workplace"].get("0", {}).get("total") or employed,
        "jobs": jobs, "yields": yields_from(jobs, gdp),
        "median_income": (inc["regions"].get("0") or {}).get("median_income"), "median_rent": None, "home_value": None,
        "unemployment": None, "rent_burden": None, "poverty": None,
        "gdp": gdp, "gdp_year": acc_year, "gdp_by_industry": gva,
        "offshore_value_added": round(shelf * 1e6) if shelf is not None else None,
        "svalbard_value_added": round(svalbard * 1e6) if svalbard is not None else None,
        "growth": round(national["population"] / first - 1, 4) if national.get("population") and first else None,
        "growth_years": [pop_years[0], pop_year],
        "pop_series": {y: v for y, v in (national.get("series") or {}).items() if v},
        **region_shares("0"),
    }
    nation = {
        "vintage": f"SSB population 1 January {pop_year}; employment Q4 {emp['year']}; regional accounts {acc_year}",
        "year": pop_year, "gdp_vintage": f"SSB regional accounts (table 11713), {acc_year}",
        "nation": nation_obj, "yields": YIELDS, "industries": INDUSTRIES,
        "gdp_industries": {k: label for k, (_n, label) in GVA_INDUSTRIES.items()},
        "notes": {"gold": "Mainland value added by county, summed. The Continental Shelf (offshore oil and gas, "
                          f"NOK {round(shelf / 1000) if shelf else '?'} billion in {acc_year}) and Svalbard are not part of any county and are excluded."},
    }

    # --- kommune table (counties contract) -------------------------------------------------------------------
    hex_area = 1.5 * math.sqrt(3) * grid.radius ** 2
    cells_of = kom_cells
    fields_def = [
        ("geoid", "Kommune number", "text", None, None), ("name", "Name", "text", None, None), ("state", "Fylke", "text", None, None),
        ("population", "Population", "int", "people", "ssb_population"), ("land_km2", "Area", "km2", "km²", "no_boundaries"),
        ("density", "Density", "int", "people / km²", "ssb_population"),
        ("gdp", "Value added (est.)", "nok", "kroner per year", "ssb_regional_accounts"),
        ("gdp_per_capita", "Value added per resident (est.)", "nok", "kroner", "ssb_regional_accounts"),
        ("employment", "Jobs (by workplace)", "int", "people", "ssb_employment"),
        ("industry", "Industry share", "pct", "share of jobs", "ssb_employment"),
        ("forest", "Forest", "pct", "share of land", "no_ar50"), ("crop", "Farmland", "pct", "share of land", "no_ar50"),
        ("developed", "Built-up", "pct", "share of land", "no_ar50"),
        ("income", "Median household income after tax", "nok", "kroner per year", "ssb_income"),
        ("growth", "Population growth", "signed", f"{pop_years[0]}–{pop_year}", "ssb_population"),
        ("seniors", "Aged 67 or over", "pct", "share of residents", "ssb_population"),
        ("children", "Aged under 18", "pct", "share of residents", "ssb_population"),
        ("immigrants", "Immigrants", "pct", "share of residents", "ssb_immigration"),
        ("higher_education", "Higher education", "pct", "share of residents 16+", "ssb_education"),
        *[(f"vote_{p}", f"{name} 2025", "pct", "share of valid votes", "ssb_election") for p, name in PARTY_NAMES.items()],
        ("aav", "City", "text", None, None), ("cell", "Map cell", "int", None, None),
    ]
    fields = [{"key": k, "label": lab, "format": fmt, "unit": unit, "higher_is": "neutral", "source": src, "description": ""}
              for k, lab, fmt, unit, src in fields_def]
    rows = []
    for code in county_ids:
        s, m = kom[code], kmeta[code]
        cells = cells_of.get(code, [])
        cell = cells[len(cells) // 2] if cells else None
        if cell is None:
            x, y = proj(m["lon"], m["lat"])
            state_cells = [i for i in land_cells if state_ids[owner[i]] == m["state_fips"]] or land_cells
            cell = nearest_cell(x, y, state_cells)
        meanpct = {k: (round(sum(world["pct"][k][i] for i in cells) / 100 / len(cells), 4) if cells else None) for k in ["forest", "crop", "developed"]}
        popn, area = s["population"], m["area_km2"]
        ind = ratio(jobsum(s["jobs"], ["manufacturing", "construction", "mining"]), s["employed"])
        rows.append([
            code, m["name"], fylke[m["state_fips"]]["abbr"], popn, area, round(popn / area, 1) if popn and area else None,
            s["gdp"], round(s["gdp"] / popn) if s["gdp"] and popn else None, s["employed"], ind,
            meanpct["forest"], meanpct["crop"], meanpct["developed"], s["median_income"], s["growth"], s["seniors"], s["children"],
            s["immigrants"], s["higher_education"], *[s["election"].get(p) for p in PARTY_NAMES],
            code if popn else None, cell,
        ])
    counties_out = {"vintage": f"SSB {pop_year}; Kartverket 2024 kommuner", "fields": fields, "columns": [f[0] for f in fields_def], "rows": rows}

    # --- lenses ------------------------------------------------------------------------------------------
    county_of = world["county"]

    def kom_lens(fn, digits=4):
        vals = []
        for i in range(grid.size):
            k = county_of[i]
            if owner[i] < 0 or k < 0:
                vals.append(None)
                continue
            v = fn(kom[county_ids[k]])
            vals.append(round(v, digits) if v is not None else None)
        return vals

    def allocated_density(key, digits=1):
        """Spread each kommune's total over its hexes by the seven-point kommune samples, then divide by land area."""
        weights, totals = {}, Counter()
        for i in range(grid.size):
            if owner[i] < 0:
                continue
            cnt = Counter(k for k in world["county_samples"][i] if k >= 0)
            if cnt:
                weights[i] = cnt
                totals.update(cnt)
        vals = []
        for i in range(grid.size):
            if owner[i] < 0 or i not in weights:
                vals.append(None)
                continue
            amount = sum((kom[county_ids[k]].get(key) or 0) * n / totals[k] for k, n in weights[i].items())
            share = sum(weights[i].values()) / len(world["county_samples"][i])
            vals.append(round(amount / (hex_area * share), digits))
        return vals

    def land(key):
        return [round(world["pct"][key][i] / 100, 3) if owner[i] >= 0 and world["cover"][i] else None for i in range(grid.size)]

    G = f"{pop_years[0]}–{pop_year}"
    defs = [
        ("density", "people", "Population", "👥", "people / km²", "int", "log", allocated_density("population"),
         f"Residents per km² on 1 January {pop_year}. Each kommune's population is spread evenly over its land, so this shows kommune averages, not where in a kommune people live.", "ssb_population"),
        ("employment_rate", "people", "Job density", "💼", "jobs / km²", "int", "log", allocated_density("employed"),
         f"Jobs by place of work per km², 4th quarter {emp['year']}, spread evenly over each kommune's land.", "ssb_employment"),
        ("growth", "people", "Population growth", "📈", "population change", "signed", "linear", kom_lens(lambda s: s["growth"]),
         f"Population change {G} (1 January).", "ssb_population"),
        ("seniors", "people", "Residents 67+", "👵", "share of residents", "pct", "linear", kom_lens(lambda s: s["seniors"]),
         f"Residents aged 67 or older (the general retirement age) on 1 January {pop_year}.", "ssb_population"),
        ("children", "people", "Children", "🧒", "share of residents", "pct", "linear", kom_lens(lambda s: s["children"]),
         f"Residents under 18 on 1 January {pop_year}.", "ssb_population"),
        ("immigration", "people", "Immigrants", "🌍", "share of residents", "pct", "linear", kom_lens(lambda s: s["immigrants"]),
         f"Immigrants as a share of residents on 1 January {imm['year']}. SSB counts as immigrants people born abroad to two "
         "foreign-born parents; Norwegian-born children of immigrants are not included.", "ssb_immigration"),
        ("higher_education", "people", "Higher education", "🎓", "share of residents 16+", "pct", "linear", kom_lens(lambda s: s["higher_education"]),
         f"Residents aged 16 or older whose highest completed education is at university or university-college level, {edu['year']}.", "ssb_education"),
        ("income", "prosperity", "Household income", "💶", "kroner / year", "nok", "linear", kom_lens(lambda s: s["median_income"], 0),
         f"Median household income after tax, all private households, {inc['year']}.", "ssb_income"),
        ("gdp_capita", "prosperity", "Value added per resident", "💰", "kroner / resident", "nok", "log",
         kom_lens(lambda s: s["gdp"] / s["population"] if s["gdp"] and s["population"] else None, 0),
         f"Estimated value added per resident, {acc_year}: county value added allocated by workplace jobs, divided by residents. "
         "Commuter hubs score high because the jobs are counted where people work.", "ssb_regional_accounts"),
        ("industry", "prosperity", "Industry", "⚙️", "share of jobs", "pct", "linear",
         kom_lens(lambda s: ratio(jobsum(s["jobs"], ["manufacturing", "construction", "mining"]), s["employed"])),
         "Manufacturing, construction, and mining and oil and gas jobs as a share of all jobs in the kommune.", "ssb_employment"),
        ("fishing_farming", "prosperity", "Primary industries", "🐟", "share of jobs", "pct", "linear",
         kom_lens(lambda s: ratio(s["jobs"]["agriculture"], s["employed"])),
         "Agriculture, forestry, fishing and aquaculture jobs as a share of all jobs in the kommune.", "ssb_employment"),
        ("forest", "land", "Forest", "🌲", "share of land", "pct", "linear", land("forest"), "Share of each hex that is forest in AR50.", "no_ar50"),
        ("conifer", "land", "Conifer forest", "🌲", "share of land", "pct", "linear", land("conifer"),
         "Share of each hex that is conifer-dominated forest (spruce, pine) in AR50.", "no_ar50"),
        ("deciduous", "land", "Deciduous forest", "🍂", "share of land", "pct", "linear", land("deciduous"),
         "Share of each hex that is deciduous-dominated forest (mostly birch) in AR50.", "no_ar50"),
        ("farmland", "land", "Farmland", "🌾", "share of land", "pct", "linear", land("crop"), "Share of each hex that is agricultural land in AR50.", "no_ar50"),
        ("heath", "land", "Open mountain & heath", "⛰️", "share of land", "pct", "linear", land("heath"),
         "Share of each hex that is open firm ground (snaumark): heath, scree and bare rock.", "no_ar50"),
        ("wetland", "land", "Bog", "🪷", "share of land", "pct", "linear", land("wetland"), "Share of each hex that is bog or mire in AR50.", "no_ar50"),
        ("glacier", "land", "Snow & glacier", "🧊", "share of land", "pct", "linear", land("ice"), "Share of each hex that is perennial snow or glacier in AR50.", "no_ar50"),
        ("developed", "land", "Built-up", "🏙️", "share of land", "pct", "linear", land("developed"), "Share of each hex that is built-up land or transport in AR50.", "no_ar50"),
        *[(f"vote_{p}", "politics", f"{name} 2025", "🗳️", "share of valid votes", "pct", "linear", kom_lens(lambda s, p=p: s["election"].get(p)),
           f"{name}'s share of valid votes in the 2025 Storting election, by kommune.", "ssb_election") for p, name in PARTY_NAMES.items()],
    ]
    ramps = {"politics": ["#253858", "#5f6f95", "#b7c0d8", "#e9c46a", "#c36d3d"], "people": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"],
             "prosperity": ["#152238", "#274b73", "#3d8395", "#72ba8c", "#d6ec91"], "land": ["#27351f", "#476c35", "#7f9d4b", "#c5bd69", "#eee4a1"]}
    lenses = []
    for lid, group, name, emoji, unit, fmt, scale, vals, desc, src in defs:
        lo, hi = percentile(vals, 2), percentile(vals, 98)
        if lo is None or hi is None:
            continue
        if scale == "log":
            lo = max(lo, 0.1)
        lenses.append({"id": lid, "group": group, "name": name, "icon": "l-people" if lid == "density" else lid, "emoji": emoji, "unit": unit,
                       "format": fmt, "scale": scale, "domain": [lo, hi], "ramp": ramps[group], "higher_is": "neutral", "source": src,
                       "description": desc, "values": vals})
    lens_out = {"vintage": f"SSB {pop_year} / AR50", "groups": [{"id": "people", "name": "People"}, {"id": "prosperity", "name": "Prosperity"},
                {"id": "land", "name": "Land"}, {"id": "politics", "name": "Election 2025"}], "lenses": lenses}

    write_web("cities.json", cities)
    write_web("states.json", states)
    write_web("nation.json", nation)
    write_web("counties.json", counties_out)
    write_web("lenses.json", lens_out)
