"""Statistics Norway (SSB) StatBank tables, read through the open PxWebApi v2 (no key needed).

Each class below is one table and one source. `process()` returns tidy dicts keyed by
region code (4-digit kommune, 2-digit fylke, "0" for the whole country).
"""

from __future__ import annotations

import json
import urllib.parse
from collections import defaultdict

from ..core.source import Source, SourceInfo

API = "https://data.ssb.no/api/pxwebapi/v2/tables"
HOME = "https://www.ssb.no/en/statbank/table/"
LICENSE = "NLOD 2.0 / CC BY 4.0 (Statistics Norway)"


def table_url(table: str, selection: dict[str, str]) -> str:
    q = [("lang", "en")] + [(f"valueCodes[{dim}]", codes) for dim, codes in selection.items()]
    return f"{API}/{table}/data?" + urllib.parse.urlencode(q, safe=",*")


def jsonstat_rows(path):
    """Yield one dict per cell of a JSON-stat 2.0 dataset: {dimension: code, ..., "value": v}."""
    d = json.load(open(path, encoding="utf-8"))
    ids, sizes = d["id"], d["size"]
    cats = []
    for dim in ids:
        idx = d["dimension"][dim]["category"]["index"]
        cats.append(sorted(idx, key=idx.get) if isinstance(idx, dict) else idx)
    values = d["value"]
    items = values.items() if isinstance(values, dict) else enumerate(values)
    for flat, value in items:
        if value is None:
            continue
        rem, pos = int(flat), []
        for size in reversed(sizes):
            pos.append(rem % size)
            rem //= size
        pos.reverse()
        row = {dim: cats[k][p] for k, (dim, p) in enumerate(zip(ids, pos))}
        row["value"] = value
        yield row


def labels(path, dim):
    d = json.load(open(path, encoding="utf-8"))
    return d["dimension"][dim]["category"].get("label", {})


def is_kommune(code: str) -> bool:
    return len(code) == 4 and code.isdigit() and code != "9999"


class SSBTable(Source):
    TABLE = ""
    SELECTION: dict[str, str] = {}

    @property
    def file(self):
        return f"{self.TABLE}.json"

    def fetch(self, force=False):
        self.download(table_url(self.TABLE, self.SELECTION), self.file, force=force)

    def rows(self):
        return jsonstat_rows(self.raw_dir / self.file)


def _info(id, table, title, description, used_for):
    return SourceInfo(id=id, title=f"SSB table {table}: {title}", publisher="Statistics Norway (SSB)",
                      homepage=HOME + table, license=LICENSE, description=description, used_for=used_for)


AGE_BANDS = {"child": (0, 17), "young": (18, 29), "midlife": (30, 66), "elder": (67, 200)}


class Population(SSBTable):
    TABLE = "07459"
    YEARS = ["2016", "2021", "2026"]
    SELECTION = {"Region": "*", "Kjonn": "1,2", "Alder": "*", "ContentsCode": "Personer1", "Tid": ",".join(YEARS)}
    info = _info("ssb_population", "07459", "Population by age, 1 January",
                "Resident population on 1 January by municipality and one-year age group. Used for population, "
                "growth 2016–2026 and age structure.", ["Population", "Growth", "Age lenses"])

    def process(self):
        total = defaultdict(lambda: defaultdict(int))
        seniors = defaultdict(int)
        children = defaultdict(int)
        bands = defaultdict(lambda: dict.fromkeys(AGE_BANDS, 0))
        last = self.YEARS[-1]
        for r in self.rows():
            reg, year, age, v = r["Region"], r["Tid"], r["Alder"], r["value"] or 0
            total[reg][year] += v
            if year == last:
                a = int(age.rstrip("+"))
                if a >= 67:
                    seniors[reg] += v
                if a < 18:
                    children[reg] += v
                band = next(k for k, (lo, hi) in AGE_BANDS.items() if lo <= a <= hi)
                bands[reg][band] += v
        out = {}
        for reg, by_year in total.items():
            # Keep retired codes too: their older years are carried forward onto today's kommuner by the builders.
            out[reg] = {"series": {y: by_year.get(y) for y in self.YEARS}, "population": by_year.get(last) or None,
                        "seniors": seniors[reg], "children": children[reg], "age_bands": bands[reg]}
        return {"vintage": f"SSB 07459, population 1 January {last}", "_files": [self.file], "year": int(last),
                "years": [int(y) for y in self.YEARS], "regions": out}


# SIC2007 (NACE rev. 2) groups in table 07984 -> the app's industry keys.
SIC_INDUSTRY = {
    "01-03": "agriculture", "05-09": "mining", "10-33": "manufacturing", "35-39": "utilities", "41-43": "construction",
    "45-47": "retail", "49-53": "transportation", "55-56": "accommodation", "58-63": "information", "64-66": "finance",
    "68-75": "professional", "77-82": "admin", "84": "public_admin", "85": "education", "86-88": "health",
    "90-99": "arts", "00": "unspecified",
}


class Employment(SSBTable):
    TABLE = "07984"
    YEAR = "2025"
    SELECTION = {"Region": "*", "NACE2007": "*", "Kjonn": "0", "Alder": "15-74",
                 "ContentsCode": "SysselsatteArb,Sysselsatte", "Tid": YEAR}
    info = _info("ssb_employment", "07984", "Employed persons by industry, 4th quarter",
                "Register-based employment (age 15–74) in the 4th quarter by municipality of work and of residence, "
                "split into 17 SIC2007 industry groups. Workplace jobs drive the yields and city industries.",
                ["Food, Production, Science and Culture yields", "Jobs by industry", "Employment lenses"])

    def process(self):
        work = defaultdict(dict)
        residents = {}
        resident_jobs = defaultdict(dict)
        names = labels(self.raw_dir / self.file, "NACE2007")
        for r in self.rows():
            reg, code, v = r["Region"], r["NACE2007"], r["value"]
            target = work if r["ContentsCode"] == "SysselsatteArb" else resident_jobs
            if code == "00-99":
                target[reg]["total"] = v
                if target is resident_jobs:
                    residents[reg] = v
            elif code in SIC_INDUSTRY:
                target[reg][SIC_INDUSTRY[code]] = v
        return {"vintage": f"SSB 07984, employed persons 4th quarter {self.YEAR}", "_files": [self.file],
                "year": int(self.YEAR), "workplace": work, "residents": residents, "resident_jobs": resident_jobs,
                "industries": {SIC_INDUSTRY[c]: names.get(c, c) for c in SIC_INDUSTRY}}


class Income(SSBTable):
    TABLE = "06944"
    YEAR = "2024"
    SELECTION = {"Region": "*", "HusholdType": "0000", "ContentsCode": "InntSkatt,AntallHushold", "Tid": YEAR}
    info = _info("ssb_income", "06944", "Household income after tax, median",
                "Median household income after taxes (NOK) for all private households, by municipality.",
                ["Median household income lens", "City and county income"])

    def process(self):
        out = defaultdict(dict)
        for r in self.rows():
            key = "median_income" if r["ContentsCode"] == "InntSkatt" else "households"
            out[r["Region"]][key] = r["value"]
        return {"vintage": f"SSB 06944, household income {self.YEAR}", "_files": [self.file], "year": int(self.YEAR),
                "regions": {k: v for k, v in out.items() if v.get("median_income")}}


class Immigration(SSBTable):
    TABLE = "09817"
    YEAR = "2026"
    SELECTION = {"Region": "*", "InnvandrKat": "B,C", "Landbakgrunn": "999", "ContentsCode": "Personer1,AndelBefolkning", "Tid": YEAR}
    info = _info("ssb_immigration", "09817", "Immigrants and Norwegian-born to immigrant parents",
                "Immigrants (born abroad to two foreign-born parents) and Norwegian-born to immigrant parents, "
                "as persons and percent of the population on 1 January.", ["Immigrant share lens", "City View origins"])

    def process(self):
        out = defaultdict(dict)
        for r in self.rows():
            cat = "immigrants" if r["InnvandrKat"] == "B" else "born_to_immigrants"
            if r["ContentsCode"] == "AndelBefolkning":
                out[r["Region"]][cat + "_share"] = r["value"] / 100
            else:
                out[r["Region"]][cat] = r["value"]
        return {"vintage": f"SSB 09817, 1 January {self.YEAR}", "_files": [self.file], "year": int(self.YEAR), "regions": out}


class Education(SSBTable):
    TABLE = "09429"
    YEAR = "2025"
    SELECTION = {"Region": "*", "Nivaa": "*", "Kjonn": "0", "ContentsCode": "Personer", "Tid": YEAR}
    info = _info("ssb_education", "09429", "Educational attainment, persons 16 and older",
                "Highest completed education of residents aged 16 and older, by municipality.",
                ["Higher-education lens", "City View education mix"])

    LEVELS = {"01": "basic", "02a": "upper_secondary", "11": "vocational", "03a": "higher_short", "04a": "higher_long", "09a": "unknown"}

    def process(self):
        out = defaultdict(dict)
        for r in self.rows():
            key = "total" if r["Nivaa"] == "00" else self.LEVELS.get(r["Nivaa"])
            if key:
                out[r["Region"]][key] = r["value"]
        return {"vintage": f"SSB 09429, 1 October {self.YEAR}", "_files": [self.file], "year": int(self.YEAR),
                "regions": {k: v for k, v in out.items() if v.get("total")}}


class RegionalAccounts(SSBTable):
    TABLE = "11713"
    YEAR = "2023"
    SELECTION = {"Region": "*", "NACE": "*", "ContentsCode": "BNPB,PES", "Tid": YEAR}
    info = _info("ssb_regional_accounts", "11713", "Regional accounts by industry",
                "Value added at basic prices (current NOK) and employed persons by county and industry. Published on the "
                "2020–2023 county division plus Svalbard and the Continental Shelf (offshore oil and gas), which "
                "belongs to no county.", ["Gold yield (value added)", "Value added by industry"])

    def process(self):
        va = defaultdict(dict)
        emp = defaultdict(dict)
        for r in self.rows():
            (va if r["ContentsCode"] == "BNPB" else emp)[r["Region"]][r["NACE"]] = r["value"]
        p = self.raw_dir / self.file
        return {"vintage": f"SSB 11713, regional accounts {self.YEAR}", "_files": [self.file], "year": int(self.YEAR),
                "value_added_mnok": va, "employed_thousands": emp,
                "regions": labels(p, "Region"), "industries": labels(p, "NACE")}


# Party codes in table 08092 for the parties represented in the Storting.
PARTIES = {"01": "ap", "02": "frp", "03": "h", "04": "krf", "05": "sp", "06": "sv", "07": "v", "08": "mdg", "55": "r"}


class Election(SSBTable):
    TABLE = "08092"
    YEAR = "2025"
    SELECTION = {"Region": "*", "PolitParti": "*", "ContentsCode": "Godkjente1", "Tid": YEAR}
    info = _info("ssb_election", "08092", "Storting election, valid votes by party",
                "Valid votes per party and municipality in the 2025 Storting (parliamentary) election.",
                ["Election lenses"])

    def process(self):
        out = defaultdict(lambda: defaultdict(int))
        for r in self.rows():
            reg = out[r["Region"]]
            reg["valid"] += r["value"] or 0
            party = PARTIES.get(r["PolitParti"])
            if party:
                reg[party] += r["value"] or 0
        return {"vintage": f"SSB 08092, Storting election {self.YEAR}", "_files": [self.file], "year": int(self.YEAR),
                "parties": PARTIES, "regions": {k: dict(v) for k, v in out.items() if v["valid"]}}


class KommuneChanges(Source):
    """SSB's classification of municipalities (KLASS 131): code changes since 2016."""

    FROM, TO = "2016-01-01", "2026-01-02"
    info = SourceInfo(
        id="ssb_kommune_changes", title="Kommune code changes (KLASS classification 131)", publisher="Statistics Norway (SSB)",
        homepage="https://www.ssb.no/en/klass/klassifikasjoner/131", license=LICENSE,
        description="Every municipality merger, split and renumbering since 2016 (the 2017–2020 municipal reform and the "
        "2024 county split). Used to carry older population figures forward onto today's kommuner.",
        used_for=["Population growth on current kommune boundaries"],
    )

    def fetch(self, force=False):
        self.download(f"https://data.ssb.no/api/klass/v1/classifications/131/changes.json?from={self.FROM}&to={self.TO}",
                      "changes.json", force=force)

    def process(self):
        changes = json.load(open(self.raw_dir / "changes.json", encoding="utf-8"))["codeChanges"]
        rows = sorted(({"old": c["oldCode"], "new": c["newCode"], "date": c["changeOccurred"]} for c in changes),
                      key=lambda c: (c["date"], c["old"], c["new"]))
        return {"vintage": f"KLASS 131 changes {self.FROM[:4]}–{self.TO[:4]}", "_files": ["changes.json"], "changes": rows}


def carry_forward(values: dict[str, float], year: int, changes: list[dict]) -> dict[str, float | None]:
    """Values on the kommune codes of 1 January `year` -> today's codes, following every later change.

    Merged kommuner sum. A current kommune that received any part of a split kommune gets None: there is
    no published basis for dividing the old figure.
    """
    by_date = defaultdict(lambda: defaultdict(set))
    for c in changes:
        if c["date"] > f"{year}-01-01":
            by_date[c["date"]][c["old"]].add(c["new"])
    out: dict[str, float | None] = defaultdict(float)
    tainted = set()
    for code, v in values.items():
        current = {code}
        for date in sorted(by_date):
            nxt = set()
            for c in current:
                nxt |= by_date[date].get(c, {c})
            current = nxt
        if len(current) > 1:
            tainted |= current
        else:
            out[next(iter(current))] += v or 0
    for code in tainted:
        out[code] = None
    return dict(out)
