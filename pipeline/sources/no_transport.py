"""Norwegian transport inputs: Natural Earth road/rail/port geometry, SSB airport and port traffic, OurAirports positions."""

from __future__ import annotations

import csv
import json

from ..core.geo import bbox_intersects, geojson_lines, load_geojson
from ..core.source import Source, SourceInfo
from .ssb import jsonstat_rows, labels, table_url

TAG = "v5.1.2"
NE_BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{TAG}/geojson"
BBOX = (3.5, 57.5, 32.0, 71.5)
YEAR = 2025
MONTHS = ",".join(f"{y}M{m:02d}" for y in (YEAR - 1, YEAR) for m in range(1, 13))
NE_FILES = {"roads": "ne_10m_roads", "rail": "ne_10m_railroads", "ports": "ne_10m_ports"}
OURAIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"


class NorwegianTransport(Source):
    info = SourceInfo(
        id="no_transport",
        title="Transport networks and hub traffic",
        publisher="Natural Earth, Statistics Norway (SSB) and OurAirports",
        homepage="https://www.ssb.no/en/statbank/table/08507",
        license="Public domain / NLOD 2.0 (SSB) / OurAirports public domain",
        description=(
            f"Natural Earth 1:10m road, railway and port geometry; SSB table 08507 airport passengers ({YEAR - 1}–{YEAR}) and "
            "table 10916 cargo handled by port; OurAirports names and coordinates. Natural Earth "
            "network geometry is schematic map art, not a complete infrastructure inventory."
        ),
        used_for=["Road and rail tile improvements", "Airport sites", "Port sites"],
    )

    def fetch(self, force=False):
        for name in NE_FILES.values():
            self.download(f"{NE_BASE}/{name}.geojson", f"{name}.geojson", force=force)
        self.download(OURAIRPORTS_URL, "ourairports.csv", force=force)
        self.download(table_url("08507", {"Lufthavn": "*", "TrafikkType": "000", "TrafikkFly": "IU", "PassasjerType": "AAT",
                                          "ContentsCode": "Passasjerer", "Tid": MONTHS}), "ssb_08507.json", force=force)
        self.download(table_url("10916", {"Havner": "*", "Retning": "00", "OpprinnDest": "00", "Lastetype": "00",
                                          "ContentsCode": "Godsmengde", "Tid": f"{YEAR - 1},{YEAR}"}), "ssb_10916.json", force=force)

    def process(self):
        files = [f"{n}.geojson" for n in NE_FILES.values()] + ["ourairports.csv"]
        roads, rail, ne_ports = [], [], []
        for key, out in (("roads", roads), ("rail", rail)):
            for f in load_geojson(self.raw_dir / f"{NE_FILES[key]}.geojson"):
                for line in geojson_lines(f["geometry"]):
                    if bbox_intersects(line, BBOX):
                        out.append({"properties": f["properties"], "line": line})
        for f in load_geojson(self.raw_dir / f"{NE_FILES['ports']}.geojson"):
            x, y = f["geometry"]["coordinates"][:2]
            if BBOX[0] <= x <= BBOX[2] and BBOX[1] <= y <= BBOX[3]:
                ne_ports.append({"name": f["properties"].get("name"), "lon": x, "lat": y})

        airports = []
        with open(self.raw_dir / "ourairports.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("iso_country") != "NO":
                    continue
                try:
                    lon, lat = float(r["longitude_deg"]), float(r["latitude_deg"])
                except (TypeError, ValueError):
                    continue
                airports.append({"ident": r.get("ident"), "iata": r.get("iata_code") or None, "name": r.get("name"),
                                 "municipality": r.get("municipality"), "type": r.get("type"), "lon": lon, "lat": lat})

        air, ports = {}, {}
        for r in jsonstat_rows(self.raw_dir / "ssb_08507.json"):
            year = r["Tid"][:4]
            air.setdefault(r["Lufthavn"], {}).setdefault(year, 0)
            air[r["Lufthavn"]][year] += r["value"] or 0
        for r in jsonstat_rows(self.raw_dir / "ssb_10916.json"):
            if r["Havner"].startswith("NO") and r["Havner"][2:].isalpha():
                ports.setdefault(r["Havner"], {})[r["Tid"]] = r["value"]
        air_labels = labels(self.raw_dir / "ssb_08507.json", "Lufthavn")
        port_labels = labels(self.raw_dir / "ssb_10916.json", "Havner")
        files += ["ssb_08507.json", "ssb_10916.json"]
        print(f"    roads {len(roads)}, rail {len(rail)}, airports {len(airports)}, SSB airports {len(air)}, ports {len(ports)}")
        return {
            "vintage": f"Natural Earth {TAG}; SSB transport statistics {YEAR}; OurAirports current extract", "_files": files, "year": YEAR,
            "roads": roads, "rail": rail, "ne_ports": ne_ports, "airports": airports,
            "air_passengers": air, "airport_labels": air_labels, "port_tons": ports, "port_labels": port_labels,
        }
