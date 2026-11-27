"""Helpers for builders that place point sites (plants, airports, wonders) on the map. Not a builder."""

from __future__ import annotations

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid


def nearest_land(world, grid, x, y):
    """The hex containing (x, y) if it is Norwegian land, else the nearest Norwegian land hex."""
    exact = grid.cell_at(x, y)
    if exact >= 0 and world["owner"][exact] >= 0:
        return exact
    if exact >= 0:
        seen, frontier = {exact}, [exact]
        for _ in range(12):
            nxt = []
            for cell in frontier:
                for n in grid.neighbours(cell):
                    if n in seen:
                        continue
                    if world["owner"][n] >= 0:
                        return n
                    seen.add(n)
                    nxt.append(n)
            frontier = nxt
    def d2(i):
        cx, cy = grid.center(*grid.col_row(i))
        return (cx - x) ** 2 + (cy - y) ** 2
    return min((i for i, o in enumerate(world["owner"]) if o >= 0), key=d2)


class Locator:
    """Projects lon/lat points and finds their hex, kommune and fylke."""

    def __init__(self, world, bounds, city_ids=None):
        self.world = world
        self.grid = HexGrid(**world["grid"])
        self.proj = MapProjection(**world["projection"])
        self.kommuner = bounds["counties"]
        self.by_code = {k["geoid"]: k for k in self.kommuner}
        self.abbr = {s["fips"]: s["abbr"] for s in bounds["states"]}
        self.city_ids = city_ids
        shapes = [Shape([[self.proj(lon, lat) for lon, lat in ring] for ring in k["rings"]]) for k in self.kommuner]
        self.index = ShapeIndex(shapes, cell_km=40)

    def kommune_at(self, x, y, max_km=15):
        k = self.index.locate(x, y)
        if k >= 0:
            return self.kommuner[k]
        def d2(km):
            kx, ky = self.proj(km["lon"], km["lat"])
            return (kx - x) ** 2 + (ky - y) ** 2
        nearest = min(self.kommuner, key=d2)
        return nearest if d2(nearest) <= max_km ** 2 else None

    def geo(self, lon, lat, kommune=None):
        x, y = self.proj(lon, lat)
        k = self.by_code.get(kommune) if kommune else self.kommune_at(x, y)
        cell = nearest_land(self.world, self.grid, x, y)
        code = k["geoid"] if k else None
        return {
            "x": round(x, 1), "y": round(y, 1), "cell": cell, "county": code,
            "aav": code if code and (self.city_ids is None or code in self.city_ids) else None,
            "state": self.abbr.get(k["state_fips"]) if k else None,
        }

    def kommune_point(self, code):
        k = self.by_code[code]
        return k["lon"], k["lat"]
