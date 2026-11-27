import csv

from ..core.source import Source, SourceInfo

# ETOPO1 (1 arc-minute) via NOAA ERDDAP, sampled every 2nd point (~3.7 km north-south, 0.7–1.7 km east-west at
# these latitudes). The window covers the whole map rectangle: mainland Norway plus the margins into Sweden,
# Finland, Russia, Denmark and the North Sea, Norwegian Sea and Barents Sea.
STRIDE = 2
BOX = (54.5, 73.0, -11.0, 36.0)  # lat0, lat1, lon0, lon1


def url_for(box):
    lat0, lat1, lon0, lon1 = box
    return (
        "https://coastwatch.pfeg.noaa.gov/erddap/griddap/etopo180.csv"
        f"?altitude%5B({lat0}):{STRIDE}:({lat1})%5D%5B({lon0}):{STRIDE}:({lon1})%5D"
    )


def filename(box):
    lat0, lat1, lon0, lon1 = box
    return f"etopo_lat{lat0}_{lat1}_lon{lon0}_{lon1}_stride{STRIDE}.csv"


class Etopo(Source):
    info = SourceInfo(
        id="etopo",
        title="ETOPO1 global relief model",
        publisher="NOAA National Centers for Environmental Information (via ERDDAP)",
        homepage="https://www.ncei.noaa.gov/products/etopo-global-relief-model",
        license="Public domain (U.S. Government work)",
        description="Land elevation and ocean depth on a 2 arc-minute lattice. Each hex's relief (flat, hills, "
        "mountains, peaks) comes from the mean and roughness (standard deviation) of the land samples inside it.",
        used_for=["Relief (hills, mountains)", "Hill-shading", "Ocean depth"],
    )

    def fetch(self, force=False):
        self.download(url_for(BOX), filename(BOX), force=force)

    def process(self):
        lat, lon, alt = [], [], []
        fn = filename(BOX)
        with open(self.raw_dir / fn, newline="") as f:
            rows = csv.reader(f)
            next(rows), next(rows)  # header + units
            for la, lo, al in rows:
                if al == "NaN":
                    continue
                lat.append(round(float(la), 4))
                lon.append(round(float(lo), 4))
                alt.append(int(float(al)))
        return {"vintage": "ETOPO1, 1 arc-minute, sampled every 2 arc-minutes", "_files": [fn], "lat": lat, "lon": lon, "alt": alt}
