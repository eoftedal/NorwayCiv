# Data contracts (v2, Norway)

The Python pipeline and the browser agree on the JSON files in `web/data/`. All coordinates are **map kilometres** in an
Albers equal-area projection fitted to mainland Norway (standard parallels 60.2° and 68.8°N, central meridian 15°E),
origin top-left, y down. The frame also takes in the North Sea fields south-west of the mainland. The pointy-top
odd-r hex index is `row * cols + col`, with a hex radius of 6 km. `null` means unavailable; `0` is never a stand-in
for unknown (SSB's confidential `:` cells are `null`).

## Norwegian naming inherited from the original schema

| Schema name | Norwegian geography |
|---|---|
| `state`, `fips`, `abbr` | fylke (2-digit code, 3-letter display abbreviation) |
| `county`, `geoid` | kommune (4-digit code) |
| city, city `id`, `aav` | kommune (4-digit code): one banner per kommune |

The division is the one in force on the fetch date, per SSB KLASS 104 (fylker) and 131 (kommuner). `no_boundaries`
fails if Kartverket's outlines carry different codes. `name` is the first form of the official name; `official`
(interim) and city `full` carry the whole multilingual name. Money is Norwegian kroner, unit/format key `nok`.

## Pipeline conventions

- Sources (`pipeline/sources/*.py`) write `data/interim/<source>.json` and record raw-file provenance.
- Builders (`pipeline/build/*.py`) declare `REQUIRES`/`PRODUCES`. Builder interims start with `_`.
- `_world` holds `grid`, `projection`, `owner`, `county`, seven-point `county_samples`, `states`, `counties`, `water`,
  `cover` and `pct`. `owner[cell] >= 0` is Norwegian land, `-1` is water and `-2` is foreign land.
- Older population figures are carried onto today's kommune codes with the KLASS change history (`carry_forward`).
  Merges sum. Kommuner that received part of a split kommune get `null`.

## Core files

### world.json

`grid`, `width`, `height`, `margin`, plus per-cell arrays:

- `owner`, `county`, `land_share`, `elev`, `elev_max`, `water`, `relief`, `cover`
- `pct`: land-cover whole percents: `forest`, `conifer`, `deciduous`, `crop`, `heath`, `wetland`, `ice`,
  `developed`. `conifer` and `deciduous` are subsets of `forest`.

It also holds `tables` (water, relief and cover rules), `states`, `counties` and `rivers`.

Cover ids are the renderer's biome classes, mapped from AR50:

| Cover id | Biome class | AR50 class |
|---|---|---|
| 1 | deciduous forest | lauvskog |
| 2 | conifer forest | barskog |
| 3 | mixed forest | blandingsskog, or species unreadable |
| 4 | heath & open mountain | snaumark |
| 7 | farmland | jordbruk |
| 8 | bog | myr |
| 9 | built-up | ≥ 30% bebygd og samferdsel |
| 11 | snow & glacier | snøisbre |

Ids 5, 6 and 10 are unused. White AR50 pixels outside Norway are not counted as glacier.

### cities.json

One row per kommune with a population, sorted by population:

- Identity and place: `id`, `name`, `full`, `states`, `metro` (≥ 50,000), `capital` (Oslo), `x`, `y`, `cell`,
  `footprint`, `counties` (`[id]`).
- People: `population` (1 January), `pop_series`, `growth` and `growth_years`, `seniors` (67+), `immigrants`,
  `higher_education`.
- Economy:
  - `employed` and `jobs`: SSB 07984, workplace, 4th quarter.
  - `median_income`: household income after tax.
  - `gdp`: value added, estimated (see below), with `gdp_year` and `gdp_by_industry`.
  - `yields`, `ranks`, `peers`.
- Inherited US fields with no Norwegian source are `null`: `median_rent`, `home_value`, `unemployment`,
  `rent_burden`, `poverty`.

`gdp` is not GDP. It is value added at basic prices from SSB 11713 (county level, 2020–2023 division), allocated to
kommuner by workplace jobs. All its industry groups are listed in `gdp_estimated`.

### states.json

One row per fylke, with the same economic shape. Jobs come from SSB's own fylke rows (no suppressed cells lost).
`land` holds the AR50 shares `forest`, `crop`, `heath`, `wetland`, `ice` and `developed`. `energy` holds mapped
hydro and wind MW, added by the resources builder.

### nation.json

National aggregates, the `yields` definitions (gold unit `nok`), `industries`, `gdp_industries` and `notes`.
`nation.offshore_value_added` (Continental Shelf) and `svalbard_value_added` are excluded from the mainland gold
total.

### counties.json

Kommune table: `geoid`, `name`, `state`, `population`, `land_km2` (from outlines), `density`, value added (est.),
jobs, land-cover shares, income, growth, age, immigration, education, `vote_<party>` 2025, `aav` (= `geoid`) and
`cell`.

### lenses.json

Groups `people`, `prosperity`, `land` and `politics`. Kommune values are spread over the kommune's majority hexes.
Density lenses spread each kommune total over its seven-point samples, which preserves totals.

## Optional files

- **resources.json:**
  - Types `hydro` (per kommune ≥ 100 MW), `pumped_storage`, `wind` (≥ 50 MW) and `oil`/`gas`.
  - Offshore fields sit on sea hexes with `state`/`aav` `null`, and their value is the production of the latest
    complete year in million Sm³ o.e.
- **infrastructure.json:** Natural Earth road/rail links between neighbouring hexes, airports (SSB 08507
  passengers, OurAirports positions), and ports (SSB 10916 tonnes, positioned by Natural Earth or their kommune's
  town).
- **wonders.json:** UNESCO properties (`unesco_natural`, `unesco_cultural`) and `superlative` (curated, marked
  `curated: true`).
- **citizens.json** (lazy), with rows:
  - `workforce`: employed residents by the industry they work in. SSB publishes industry, not occupation, per
    kommune.
  - `age`: 0–17, 18–29, 30–66 and 67+.
  - `education`: Norwegian levels mapped to the inherited keys `less_than_hs`, `high_school`, `some_college`,
    `bachelors` and `graduate`.
  - `nativity`: no immigrant background, Norwegian-born to immigrant parents, immigrant.
  - There is no commuting row.
- **districts.json** (lazy): kommune job specialisation over SSB's 17 SIC2007 groups.
- **sources.json:** the bibliography generated from the source registry and manifests.
