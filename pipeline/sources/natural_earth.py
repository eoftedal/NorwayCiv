from ..core.geo import bbox_intersects, geojson_lines, geojson_rings, load_geojson
from ..core.source import Source, SourceInfo

# Pinned to a release tag so the content (and sha256) cannot change under the same URL.
TAG = "v5.1.2"
BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{TAG}/geojson"
BBOX = (-3.0, 56.0, 34.0, 72.5)  # lon/lat window around mainland Norway and the map margin


class NaturalEarth(Source):
    info = SourceInfo(
        id="natural_earth",
        title="Natural Earth (countries, lakes, rivers, populated places)",
        publisher="Natural Earth",
        homepage="https://www.naturalearthdata.com/",
        license="Public domain",
        description="Neighbouring countries (shown fogged), large lakes, major rivers and populated places. "
        f"Files are pinned to the natural-earth-vector release {TAG}.",
        used_for=["Foreign land around Norway", "Lakes", "Rivers", "Town positions"],
    )

    FILES = ["ne_50m_admin_0_countries", "ne_10m_lakes", "ne_10m_lakes_europe", "ne_10m_rivers_lake_centerlines",
             "ne_10m_rivers_europe", "ne_10m_populated_places_simple"]

    def _path(self, name):
        return f"{TAG}/{name}.geojson"

    def fetch(self, force=False):
        for name in self.FILES:
            self.download(f"{BASE}/{name}.geojson", self._path(name), force=force)

    def _features(self, name):
        return load_geojson(self.raw_dir / self._path(name))

    def process(self):
        # Every foreign country with land in the window around Norway,
        # keeping only its rings there, so foreign coasts inside the map are land rather than sea.
        countries = []
        for f in self._features("ne_50m_admin_0_countries"):
            if f["properties"].get("ADM0_A3") == "NOR":
                continue
            rings = [r for r in geojson_rings(f["geometry"]) if bbox_intersects(r, BBOX)]
            if rings:
                countries.append({"name": f["properties"]["ADMIN"], "rings": rings})
        lakes = []
        for f in self._features("ne_10m_lakes") + self._features("ne_10m_lakes_europe"):
            rings = geojson_rings(f["geometry"])
            if rings and bbox_intersects(rings[0], BBOX):
                lakes.append({"name": f["properties"].get("name"), "rings": rings})
        rivers = []
        for f in self._features("ne_10m_rivers_lake_centerlines") + self._features("ne_10m_rivers_europe"):
            p = f["properties"]
            for line in geojson_lines(f["geometry"]):
                if bbox_intersects(line, BBOX):
                    rivers.append(
                        {"name": p.get("name"), "rank": p.get("scalerank", 10), "featurecla": p.get("featurecla"), "line": line}
                    )
        places = []
        for f in self._features("ne_10m_populated_places_simple"):
            p = f["properties"]
            if p.get("adm0_a3") == "NOR":
                lon, lat = f["geometry"]["coordinates"][:2]
                places.append({"name": p.get("name"), "pop": p.get("pop_max"), "rank": p.get("scalerank"),
                               "capital": p.get("adm0cap") == 1, "lon": lon, "lat": lat})
        return {
            "vintage": f"Natural Earth {TAG} (1:50m countries; 1:10m lakes, rivers and places)",
            "_files": [self._path(n) for n in self.FILES],
            "countries": countries,
            "lakes": lakes,
            "rivers": rivers,
            "places": places,
        }
