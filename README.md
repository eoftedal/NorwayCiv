# norwayciv: Norway as a strategy game, built from real data

A Norwegian adaptation of Andrej Karpathy's MIT-licensed [`usaciv`](https://karpathy.ai/usaciv/), by way of
[`franceciv`](https://github.com/arthurpham/franceciv). The browser engine, tile art, interaction model and pipeline
architecture come from those projects; this repository replaces the data spine with Norwegian public data.

**Live: [eoftedal.github.io/NorwayCiv](https://eoftedal.github.io/NorwayCiv/)**

![Mainland Norway drawn as a 4X strategy map](docs/images/hero.png)

It draws mainland Norway as a 4X strategy map: 6 km hexes with relief from ETOPO1 and land cover from NIBIO's AR50
(conifer and birch forest, open mountain, bog, glaciers, farmland), fjords and lakes, the 15 fylker and 357 kommuner,
city banners with yields, lenses, a City View, Advisors, and energy resources from hydropower to North Sea oil fields.

## What's on the map

- **Geography.** The current division: 15 fylker and 357 kommuner. Codes and official names come from SSB's KLASS
  classifications on the fetch date, and the build stops if Kartverket's outlines no longer match them.
- **Cities.** One banner per kommune, at its main town (Natural Earth populated places) or an interior point.
  Banners show the first form of the official name. Multilingual names (for example "Guovdageaidnu - Kautokeino")
  are shown in full in panels.
- **Yields.**
  - **Food:** jobs in agriculture, forestry, fishing and aquaculture.
  - **Production:** jobs in manufacturing, construction, mining and oil and gas.
  - **Science:** jobs in information and communication, real estate, and professional and scientific services.
  - **Culture:** jobs in arts, recreation and other services.
  - **Gold:** value added, from SSB's regional accounts, which are per county. It is allocated to kommuner by
    workplace employment, so kommune values are estimates. Offshore value added from the Continental Shelf (oil and
    gas) belongs to no county and is reported separately in `nation.json`.
- **Lenses.**
  - **People:** population and job density, growth 2016–2026 on today's kommuner, residents 67+, children,
    immigrants, higher education.
  - **Prosperity:** median household income, value added per resident, industry and primary-industry job shares.
  - **Land:** AR50 shares of forest, conifer, deciduous, farmland, open mountain, bog, glacier and built-up land.
  - **Elections:** 2025 Storting results for the nine parliamentary parties.
- **Resources.**
  - From NVE: hydropower (summed per kommune, ≥ 100 MW), pumped storage, and wind farms ≥ 50 MW.
  - From Sodir: producing oil and gas fields on the North Sea, Norwegian Sea and Barents Sea, sized by last year's
    production.
- **Infrastructure.** Natural Earth roads and railways (schematic), airports with SSB passenger counts, and ports
  with SSB cargo tonnage.
- **Wonders.** The eight UNESCO World Heritage sites on the mainland, plus a short curated list of natural
  superlatives (Galdhøpiggen, Jostedalsbreen, Sognefjorden, Mjøsa, Hornindalsvatnet, Saltstraumen, Nordkapp,
  Lindesnes).
- **City View.** Citizens by industry, age, education and immigrant background. Districts come from each kommune's
  job specialisation.

## Known limitations

- Value added per kommune is an allocation of county accounts by jobs, not a municipal account. The regional accounts
  use the 2020–2023 county division, so Viken, Vestfold og Telemark, and Troms og Finnmark are split onto today's
  fylker by employment.
- Population growth is blank for the 12 kommuner that received part of a kommune that was split in a reform since
  2016. There is no published basis for dividing the old figure.
- Some small cells in SSB's employment table are confidential. They are null, not zero; for example, Oslo's
  agriculture jobs.
- AR50 is read from a WMS image, so tree species and bog are decoded from hatching. Where no hatch direction is
  readable, the forest shows as mixed.
- Roads and railways are schematic Natural Earth geometry. Svalbard and Jan Mayen are not on the map.

## Quick start

Install [uv](https://docs.astral.sh/uv/), then:

```bash
uv run python -m pipeline serve        # http://127.0.0.1:8765
```

The generated data in `web/data/` is committed, so viewing needs no download. `web/` is a static site that you can
upload to any static host.

## Rebuilding the data

```bash
uv run python -m pipeline all          # fetch (cached) → process → build → check
uv run python -m unittest discover -s tests -t .
```

Downloads are cached under `data/raw/` with provenance manifests (about 200 MB, mostly AR50 tiles and Natural Earth).
Python is standard library only, except Pillow, which decodes the AR50 WMS tiles.

## Data sources

- **Statistics Norway (SSB)**, StatBank tables via PxWebApi v2:
  - 07459: population by age
  - 07984: employment by industry, by place of work and of residence
  - 06944: household income
  - 09817: immigrants
  - 09429: education
  - 11713: regional accounts
  - 08092: 2025 Storting election
  - 08507: air passengers
  - 10916: port cargo
  - KLASS 104/131: current fylker and kommuner, and code changes since 2016
- **Kartverket:** fylke and kommune outlines, via the coastline-clipped
  [robhop/fylker-og-kommuner](https://github.com/robhop/fylker-og-kommuner) extract (CC BY 4.0).
- **NIBIO:** AR50 land-resource map (WMS).
- **NVE:** hydropower and wind power plant registers.
- **Sodir (Norwegian Offshore Directorate):** field outlines and yearly production.
- **NOAA:** ETOPO1 relief.
- **Natural Earth:** neighbouring countries, lakes, rivers, roads, railways, ports and populated places.
- **OurAirports:** airport positions.
- **UNESCO:** World Heritage List.

The in-app Almanac is generated from the same source registry and download manifests.

## Architecture

The flow is **source → interim → builder → web/data**:

- `pipeline/sources/` downloads and normalises.
- `pipeline/build/` puts the data onto the hex grid and writes `web/data/*.json`.
- `web/` is dependency-free ES modules and Canvas 2D.

See `docs/DATA_CONTRACTS.md`. Norwegian geography is mapped onto the inherited schema as fylke → `state`,
kommune → `county`, and kommune → city.

## License and attribution

MIT, as upstream (`LICENSE`). Public data remains under its publishers' terms (mostly NLOD 2.0 / CC BY 4.0).

## Publishing on GitHub Pages

`.github/workflows/pages.yml` deploys `web/` on every push to `main`. In the repository settings, set
**Pages → Source** to **GitHub Actions**. The site is then served at `https://eoftedal.github.io/NorwayCiv/`. That
address is also used in `web/index.html` (social cards) and `SITE_URL` in `web/js/app/share.js`.
