"""AR50 land resource map (NIBIO), read as tiled WMS rasters in UTM zone 33.

AR50 is Norway's national 1:50 000 land-resource map. The WMS only draws below 1:500 000, so it is
fetched at 140 m pixels in 3600-pixel tiles and resampled every third pixel (420 m) for the hexes.
Two layers are read: `Arealtyper` (area types, solid colours) and `Treslag` (tree species, drawn as
hatching: horizontal lines = conifer, vertical = deciduous, grid = mixed).
"""

from __future__ import annotations

from PIL import Image

from ..core.source import Source, SourceInfo

WMS = (
    "https://wms.nibio.no/cgi-bin/ar50_2?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS={layer}&STYLES="
    "&CRS=EPSG:25833&BBOX={x0},{y0},{x1},{y1}&WIDTH={px}&HEIGHT={px}&FORMAT=image/png&TRANSPARENT=TRUE"
)
PX = 3600
PIXEL_M = 140
STRIDE = 3  # keep every 3rd pixel: 420 m samples
TILE_M = PX * PIXEL_M
X0, Y1 = -80_000, 7_960_000  # top-left of the tile grid (EPSG:25833 metres)
TILES_X, TILES_Y = 3, 3
LAYERS = ["Arealtyper", "Treslag"]

# Arealtyper legend colours -> NLCD-like class codes used by the renderer (see build/world.py COVER).
AREA_COLORS = {
    (255, 209, 110): 82,  # Jordbruk (agricultural land)
    (158, 204, 115): 40,  # Skog (forest; species from Treslag)
    (217, 217, 217): 52,  # Snaumark (open firm ground: heath, bare mountain)
    (115, 223, 255): 95,  # Myr (bog; hatched in the WMS)
    (232, 100, 116): 23,  # Bebygd og samferdsel (built-up and transport)
    (255, 255, 255): 12,  # Snøisbre (snow and glacier)
    (145, 231, 255): 11,  # Ferskvann (fresh water)
    (210, 255, 255): 11,  # Hav (sea)
}
CHAR = {0: ".", 11: "w", 12: "i", 23: "m", 40: "f", 41: "d", 42: "e", 43: "x", 52: "s", 82: "c", 95: "v"}
MYR_RGB = (115, 223, 255)


def nearest(rgb, palette):
    r, g, b = rgb
    return min(palette, key=lambda p: (r - p[0]) ** 2 + (g - p[1]) ** 2 + (b - p[2]) ** 2)


def tile_bbox(ix, iy):
    x0 = X0 + ix * TILE_M
    y1 = Y1 - iy * TILE_M
    return x0, y1 - TILE_M, x0 + TILE_M, y1


class AR50(Source):
    info = SourceInfo(
        id="no_ar50",
        title="AR50 land resource map",
        publisher="NIBIO (Norwegian Institute of Bioeconomy Research)",
        homepage="https://www.nibio.no/tema/jord/arealressurser/ar50",
        license="CC BY 4.0 (NIBIO)",
        description="National 1:50 000 land-resource map: agricultural land, forest (with dominant tree species), "
        "open firm ground (heath and bare mountain), bog, built-up land, snow/glacier and water. Read through NIBIO's "
        "WMS at 140 m pixels (UTM 33) and sampled every 420 m.",
        used_for=["Hex land cover", "Forest, farmland, bog, mountain and built-up shares"],
    )

    def fetch(self, force=False):
        for layer in LAYERS:
            for iy in range(TILES_Y):
                for ix in range(TILES_X):
                    x0, y0, x1, y1 = tile_bbox(ix, iy)
                    url = WMS.format(layer=layer, x0=x0, y0=y0, x1=x1, y1=y1, px=PX)
                    self.download(url, f"{layer}_{iy}_{ix}.png", force=force, expect_binary=True)

    def _classify_tile(self, iy, ix):
        area = Image.open(self.raw_dir / f"Arealtyper_{iy}_{ix}.png").convert("RGBA")
        tree = Image.open(self.raw_dir / f"Treslag_{iy}_{ix}.png").convert("RGBA")
        ap, tp = area.load(), tree.load()
        palette = list(AREA_COLORS)
        cache = {}

        def area_code(x, y):
            r, g, b, a = ap[x, y]
            if a < 128:
                return 0
            key = (r, g, b)
            if key not in cache:
                cache[key] = AREA_COLORS[nearest(key, palette)]
            return cache[key]

        def is_tree(x, y):
            # The hatching is drawn semi-transparent (alpha ~130) at this scale; any ink counts.
            return tp[x, y][3] >= 60

        rows = []
        for y in range(1, PX - 4, STRIDE):  # x/y - 2 .. + 3 stay inside the tile
            chars = []
            for x in range(1, PX - 4, STRIDE):
                code = area_code(x, y)
                if code == 12:
                    # White is also the gap between bog hatching lines: it is bog when bog lines are near.
                    if any(area_code(x + dx, y + dy) == 95 for dx in (-3, -2, -1, 0, 1, 2, 3) for dy in (-3, 0, 3)):
                        code = 95
                elif code == 40:
                    # 6x6 window: hatch lines are 3 px apart and often broken, so a row (column) with 4 of 6 inked
                    # pixels is a horizontal (vertical) line; parallel lines never put more than 2 in the other axis.
                    win = [[is_tree(x - 2 + i, y - 2 + j) for i in range(6)] for j in range(6)]
                    h = any(sum(row) >= 4 for row in win)
                    v = any(sum(win[j][i] for j in range(6)) >= 4 for i in range(6))
                    code = 43 if h and v else 42 if h else 41 if v else 40
                chars.append(CHAR[code])
            rows.append("".join(chars))
        return rows

    def process(self):
        files = [f"{layer}_{iy}_{ix}.png" for layer in LAYERS for iy in range(TILES_Y) for ix in range(TILES_X)]
        rows = []
        for iy in range(TILES_Y):
            tiles = [self._classify_tile(iy, ix) for ix in range(TILES_X)]
            for parts in zip(*tiles):
                rows.append("".join(parts))
            print(f"    tile row {iy + 1}/{TILES_Y} classified")
        n_per_tile = len(range(1, PX - 4, STRIDE))
        return {
            "vintage": "NIBIO AR50 via WMS, 140 m pixels sampled every 420 m",
            "_files": files,
            "crs": "EPSG:25833",
            # Tiles are concatenated: sample k of tile i sits at pixel 1 + 3k of that tile (see lookup()).
            "tiles": [TILES_X, TILES_Y], "per_tile": n_per_tile, "tile_m": TILE_M, "pixel_m": PIXEL_M,
            "stride": STRIDE, "x0": X0, "y1": Y1,
            "legend": {ch: code for code, ch in CHAR.items()},
            "rows": rows,
        }


def lookup(ar, x, y):
    """(row, col) in ar["rows"] of the sample nearest EPSG:25833 point (x, y), or None outside the tiles."""
    tm, pm, st, n = ar["tile_m"], ar["pixel_m"], ar["stride"], ar["per_tile"]
    tx, ty = ar["tiles"]
    ix, iy = int((x - ar["x0"]) // tm), int((ar["y1"] - y) // tm)
    if not (0 <= ix < tx and 0 <= iy < ty):
        return None
    px = (x - ar["x0"] - ix * tm) / pm
    py = (ar["y1"] - y - iy * tm) / pm
    kx = min(n - 1, max(0, round((px - 1.5) / st)))
    ky = min(n - 1, max(0, round((py - 1.5) / st)))
    return iy * n + ky, ix * n + kx
