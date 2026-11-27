// The advisors' data model: three "levels" (states, metros, counties) of rows with typed fields, plus the links
// between rows and the hex map (row → highlight, cell → row). Built once from app.data (counties.json optional).
//
//   level = {id, label, noun, rows: [row], fields: [field], field(key), value(row, key),
//            highlight(rows, opts) → app.state.highlight, rowAtCell(cell) → row | null, focus(row), byKey: Map}
//   row   = {key, name, sub, level, ref, v: {fieldKey: value}}
//   field = {key, label, format, unit, higher_is, source, description, lens?, group, derived?}
import { fin, ratio } from "./util.js";

// counties.json (kommune) field → lens id.
const COUNTY_LENS = {
  density: "density", income: "income", growth: "growth", seniors: "seniors", children: "children", immigrants: "immigration",
  higher_education: "higher_education", gdp_per_capita: "gdp_capita", industry: "industry", forest: "forest", crop: "farmland", developed: "developed",
  ...Object.fromEntries(["ap", "frp", "h", "sp", "sv", "r", "mdg", "krf", "v"].map((p) => [`vote_${p}`, `vote_${p}`])),
};
const VOTES = ["vote_ap", "vote_h", "vote_frp", "vote_sp", "vote_sv", "vote_r", "vote_mdg", "vote_krf", "vote_v"];
// Kommune measures rolled up to counties (and, trivially, to each kommune's own city row) as population-weighted means.
const ROLLUP = ["density", "seniors", "children", "immigrants", "higher_education", "industry", ...VOTES];
// Rolled-up means that only approximate the county's true value (vote shares are weighted by residents, not voters;
// higher education by all residents, not those aged 16+).
const APPROX = new Set([...VOTES, "higher_education"]);
// Descriptions for kommune fields (counties.json carries labels and units only).
const DESC = {
  density: "Residents ÷ area on 1 January (SSB; area from Kartverket's outlines).",
  seniors: "Residents aged 67 or older (the general retirement age) ÷ all residents, 1 January (SSB).",
  children: "Residents under 18 ÷ all residents, 1 January (SSB).",
  immigrants: "Immigrants ÷ residents, 1 January (SSB). Immigrants are people born abroad to two foreign-born parents.",
  higher_education: "Residents aged 16+ whose highest completed education is at university or university-college level (SSB).",
  industry: "Manufacturing, construction, and mining and oil and gas jobs ÷ all jobs in the kommune (SSB, place of work).",
  ...Object.fromEntries(VOTES.map((k) => [k, "Share of valid votes in the 2025 Storting election, by kommune (SSB)."])),
};
// No count/share pairs are currently rolled up.
const SUMS = [];
// AR50 land classes in states.json `land` (conifer/deciduous are part of forest and live in the lenses only).
const LAND_KEYS = ["forest", "crop", "heath", "wetland", "ice", "developed"];
export const LAND_LABEL = {
  forest: "Forest", crop: "Farmland", heath: "Open mountain & heath", wetland: "Bog", ice: "Snow & glacier", developed: "Built-up",
};
export const LAND_COLOR = {
  forest: "#3f7a3a", crop: "#d2c457", heath: "#b9ad86", wetland: "#4f9a86", ice: "#dfe8ee", developed: "#9a8f9e",
};
export { LAND_KEYS };

export function buildData(app) {
  const { cities = [], states = [], nation = {}, counties, resources, sources = [] } = app.data;
  const w = app.w;
  const grid = w.grid;
  const owner = w.raw.owner;
  const countyOf = w.raw.county || [];
  const n = grid.size;

  // --- cell indexes ---------------------------------------------------------------------------------------------
  const stateCells = new Map();
  const countyCells = new Map();
  for (let i = 0; i < n; i++) {
    const o = owner[i];
    if (!(o >= 0)) continue;
    if (!stateCells.has(o)) stateCells.set(o, []);
    stateCells.get(o).push(i);
    const c = countyOf[i];
    if (c >= 0) {
      if (!countyCells.has(c)) countyCells.set(c, []);
      countyCells.get(c).push(i);
    }
  }
  const cityByGeoid = new Map(cities.map((c) => [c.id, c]));
  // cell → metro: footprints, smaller metros first so a bigger metro's majority wins; then every city's own cell.
  const cellMetro = new Map();
  for (let k = cities.length - 1; k >= 0; k--) for (const cell of cities[k].footprint || []) cellMetro.set(cell, cities[k]);
  for (const c of cities) if (c.cell != null) cellMetro.set(c.cell, c);
  // Every city is a kommune: a hex belongs to the kommune under most of it (overrides the footprints).
  for (let i = 0; i < n; i++) {
    const k = countyOf[i];
    const c = owner[i] >= 0 && k >= 0 ? cityByGeoid.get(w.raw.counties?.[k]?.geoid) : null;
    if (c) cellMetro.set(i, c);
  }

  const srcTitle = new Map(sources.map((s) => [s.id, s]));
  const nat = nation.nation || {};
  const vintage = nation.vintage || "Statistics Norway";
  const countyVintage = counties?.vintage || "Statistics Norway";

  // --- fields ---------------------------------------------------------------------------------------------------
  const F = (key, label, format, o = {}) => ({ key, label, format, unit: o.unit || null, higher_is: o.higher_is || "neutral", source: o.source || "", description: o.description || "", lens: o.lens || null, group: o.group || "Economy", derived: !!o.derived });
  const econFields = (src) => [
    F("population", "Population", "int", { unit: "people", source: src, group: "People", description: `Residents (${vintage}).`, lens: "density" }),
    F("growth", "Growth", "signed", { unit: "population change", higher_is: "neutral", source: "ssb_population", group: "People", lens: "growth", description: `Population change ${(nat.growth_years || []).join("–")} (SSB, 1 January), on today's borders.` }),
    F("gdp", "Value added", "nok", { unit: "kroner per year", source: "ssb_regional_accounts", description: `${nation.gdp_vintage || "SSB regional accounts"}: value added at basic prices in current kroner, counted where the work is done. Kommune values are county totals allocated by jobs (estimates).` }),
    F("gdp_pc", "Value added per resident", "nok", { unit: "kroner per resident", higher_is: "good", source: "ssb_regional_accounts", lens: "gdp_capita", description: "Value added ÷ residents. Value added and population come from different years; commuter hubs score high because jobs are counted where people work." }),
    F("median_income", "Household income", "nok", { unit: "median after tax", higher_is: "good", source: "ssb_income", group: "Prosperity", description: "Median household income after tax, all private households (SSB).", lens: "income" }),
    F("employed", "Jobs (by workplace)", "int", { unit: "jobs", source: "ssb_employment", description: `Register-based jobs located in the area, 4th quarter (${vintage}).` }),
    ...(nation.yields || []).filter((y) => y.unit === "workers").map((y) => F(`y_${y.key}`, `${y.label} workers`, "int", { unit: "workers", source: "ssb_employment", group: "Yields", description: y.description })),
  ];
  const rollupFields = () => counties ? [...ROLLUP.map((k) => {
    const f = counties.fields.find((x) => x.key === k);
    if (!f) return null;
    const approx = APPROX.has(k);
    return F(k, f.label + (approx ? " ≈" : ""), f.format, {
      unit: f.unit, higher_is: f.higher_is, source: f.source || "", group: groupOf(k), lens: COUNTY_LENS[k],
      description: k === "density" ? `Residents ÷ area, summed over the area's kommuner (${countyVintage}).`
        : `${DESC[k] || f.description || f.label} Counties: rolled up from kommuner as a population-weighted mean${approx ? " (an approximation: not the county's own figure)" : ""}.`,
      derived: true,
    });
  }), ...SUMS.flatMap(([n, p]) => {
    const fn = counties.fields.find((x) => x.key === n), fp = counties.fields.find((x) => x.key === p);
    if (!fn || !fp) return [];
    return [
      F(n, fn.label, fn.format, { unit: fn.unit, source: fn.source, group: groupOf(n), description: `${fn.description} Summed over kommuner (${countyVintage}).`, derived: true }),
      F(p, fp.label, fp.format, { unit: fp.unit, source: fp.source, group: groupOf(p), lens: COUNTY_LENS[p], description: `${fp.description} Summed counts over kommuner ÷ their summed base populations (${countyVintage}).`, derived: true }),
    ];
  })].filter(Boolean) : [];

  // --- roll-ups from kommuner -------------------------------------------------------------------------------------
  const roll = { states: new Map(), metros: new Map() };
  const cRows = [];
  if (counties) {
    const col = Object.fromEntries(counties.columns.map((k, j) => [k, j]));
    counties.rows.forEach((r, i) => cRows.push({ r, i }));
    const add = (map, key, r) => {
      if (key == null) return;
      let a = map.get(key);
      if (!a) map.set(key, (a = { pop: 0, land: 0, s: {}, wt: {}, n: {}, d: {}, dn: {}, dp: {}, zp: {} }));
      const pop = r[col.population];
      if (fin(pop)) a.pop += pop;
      if (fin(r[col.land_km2])) a.land += r[col.land_km2];
      for (const k of ROLLUP) {
        if (k === "density") continue;
        const v = r[col[k]];
        if (fin(v) && fin(pop) && pop > 0) {
          a.s[k] = (a.s[k] || 0) + v * pop;
          a.wt[k] = (a.wt[k] || 0) + pop;
        }
      }
      for (const [n, p] of SUMS) {
        if (col[n] == null) continue;
        const c = r[col[n]], s = col[p] != null ? r[col[p]] : null;
        if (!fin(c)) continue;
        a.n[n] = (a.n[n] || 0) + c;
        // A county with a zero count (share 0) has no implied base: it is estimated from its population at the
        // base-to-population ratio of the other counties (if every county is zero the share stays null, not 0).
        if (fin(s) && s > 0) {
          a.d[n] = (a.d[n] || 0) + c / s;
          a.dn[n] = (a.dn[n] || 0) + c;
          if (fin(pop)) a.dp[n] = (a.dp[n] || 0) + pop;
        } else if (c === 0 && fin(pop)) a.zp[n] = (a.zp[n] || 0) + pop;
      }
    };
    for (const { r } of cRows) {
      add(roll.states, r[col.state], r);
      add(roll.metros, r[col.aav], r);
    }
  }
  const rolled = (map, key) => {
    const a = map.get(key);
    const out = {};
    if (!a) return out;
    out.density = a.land > 0 ? a.pop / a.land : null;
    out.land_km2 = a.land || null;
    for (const k of ROLLUP) if (k !== "density") out[k] = a.wt[k] ? a.s[k] / a.wt[k] : null;
    for (const [n, p] of SUMS) {
      out[n] = a.n[n] ?? null;
      const zeroBase = a.zp[n] && a.dp[n] ? (a.zp[n] * a.d[n]) / a.dp[n] : 0;
      out[p] = a.d[n] > 0 ? a.dn[n] / (a.d[n] + zeroBase) : null;
    }
    return out;
  };

  const econValues = (o) => ({
    population: o.population ?? null,
    growth: o.growth ?? null,
    gdp: o.gdp ?? o.yields?.gold ?? null,
    gdp_pc: ratio(o.gdp ?? o.yields?.gold, o.population),
    median_income: o.median_income ?? null,
    employed: o.employed ?? null,
    ...Object.fromEntries((nation.yields || []).filter((y) => y.unit === "workers").map((y) => [`y_${y.key}`, o.yields?.[y.key] ?? null])),
  });

  // --- resources by place ---------------------------------------------------------------------------------------
  const items = resources?.items || [];
  const typeById = new Map((resources?.types || []).map((t) => [t.id, t]));
  const mwByMetro = new Map();
  items.forEach((it) => {
    if (typeById.get(it.type)?.unit !== "MW" || !fin(it.value) || !it.aav) return;
    mwByMetro.set(it.aav, (mwByMetro.get(it.aav) || 0) + it.value);
  });

  // --- states ---------------------------------------------------------------------------------------------------
  const stateRows = (Array.isArray(states) ? states : []).map((s, idx) => ({
    key: s.abbr, name: s.name, sub: s.abbr, level: "states", ref: idx,
    v: {
      name: s.name, abbr: s.abbr, ...econValues(s), ...rolled(roll.states, s.abbr),
      ...Object.fromEntries(LAND_KEYS.map((k) => [`land_${k}`, s.land?.[k] ?? null])),
      energy_mw: s.energy ? s.energy.total : null,
    },
  }));
  const landFields = LAND_KEYS.map((k) => F(`land_${k}`, LAND_LABEL[k], "pct", { unit: "share of land", source: "no_ar50", group: "Land", description: `Share of the land in ${LAND_LABEL[k].toLowerCase()} (NIBIO AR50, mean over the area's hexes).`, lens: { forest: "forest", crop: "farmland", heath: "heath", wetland: "wetland", ice: "glacier", developed: "developed" }[k] || null }));
  const energyField = F("energy_mw", "Mapped power", "mw", { unit: "MW of mapped sites", source: "nve_energy", group: "Energy", description: "Capacity of the power sites mapped as resources (each type above its size threshold): not total generating capacity." });
  const states_ = makeLevel({
    id: "states", label: "Counties", noun: "county",
    rows: stateRows,
    fields: [F("name", "County", "text", { group: "Name" }), ...econFields("ssb_population"), ...rollupFields(), F("land_km2", "Area", "km2", { unit: "km²", source: "no_boundaries", group: "Land", derived: true }), ...landFields, energyField],
    highlight: (rows) => ({ states: new Set(rows.map((r) => r.ref)) }),
    rowAtCell: (cell, byKey) => (owner[cell] >= 0 ? stateRows[owner[cell]] || null : null),
    focus: (row) => app.selectState(row.ref, { fly: true }),
    cellsOf: (row) => stateCells.get(row.ref) || [],
  });

  // --- metros ---------------------------------------------------------------------------------------------------
  const metroRows = cities.map((c) => ({
    key: c.id, name: c.name, sub: (c.states || []).join("–"), level: "metros", ref: c,
    v: {
      name: c.name, states: (c.states || []).join("–"),
      ...econValues(c), ...rolled(roll.metros, c.id), energy_mw: mwByMetro.get(c.id) ?? 0,
    },
  }));
  const metroByCity = new Map(metroRows.map((r) => [r.ref, r]));
  const metros = makeLevel({
    id: "metros", label: "Kommuner", noun: "kommune",
    rows: metroRows,
    fields: [F("name", "Kommune", "text", { group: "Name" }), F("states", "County", "text", { group: "Name" }), ...econFields("ssb_population"), ...rollupFields(), F("land_km2", "Area", "km2", { unit: "km²", source: "no_boundaries", group: "Land", derived: true }), energyField],
    highlight: (rows, o = {}) => {
      const cells = new Set();
      for (const r of rows) for (const c of r.ref.footprint || [r.ref.cell]) cells.add(c);
      return { cells, cities: rows.length <= (o.ringMax ?? 30) ? new Set(rows.map((r) => r.key)) : undefined };
    },
    // A hex belongs to the kommune under most of it (every city is one kommune); footprints are the fallback.
    rowAtCell: (cell) => {
      const k = countyOf[cell];
      const c = (k >= 0 && cityByGeoid.get(w.raw.counties?.[k]?.geoid)) || cellMetro.get(cell);
      return c ? metroByCity.get(c) : null;
    },
    focus: (row) => app.selectCity(row.ref, { fly: true }),
    cellsOf: (row) => row.ref.footprint || [row.ref.cell],
  });

  // --- counties ---------------------------------------------------------------------------------------------------
  // In Norway every city is a kommune, so the kommune rows of counties.json are the "Kommuner" level above (their
  // columns are rolled up onto it); a separate level would only repeat it.
  let counties_ = null;

  const countiesOffMap = counties_ ? counties_.rows.filter((r) => !counties_.cellsOf(r).length).length : 0; // no hex, not even a stand-in
  return {
    app, nation, nat, vintage, countyVintage, countiesOffMap,
    levels: { states: states_, metros, counties: counties_ },
    stateCells, countyCells, cellMetro, metroByCity,
    items, typeById,
    source: (id) => srcTitle.get(id) || null,
  };
}

/** Kommune names are already short (the pipeline keeps the first of multilingual names); keep the hook. */
export function shortCounty(name) {
  return String(name || "");
}

function groupOf(k) {
  if (["population", "density", "seniors", "children", "immigrants", "growth"].includes(k)) return "People";
  if (["income", "gdp", "gdp_per_capita", "employment", "industry"].includes(k)) return "Economy";
  if (["higher_education"].includes(k)) return "Knowledge";
  if (["forest", "crop", "developed", "land_km2"].includes(k)) return "Land";
  if (["name", "state", "metro"].includes(k)) return "Name";
  if (k.startsWith("vote_")) return "Election 2025";
  return "Other";
}

function makeLevel(def) {
  const fieldByKey = new Map(def.fields.map((f) => [f.key, f]));
  const byKey = new Map(def.rows.map((r) => [r.key, r]));
  return {
    ...def,
    byKey,
    field: (k) => fieldByKey.get(k) || null,
    value: (row, k) => row.v[k] ?? null,
    numericFields: () => def.fields.filter((f) => f.format !== "text"),
    /** Add fields after the fact (optional files that load on demand); a key already present is skipped. */
    addFields(list) {
      for (const f of list) {
        if (fieldByKey.has(f.key)) continue;
        def.fields.push(f);
        fieldByKey.set(f.key, f);
      }
    },
  };
}

// --- fields from files that load on demand ------------------------------------------------------------------------
// extendData(data, names) loads the named files (districts, citizens) through app.loadData and adds their
// columns to the levels once per data model. Missing files (null) add nothing. Returns the loaded files by name.
const F4 = (key, label, format, o = {}) => ({ key, label, format, unit: o.unit || null, higher_is: o.higher_is || "neutral", source: o.source || "", description: o.description || "", lens: o.lens || null, group: o.group || "Other", derived: !!o.derived });

export async function extendData(data, names) {
  const app = data.app;
  const files = Object.fromEntries(await Promise.all(names.map(async (n) => [n, await app.loadData(n).catch(() => null)])));
  data.extended ??= new Set();
  for (const n of names) {
    if (data.extended.has(n) || !files[n]) continue;
    data.extended.add(n);
    try {
      if (n === "districts") extendDistricts(data, files[n]);
      if (n === "citizens") extendCitizens(data, files[n]);
    } catch (err) {
      console.error(`advisors: could not add the ${n} columns`, err);
    }
  }
  return files;
}

function extendDistricts(data, d) {
  const { metros, counties } = data.levels;
  const cat = new Map((d.catalog || []).map((c) => [c.id, c]));
  const vint = d.vintage || "Statistics Norway";
  const lb = (x) => (x?.lower_bound ? " (at least)" : "");
  metros.addFields([
    F4("city_type", "City type", "text", { source: "ssb_employment", group: "Districts", description: `The city's badge: named after its strongest exceptionally concentrated district when one passes the badge override, otherwise its strongest district; a speciality nickname is used when one is at least 3× the national share of jobs (${vint}). Blank: no district passes (a diversified economy).` }),
    F4("districts", "Districts", "text", { source: "ssb_employment", group: "Districts", description: `Industry districts the kommune qualifies for, strongest first. ${d.rule?.text || ""}` }),
    F4("n_districts", "Number of districts", "int", { source: "ssb_employment", group: "Districts", description: "How many districts pass the rule (up to 5)." }),
    F4("qcew_jobs", "Jobs (SSB)", "int", { unit: "jobs, where people work", source: "ssb_employment", group: "Districts", description: `Register-based jobs (${vint}). Counted where people work, not where they live.` }),
    F4("top_industry", "Most specialised industry", "text", { source: "ssb_employment", group: "Districts", description: "The industry group (of the 17 SIC2007 groups) with the highest location quotient." }),
    F4("top_lq", "Its location quotient", "lq", { unit: "× Norway's share of jobs", source: "ssb_employment", group: "Districts", description: "Location quotient of the most specialised industry: its share of the kommune's jobs ÷ its share of Norway's jobs." }),
  ]);
  for (const r of metros.rows) {
    const c = d.cities?.[r.key];
    const top = c?.top?.[0];
    Object.assign(r.v, {
      city_type: c?.badge?.label ?? null,
      districts: c ? (c.districts || []).map((x) => cat.get(x.id)?.name || x.id).join(", ") || null : null,
      n_districts: c ? (c.districts || []).length : null,
      qcew_jobs: c?.emp ?? null,
      top_industry: top ? `${d.industries?.[top.naics]?.title || data.nation.industries?.[top.naics] || top.naics}${lb(top)}` : null,
      top_lq: top?.lq ?? null,
    });
  }
  if (counties && d.counties) {
    counties.addFields([
      F4("districts", "Districts", "text", { source: "ssb_employment", group: "Districts", description: `Industry districts the kommune qualifies for, strongest first (${vint}). ${d.rule?.county_note || ""}` }),
      F4("qcew_jobs", "Jobs (SSB)", "int", { unit: "jobs, where people work", source: "ssb_employment", group: "Districts", description: `Register-based jobs (${vint}).` }),
    ]);
    for (const r of counties.rows) {
      const c = d.counties[r.key];
      r.v.districts = c ? (c.districts || []).map((x) => cat.get(x[0])?.name || x[0]).join(", ") || null : null;
      r.v.qcew_jobs = c?.emp ?? null;
    }
  }
}

// Citizens: a few telling shares of each row (the City View draws the whole mix as person icons).
const CZ = [
  ["workforce", "farmer", "Primary industries"], ["workforce", "maker", "Industry, oil & energy"], ["workforce", "engineer", "Tech & professional"],
  ["workforce", "clerk", "Public administration"], ["workforce", "healer", "Health & care"], ["workforce", "service", "Trade & services"],
  ["age", "child", "Children under 18"], ["age", "young", "Residents 18–29"], ["age", "elder", "Residents 67+"],
  ["education", "graduate", "University over 4 years"],
  ["nativity", "native_abroad", "Born in Norway to immigrants"], ["nativity", "foreign_born", "Immigrants"],
];
function extendCitizens(data, cz) {
  const { metros } = data.levels;
  const vint = cz.vintage || "Statistics Norway";
  const label = new Map(Object.entries(cz.groups || {}).flatMap(([row, list]) => list.map((g) => [`${row}.${g.key}`, g.label])));
  const rowDesc = cz.rows || {};
  const grp = { workforce: "Citizens: work", age: "Citizens: age", education: "Citizens: education", nativity: "Citizens: origin" };
  metros.addFields([
    ...CZ.map(([row, key, lbl]) => F4(`cz_${key}`, lbl, "pct", {
      unit: `share of the row`, source: "ssb_population", group: grp[row],
      description: `${label.get(`${row}.${key}`) || lbl}: share of ${(rowDesc[row] || row).toLowerCase()} (${vint}).`,
    })),
    F4("cz_median_age", "Median age", "years", { unit: "years", source: "ssb_population", group: grp.age, description: `Median age of residents (${vint}), when published in the citizen file.` }),
    F4("cz_degree", "University degree", "pct", { unit: "of residents 16+", source: "ssb_education", group: grp.education, description: `Residents aged 16+ whose highest completed education is at university level (${vint}).` }),
    F4("cz_specialist", "Most over-represented citizen", "text", { source: "ssb_population", group: "Citizens", description: `The category most over-represented against the national share (at least 1.5×). ${cz.rule?.text || ""}` }),
  ]);
  for (const r of metros.rows) {
    const c = cz.cities?.[r.key];
    for (const [row, key] of CZ) r.v[`cz_${key}`] = c?.[row]?.shares?.[key] ?? null;
    r.v.cz_median_age = c?.age?.median ?? null;
    r.v.cz_degree = c?.education?.bachelors_plus ?? null;
    const sp = (c?.specialists || []).find((s) => s.ratio >= 1);
    r.v.cz_specialist = sp ? `${label.get(`${sp.row}.${sp.key}`) || sp.key} ×${sp.ratio.toFixed(1)}${c.reliable === false ? " (small: rough)" : ""}` : null;
  }
}

/** The highlight for a set of rows of one level, with defaults (gold outline, other land dimmed when asked). */
export function rowsHighlight(level, rows, opts = {}) {
  if (!level || !rows || !rows.length) return null;
  const one = rows.length === 1 ? rows[0] : null;
  const label = opts.label ?? (one ? (one.level === "states" ? one.name : `${one.full || one.name}${one.sub ? `, ${one.sub}` : ""}`) : "");
  return { ...level.highlight(rows, opts), dimOthers: !!opts.dim, color: opts.color, label };
}
