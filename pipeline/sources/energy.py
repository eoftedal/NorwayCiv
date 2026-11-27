"""Energy resources: NVE's registers of hydro and wind power plants, and Sodir's oil and gas fields."""

from __future__ import annotations

import csv
import json

from ..core.fetch import read_manifest
from ..core.geo import geojson_rings
from ..core.source import Source, SourceInfo

NVE = "https://api.nve.no/web"
SODIR_FIELDS = ("https://factmaps.sodir.no/api/rest/services/Factmaps/FactMapsWGS84/FeatureServer/502/query"
                "?where=1%3D1&outFields=*&f=geojson&outSR=4326&geometryPrecision=4&maxAllowableOffset=0.01")
SODIR_TABLE = ("https://factpages.sodir.no/public?/Factpages/external/tableview/{table}&rs:Command=Render&rc:Toolbar=false"
               "&rc:Parameters=f&IpAddress=not_used&CultureCode=en&rs:Format=CSV&Top100=false")


class NVEPowerPlants(Source):
    info = SourceInfo(
        id="nve_energy",
        title="Hydropower and wind power plants in operation",
        publisher="NVE (Norwegian Water Resources and Energy Directorate)",
        homepage="https://api.nve.no/doc/kraftverk/",
        license="NLOD 2.0 (NVE)",
        description="NVE's register of hydropower plants in operation (maximum output, mean annual production 1991–2020, "
        "municipality) and of wind farms in operation (installed capacity, normal annual production).",
        used_for=["Hydro and wind resources on the map", "County energy summaries"],
    )

    def fetch(self, force=False):
        self.download(f"{NVE}/Powerplant/GetHydroPowerPlantsInOperation", "hydro.json", force=force)
        self.download(f"{NVE}/WindPowerplant/GetWindPowerPlantsInOperation", "wind.json", force=force)

    def process(self):
        hydro = []
        for r in json.load(open(self.raw_dir / "hydro.json", encoding="utf-8")):
            if not r.get("ErIDrift") or r.get("VannKVType") == "Pumpe":
                continue  # pumps consume power; pumped-storage plants (Pumpekraftverk) generate and are kept
            hydro.append({
                "name": r["Navn"], "kommune": f"{r['FylkesNr']}{r['KommuneNr']}", "kommune_name": r.get("Kommune"),
                "mw": r.get("MaksYtelse") or 0, "gwh": r.get("MidProd_91_20"), "pumped": r.get("VannKVType") == "Pumpekraftverk",
                "owner": r.get("HovedEier"), "year": r.get("DatoForEldsteKraftproduserendeDel"), "head_m": r.get("BruttoFallhoyde_M"),
                "river": r.get("Nedborsfeltnavn"),
            })
        wind = []
        for r in json.load(open(self.raw_dir / "wind.json", encoding="utf-8")):
            wind.append({
                "name": r["Navn"], "kommune_name": r.get("Kommune"), "fylke_name": r.get("Fylke"),
                "mw": r.get("InstallertEffekt_MW") or 0, "gwh": r.get("NormalAArsproduksjon_GWh"),
                "turbines": r.get("AntallOperativeTurbiner"), "owner": r.get("HovedEierNavn"),
                "year": (r.get("IdriftsettelseForsteByggetrinn") or "")[:4] or None,
            })
        print(f"    {len(hydro)} hydro plants ({sum(h['mw'] for h in hydro):,.0f} MW), {len(wind)} wind farms ({sum(w['mw'] for w in wind):,.0f} MW)")
        return {"vintage": "NVE power plant registers, current extract", "_files": ["hydro.json", "wind.json"], "hydro": hydro, "wind": wind}


class SodirFields(Source):
    info = SourceInfo(
        id="sodir_fields",
        title="Oil and gas fields on the Norwegian continental shelf",
        publisher="Sodir (Norwegian Offshore Directorate)",
        homepage="https://factpages.sodir.no/",
        license="NLOD 2.0 (Sodir)",
        description="Field outlines from Sodir FactMaps and yearly saleable production per field from the FactPages "
        "(million standard cubic metres of oil equivalents).",
        used_for=["Offshore oil and gas resources"],
    )

    def fetch(self, force=False):
        self.download(SODIR_FIELDS, "fields.geojson", force=force)
        self.download(SODIR_TABLE.format(table="field_production_yearly"), "field_production_yearly.csv", force=force)

    def process(self):
        prod = {}
        with open(self.raw_dir / "field_production_yearly.csv", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                prod.setdefault(r["prfNpdidInformationCarrier"], {})[r["prfYear"]] = float(r["prfPrdOeNetMillSm3"] or 0)
        years = sorted({y for p in prod.values() for y in p})
        # The yearly table includes the current, partial year; use the latest complete calendar year before the
        # retrieval date.
        retrieved = read_manifest(self.id).get("field_production_yearly.csv", {}).get("retrieved", "")[:4]
        year = max((y for y in years if not retrieved or y < retrieved), default=years[-1])
        fields = []
        for f in json.load(open(self.raw_dir / "fields.geojson", encoding="utf-8"))["features"]:
            p = f["properties"]
            rings = geojson_rings(f["geometry"]) if f.get("geometry") else []
            if not rings:
                continue
            outer = max(rings, key=len)
            lon = sum(x for x, _ in outer) / len(outer)
            lat = sum(y for _, y in outer) / len(outer)
            fields.append({
                "id": str(p["fldNpdidField"]), "name": p["fldName"].title(), "status": p.get("fldCurrentActivitySatus"),
                "hc": p.get("fldHcType"), "area": p.get("fldMainArea"), "operator": p.get("cmpLongName"),
                "discovered": p.get("fldDiscoveryYear"), "lon": round(lon, 4), "lat": round(lat, 4),
                "production": prod.get(str(p["fldNpdidField"]), {}).get(year),
            })
        print(f"    {len(fields)} fields; production year {year}")
        return {"vintage": f"Sodir FactPages/FactMaps, production {year}", "_files": ["fields.geojson", "field_production_yearly.csv"],
                "year": int(year), "fields": fields}
