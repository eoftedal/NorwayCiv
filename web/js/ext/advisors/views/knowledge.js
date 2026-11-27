// Knowledge advisor: education and the Science yield (SSB educational attainment and workplace jobs).
import { esc, fin, ratio, colorScale, robustDomain, RAMPS } from "../core/util.js";
import { money, pct, int, count3, fmtShort } from "../core/fmt.js";
import { barList, rampLegend } from "../core/charts.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, mapPicker, frameBtn, sourcesHtml, topBy } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { scienceLens } from "../core/lenses.js";

const METRO_MIN = 5000;

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const n = data.nat;
  const nation = app.data.nation;
  const { metros } = data.levels;
  const counties = metros; // every city is a kommune
  const sci = nation.yields?.find((y) => y.key === "science");
  const scienceWorkers = n.yields?.science;
  const scienceShare = ratio(scienceWorkers, n.employed);
  const wavg = (k) => {
    if (!counties) return null;
    let a = 0, w = 0;
    for (const r of counties.rows) if (fin(r.v[k]) && fin(r.v.population)) { a += r.v[k] * r.v.population; w += r.v.population; }
    return w ? a / w : null;
  };

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Science workers", value: count3(scienceWorkers), sub: `${pct(scienceShare)} of all jobs`, color: sci?.color },
    { label: "Higher education", value: pct(wavg("higher_education")), sub: "residents 16+, population-weighted kommune mean" },
  ]));

  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  const picker = mapPicker(ctx, mapRow, {
    value: counties ? "education" : "science",
    options: [
      ...(counties ? [{ value: "education", label: "Education", lens: () => "higher_education" }] : []),
      { value: "science", label: "Science jobs", lens: () => scienceLens(data) },
      { value: "terrain", label: "Terrain", lens: () => null },
    ],
  });

  // --- science yield --------------------------------------------------------------------------------------------
  const sBody = section(el, { title: "The Science yield", note: `${esc(sci?.description || "Workers in professional, scientific & technical services and information.")} Kommuner of ${count3(METRO_MIN)}+ people for the share ranking.` });
  const sHost = document.createElement("div");
  let mode = "share";
  segmented(sBody, { label: "Rank by", value: mode, options: [{ value: "share", label: "Share of jobs" }, { value: "abs", label: "Most workers" }], onChange: (v) => { mode = v; drawSci(); } });
  const sMap = document.createElement("button");
  sMap.type = "button";
  sMap.className = "adv-mini";
  sMap.textContent = "Colour the map by science jobs";
  sMap.addEventListener("click", () => picker.set("science"));
  sBody.querySelector(".adv-seg")?.after(sMap);
  sBody.appendChild(sHost);
  const share = (r) => ratio(r.v.y_science, r.v.employed);
  function drawSci() {
    sHost.innerHTML = "";
    const list = mode === "abs" ? topBy(metros.rows, (r) => r.v.y_science, { n: 12 }) : topBy(metros.rows, share, { n: 12, min: METRO_MIN });
    barList(sHost, {
      rank: true, ariaLabel: "Science leaders",
      rows: list.map((x) => ({ key: x.r.key, label: x.r.name, sub: mode === "abs" ? pct(share(x.r)) : `×${(share(x.r) / scienceShare).toFixed(2)} Norway`, value: x.v, text: mode === "abs" ? count3(x.v) : pct(x.v), color: sci?.color, row: x.r })),
      onHover: (r) => link.hover(r ? rowsHighlight(metros, [r.row]) : null),
      onClick: (r) => metros.focus(r.row),
    });
  }
  drawSci();


  // --- education vs income --------------------------------------------------------------------------------------
  const dBody = section(el, { title: "Education and income", note: "Share of residents 16+ with a university or university-college education against median household income after tax; colour = science jobs as a share of all jobs. Drag to select; hover the map to find a kommune." });
  const dCtl = document.createElement("div");
  dCtl.className = "adv-row";
  dBody.appendChild(dCtl);
  const level = "metros";
  const lv = () => metros;
  const inc = (r) => r.v.median_income;
  const unempDom = robustDomain(counties.rows.map((r) => share(r)), 0.02) || [0.02, 0.2];
  const unempColor = colorScale({ type: "seq", domain: unempDom, ramp: RAMPS.heat });
  const scatter = createScatter(dBody, {
    height: 300, points: [],
    x: { label: "Higher education", fmt: (v) => fmtShort("pct", v) },
    y: { label: "Household income", fmt: money, log: true },
    size: { label: "Population", fmt: count3, max: 14, min: 1.4 },
    color: (c) => unempColor(c), colorLabel: "Science jobs", colorFmt: (v) => pct(v),
    onHover: (p) => link.hover(p ? rowsHighlight(lv(), [p.row]) : null),
    onClick: (p) => lv().focus(p.row),
    onBrush: (set) => {
      const sel = set ? lv().rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(lv(), sel, { dim: true }) : null, { frame: sel.length > 1 });
      selInfo.innerHTML = sel.length ? `<b>${int(sel.length)}</b> kommuner · ${count3(sel.reduce((a, r) => a + (r.v.population || 0), 0))} people ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>` : "";
    },
  });
  dBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.heat, domain: unempDom, fmt: (v) => fmtShort("pct", v), label: "Science jobs (share of all jobs)" }));
  const selInfo = document.createElement("div");
  selInfo.className = "adv-brushinfo";
  dBody.appendChild(selInfo);
  const clearSel = () => { scatter.setSelected(null); link.base(null); selInfo.innerHTML = ""; };
  selInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) clearSel(); });
  function drawDeg() {
    clearSel();
    const rows = lv().rows.filter((r) => fin(r.v.higher_education) && fin(inc(r)));
    scatter.update({
      points: rows.map((r) => ({ key: r.key, x: r.v.higher_education, y: inc(r), s: r.v.population, c: share(r), label: r.name, sub: r.sub, row: r })),
      labels: topBy(rows, (r) => r.v.population, { n: 6 }).map((x) => x.r.key),
    });
  }
  drawDeg();

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["ssb_education", "ssb_employment", "ssb_income"], [
    "Science workers are jobs in information and communication plus real estate, professional, scientific and technical activities (SIC2007 58–63, 68–75), counted where people work; they cover whole industries, not only researchers.",
    "Higher education is the share of residents aged 16+ whose highest completed education is at university or university-college level (short or long); vocational college (fagskole) is not included.",
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? lv().rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
    },
    onEscape() {
      if (scatter.selected) { clearSel(); return true; }
      return false;
    },
  };
}
