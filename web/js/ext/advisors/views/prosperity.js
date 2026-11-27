// Prosperity advisor: household incomes and value added per resident, by kommune and county.
import { esc, fin, colorScale, RAMPS } from "../core/util.js";
import { money, pct, int, count3, fmtShort } from "../core/fmt.js";
import { barList, histogram, rampLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, lensButton, sourcesHtml, topBy, frameBtn } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";

const MIN_POP = 5000; // kommuner in the rankings

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const n = data.nat;
  const { states, metros } = data.levels;
  const kommuner = metros; // every city is a kommune
  const perRes = (r) => r.v.gdp_pc;

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Household income", value: money(n.median_income), sub: "median after tax" },
    { label: "Value added per resident", value: money(fin(n.gdp) && n.population ? n.gdp / n.population : null), sub: `mainland, ${n.gdp_year || ""}` },
    { label: "Jobs per resident", value: pct(fin(n.employed) && n.population ? n.employed / n.population : null), sub: "place of work" },
  ]));

  // --- income against output ----------------------------------------------------------------------------------
  const sBody = section(el, { title: "Where the money is earned, where it is spent", note: "Each dot is a kommune: value added per resident across (an estimate: county value added allocated by jobs), median household income up, size = population. Commuter hubs sit far right because jobs are counted where people work; suburbs sit high because incomes are counted where people live. Drag a rectangle to select kommuner." });
  const sCtl = document.createElement("div");
  sCtl.className = "adv-row";
  sBody.appendChild(sCtl);
  for (const [id, label] of [["income", "Income lens"], ["gdp_capita", "Value-added lens"]]) {
    const b = lensButton(app, id, label);
    if (b) sCtl.appendChild(b);
  }
  const dens = kommuner.rows.map((r) => r.v.density).filter(fin);
  const dDom = [Math.max(0.5, Math.min(...dens)), Math.max(...dens)];
  const dColor = colorScale({ type: "seq", domain: dDom, log: true, ramp: RAMPS.heat });
  const scatter = createScatter(sBody, {
    height: 300,
    points: kommuner.rows.filter((r) => fin(perRes(r)) && fin(r.v.median_income)).map((r) => ({ key: r.key, x: perRes(r), y: r.v.median_income, s: r.v.population, c: r.v.density, label: r.name, sub: r.sub, row: r })),
    x: { label: "Value added per resident", fmt: (v) => fmtShort("nok", v), log: true },
    y: { label: "Household income", fmt: (v) => fmtShort("nok", v) },
    size: { label: "Population", fmt: count3, max: 14, min: 1.2 },
    color: (c) => dColor(c), colorLabel: "Density", colorFmt: (v) => `${fmtShort("float", v)} /km²`,
    labels: topBy(kommuner.rows, (r) => r.v.population, { n: 6 }).map((x) => x.r.key),
    onHover: (p) => { link.hover(p ? rowsHighlight(kommuner, [p.row]) : null); table.setHot(p ? p.key : null, false); },
    onClick: (p) => kommuner.focus(p.row),
    onBrush: (set) => {
      const sel = set ? kommuner.rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(kommuner, sel, { dim: true }) : null, { frame: sel.length > 1 });
      table.setSelected(set);
      selInfo.innerHTML = sel.length ? `<b>${int(sel.length)}</b> kommuner selected · ${count3(sel.reduce((a, r) => a + (r.v.population || 0), 0))} people ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>` : "";
    },
  });
  sBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.heat, domain: dDom, log: true, fmt: (v) => fmtShort("float", v), label: "People per km²" }));
  const selInfo = document.createElement("div");
  selInfo.className = "adv-brushinfo";
  sBody.appendChild(selInfo);
  const clearSel = () => { scatter.setSelected(null); table.setSelected(null); link.base(null); selInfo.innerHTML = ""; };
  selInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) clearSel(); });

  // --- income distribution ---------------------------------------------------------------------------------------
  const iBody = section(el, { title: "Household income", note: "Kommuner by median household income after tax. Hover a bar to outline those kommuner; the table lists them all." });
  const iHost = document.createElement("div");
  iBody.appendChild(iHost);
  const inc = kommuner.rows.map((r) => r.v.median_income).filter(fin);
  const incHist = histogram(iHost, {
    values: kommuner.rows.map((r) => ({ key: r.key, v: r.v.median_income, w: r.v.population })), bins: 30,
    domain: [Math.min(...inc), Math.max(...inc)], height: 120,
    fmt: (v) => fmtShort("nok", v), unitLabel: "kommuner", label: "Histogram of kommune household income",
    colorOf: (_, t) => colorScale({ type: "seq", domain: [0, 1], ramp: RAMPS.seq })(t),
    markers: fin(n.median_income) ? [{ v: n.median_income, label: `Norway ${money(n.median_income)}` }] : [],
    onHover: (bin) => link.hover(bin ? rowsHighlight(kommuner, bin.keys.map((k) => kommuner.byKey.get(k)), { dim: true }) : null),
  });
  const table = createTable(iBody, {
    caption: "Kommune incomes", rank: true, maxHeight: 260, rows: kommuner.rows.filter((r) => fin(r.v.median_income)), search: "Search kommuner",
    columns: [
      { key: "name", label: "Kommune", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "population", label: "People", value: (r) => r.v.population, text: (r) => count3(r.v.population) },
      { key: "income", label: "Income", value: (r) => r.v.median_income, text: (r) => money(r.v.median_income), bar: { max: Math.max(...inc), color: "rgba(114,186,140,.32)" } },
      { key: "gdp_pc", label: "Value/res.", value: perRes, text: (r) => money(perRes(r)), hideBelow: 430 },
    ],
    sort: { key: "income", dir: "desc" },
    onHover: (r) => { link.hover(r ? rowsHighlight(kommuner, [r]) : null); scatter.setHot(r ? r.key : null); },
    onClick: (r) => kommuner.focus(r),
  });

  // --- rankings -------------------------------------------------------------------------------------------------
  const uBody = section(el, { title: "Richest and poorest", note: `Median household income after tax. Kommuner of ${count3(MIN_POP)}+ people.` });
  const uHost = document.createElement("div");
  let uLevel = "states";
  segmented(uBody, { label: "Areas", value: uLevel, options: [{ value: "states", label: "Counties" }, { value: "metros", label: "Kommuner" }], onChange: (v) => { uLevel = v; drawU(); } });
  uBody.appendChild(uHost);
  function drawU() {
    uHost.innerHTML = "";
    const lv = uLevel === "states" ? states : kommuner;
    const min = uLevel === "states" ? 0 : MIN_POP;
    const v = (r) => r.v.median_income;
    const high = topBy(lv.rows, v, { n: 8, min });
    const low = topBy(lv.rows, v, { n: 8, min, asc: true });
    const max = Math.max(...high.map((x) => x.v));
    const nat = n.median_income;
    const mk = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: uLevel === "metros" ? x.r.sub : "", value: x.v, text: money(x.v), tone: x.v > nat * 1.03 ? "good" : x.v < nat * 0.97 ? "bad" : null, row: x.r }));
    const o = { max, onHover: (r) => link.hover(r ? rowsHighlight(lv, [r.row]) : null), onClick: (r) => lv.focus(r.row) };
    uHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Highest</h4>`);
    barList(uHost, { ...o, rows: mk(high) });
    uHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Lowest</h4>`);
    barList(uHost, { ...o, rows: mk(low) });
  }
  drawU();

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["ssb_income", "ssb_regional_accounts", "ssb_employment"], [
    "Household income is SSB's median income after tax for all private households in the kommune, not per person.",
    "Value added comes from SSB's regional accounts by county; kommune values are allocated by the kommune's share of the county's jobs, so they are estimates. Offshore oil and gas on the Continental Shelf belongs to no county and is left out.",
    "No comparable home-value, rent or kommune unemployment series is used here, so the housing and jobless charts of the US version are intentionally absent.",
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? kommuner.rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      table.setHot(r ? r.key : null);
      incHist.setHot(r ? incHist.binOf(r.v.median_income)?.i ?? null : null);
    },
    onEscape() {
      if (scatter.selected) { clearSel(); return true; }
      return false;
    },
  };
}
