// Culture advisor ("Keeper of Wonders"): Norway's wonders (UNESCO World Heritage and natural superlatives) and the
// 2025 Storting election by kommune.
import { esc, fin, el as mk, colorScale } from "../core/util.js";
import { int, pct, money, count3 } from "../core/fmt.js";
import { barList, shareBar, histogram } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, segmented, mapPicker, sourcesHtml } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { frameBox, focusPoint } from "../core/frame.js";

const KIND = {
  natural: { label: "Nature", color: "#6aa84f" },
  university: { label: "Universities", color: "#4a86d6" },
  landmark: { label: "Landmarks", color: "#e0b54c" },
};
const RULE_TITLE = { unesco_natural: "Natural World Heritage", unesco_cultural: "Cultural World Heritage", superlative: "Natural superlatives", national_park: "National parks", landmark: "Landmarks" };
// Storting parties (counties.json vote_* columns), in the usual left-to-right order, with their party colours.
const PARTIES = [
  ["r", "Red (R)", "#8b1a1a"], ["sv", "Socialist Left (SV)", "#c8365f"], ["ap", "Labour (Ap)", "#e4202c"], ["sp", "Centre (Sp)", "#2f8f3a"],
  ["mdg", "Green (MDG)", "#5a9a3a"], ["krf", "Christian Democrats (KrF)", "#f2b51c"], ["v", "Liberal (V)", "#1d8a87"], ["h", "Conservative (H)", "#2f6ecc"],
  ["frp", "Progress (FrP)", "#1b3e78"],
];

export async function mount(ctx) {
  const { app, data, el, link } = ctx;
  const won = await app.loadData("wonders");
  const { states: stLevel, metros: counties } = data.levels; // every city is a kommune

  // --- headline -------------------------------------------------------------------------------------------------
  const wonders = (won?.wonders || []).map((w) => ({ ...w, key: w.id }));
  const byKind = (k) => wonders.filter((w) => w.kind === k).length;
  const tileEl = mk("div");
  el.appendChild(tileEl);
  const drawTiles = (dis) => {
    const unesco = wonders.filter((w) => String(w.rule || "").startsWith("unesco")).length;
    const oldest = wonders.filter((w) => fin(w.metrics?.designated)).sort((a, b) => a.metrics.designated - b.metrics.designated)[0];
    tileEl.innerHTML = tiles([
      { label: "Wonders", value: int(wonders.length), sub: `${byKind("natural")} natural · ${byKind("landmark")} landmarks` },
      { label: "World Heritage", value: int(unesco), sub: "UNESCO properties in mainland Norway" },
      { label: "First inscribed", value: oldest ? String(oldest.metrics.designated) : "–", sub: oldest ? oldest.short || oldest.name : "" },
    ]);
  };
  drawTiles(null);

  // --- map colour -----------------------------------------------------------------------------------------------
  const mapRow = mk("div", "adv-sec adv-mapsec");
  el.appendChild(mapRow);
  const picker = mapPicker(ctx, mapRow, {
    value: "terrain",
    options: [
      { value: "terrain", label: "Terrain", lens: () => null },
      ...(app.lensById?.get("vote_ap") ? [{ value: "ap", label: "Labour vote", lens: () => "vote_ap" }, { value: "h", label: "Conservative vote", lens: () => "vote_h" }, { value: "frp", label: "Progress vote", lens: () => "vote_frp" }] : []),
    ],
  });

  // --- wonders --------------------------------------------------------------------------------------------------
  let wonderBars = [];
  const bubbles = ctx.bubbles("wonders", {
    rMax: 9, minR: 9, alpha: 0.28,
    tip: (b) => `<b>${esc(b.it.name)}</b><br>${esc(RULE_TITLE[b.it.rule] || b.it.kind)} #${b.it.rank} · ${esc(metricText(b.it))}${b.it.curated ? `<br><span class="sub">hand-picked, not ranked by data</span>` : ""}`,
    onHover: (b) => { for (const w of wonderBars) w.setHot(b ? b.key : null); },
    onClick: (b) => flyTo(b.it),
  });
  if (won && wonders.length) {
    const wBody = section(el, { title: "Wonders", kicker: "Each chosen by a published rule", note: "Hover a wonder to find it on the map; click to fly there. World Heritage is ranked by inscription year; the natural superlatives are a curated list." });
    let kind = "all";
    segmented(wBody, {
      label: "Kind", value: kind,
      options: [{ value: "all", label: "All" }, ...Object.entries(KIND).filter(([k]) => byKind(k)).map(([k, v]) => ({ value: k, label: v.label }))],
      onChange: (v) => { kind = v; drawWonders(); },
    });
    const wHost = mk("div");
    wBody.appendChild(wHost);
    function drawWonders() {
      wHost.innerHTML = "";
      wonderBars = [];
      const vis = wonders.filter((w) => kind === "all" || w.kind === kind);
      for (const rule of won.rules || []) {
        const list = vis.filter((w) => w.rule === rule.id);
        if (!list.length) continue;
        wHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${esc(RULE_TITLE[rule.id] || rule.id)}</h4><p class="adv-note adv-rule">${esc(rule.text)}</p>`);
        const host = mk("div");
        wHost.appendChild(host);
        const val = () => null; // ranked by inscription year: no magnitude to draw
        wonderBars.push(barList(host, {
          rank: rule.id !== "superlative", compact: true, ariaLabel: RULE_TITLE[rule.id] || rule.id,
          rows: list.map((w) => ({ key: w.key, label: w.short || w.name, full: w.metrics?.note ? `${w.name}: ${w.metrics.note}` : w.name, sub: w.state, value: val(w), text: metricText(w), color: KIND[w.kind]?.color })),
          onHover: (r) => {
            const w = r ? wonders.find((x) => x.key === r.key) : null;
            link.hover(w ? { cells: new Set(w.cells && w.cells.length ? w.cells : w.cell != null ? [w.cell] : []), label: w.short || w.name } : null);
            bubbles.setHot(w ? w.key : null);
          },
          onClick: (r) => flyTo(wonders.find((x) => x.key === r.key)),
        }));
      }
      bubbles.set(vis.filter((w) => fin(w.x) && fin(w.y)).map((w) => ({ key: w.key, x: w.x, y: w.y, value: 1, color: KIND[w.kind]?.color || "#ccc", it: w })), { vMax: 1 });
    }
    drawWonders();
    wBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Map markers: <i class="dot" style="background:${KIND.natural.color}"></i>natural · <i class="dot" style="background:${KIND.landmark.color}"></i>landmark.</p>`);
  } else el.insertAdjacentHTML("beforeend", `<p class="adv-empty pad">wonders.json is not built.</p>`);
  function flyTo(w) {
    if (!w) return;
    if (w.cells && w.cells.length > 2) {
      const b = app.highlightBounds({ cells: new Set(w.cells) });
      if (b) return frameBox(app, b, { pad: 60, maxScale: 3 });
    }
    focusPoint(app, w.x, w.y, Math.min(app.cam.maxScale, Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3.2)));
  }

  // --- the 2025 Storting election -------------------------------------------------------------------------------
  const eSec = section(el, {
    title: "How Norway voted", kicker: "Storting election 2025",
    note: "Share of valid votes by kommune (SSB). The national bar weights each kommune's shares by its residents, which approximates but does not equal the official result (turnout and age differ between kommuner).",
  });
  let party = "ap", partyTable = null;
  const voteOf = (r, p) => r.v[`vote_${p}`];
  const hasVotes = counties.rows.some((r) => fin(voteOf(r, "ap")));
  if (hasVotes) {
    const natShare = (p) => {
      let a = 0, w = 0;
      for (const r of counties.rows) if (fin(voteOf(r, p)) && fin(r.v.population)) { a += voteOf(r, p) * r.v.population; w += r.v.population; }
      return w ? a / w : 0;
    };
    const parts = PARTIES.map(([p, label, color]) => ({ key: p, label, value: natShare(p), color, text: pct(natShare(p)) }));
    shareBar(eSec, {
      parts,
      onHover: (pt) => link.hover(pt ? rowsHighlight(counties, counties.rows.filter((r) => PARTIES.every(([q]) => !(voteOf(r, q) > voteOf(r, pt.key)))), { dim: true }) : null),
      onClick: (pt) => { party = pt.key; drawParty(); },
    });
    eSec.insertAdjacentHTML("beforeend", `<p class="adv-note">Hover a party to light up the kommuner where it came first; click it to rank its strongholds below.</p>`);
    const pCtl = mk("div", "adv-row");
    eSec.appendChild(pCtl);
    const pHost = mk("div");
    eSec.appendChild(pHost);
    segmented(pCtl, { label: "Party", value: party, options: PARTIES.map(([p]) => ({ value: p, label: p === "krf" ? "KrF" : p === "frp" ? "FrP" : p === "mdg" ? "MDG" : p.charAt(0).toUpperCase() + p.slice(1) })), onChange: (v) => { party = v; drawParty(); } });
    function drawParty() {
      pHost.innerHTML = "";
      if (app.lensById?.get(`vote_${party}`)) {
        const b = mk("button", "adv-mini");
        b.type = "button";
        b.textContent = "Colour the map by this party's share";
        b.addEventListener("click", () => app.setLens(`vote_${party}`));
        pHost.appendChild(b);
      }
      const rows = counties.rows.filter((r) => fin(voteOf(r, party)));
      const [, label, color] = PARTIES.find(([p]) => p === party);
      partyTable = createTable(pHost, {
        caption: `${label} by kommune`, rank: true, maxHeight: 260, search: "Search kommuner", rows,
        columns: [
          { key: "name", label: "Kommune", align: "l", width: "minmax(0,1.5fr)", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
          { key: "population", label: "People", value: (r) => r.v.population, text: (r) => count3(r.v.population) },
          { key: "share", label: "Share", value: (r) => voteOf(r, party), text: (r) => pct(voteOf(r, party)), bar: { max: Math.max(...rows.map((r) => voteOf(r, party))), color } },
        ],
        sort: { key: "share", dir: "desc" },
        onHover: (r) => link.hover(r ? rowsHighlight(counties, [r], { dim: true }) : null),
        onClick: (r) => counties.focus(r),
      });
    }
    drawParty();
  } else {
    eSec.insertAdjacentHTML("beforeend", `<p class="adv-empty">No election data in this build.</p>`);
  }

  // --- sources --------------------------------------------------------------------------------------------------
  const srcEl = mk("div");
  el.appendChild(srcEl);
  srcEl.innerHTML = sourcesHtml(data, [...(won?.sources || []), "ssb_election"], [
    "UNESCO serial and transnational properties are represented by one Norwegian component point rather than their full boundaries.",
    "The natural superlatives are a curated list with approximate reference points, not a ranking by data.",
    "Election shares are of valid votes in each kommune (SSB table 08092).",
  ]);

  const api = {
    onMapHover(h) {
      const owner = h.cell >= 0 ? app.w.raw.owner[h.cell] : -1;
      const sr = owner >= 0 ? stLevel.rows[owner] : null;
      const c = h.cell >= 0 && counties ? counties.rowAtCell(h.cell) : null;
      partyTable?.setHot(c ? c.key : null, false);
      if (h.item?.kind === "wonder") for (const w of wonderBars) w.setHot(h.item.data?.id ?? null);
    },
    onMapClick(ev) {
      if (ev.item?.kind !== "wonder") return false;
      flyTo(wonders.find((w) => w.id === ev.item.data?.id));
      return true;
    },
  };
  return api;

  function active() { return el.isConnected; }
}

function metricText(w) {
  const m = w.metrics || {};
  if (m.note) return "curated";
  if (fin(m.designated)) return `inscribed ${m.designated}`;
  if (w.kind === "university") return fin(m.students) ? `${count3(m.students)} students` : "–";
  if (w.kind === "natural") return fin(m.visits) ? `${count3(m.visits)} visits` : fin(m.designated) ? `inscribed ${m.designated}` : "–";
  if (fin(m.visits)) return `${count3(m.visits)} visits`;
  return fin(m.designated) ? `landmark since ${m.designated}` : "landmark";
}

const titleCase = (s) => String(s || "").toLowerCase().replace(/\b([a-z])/g, (c) => c.toUpperCase()).replace(/\b(And|Of|The|In)\b/g, (w) => w.toLowerCase());

/** A small SVG column chart (one column per item). */
function columnChart(items, val, label) {
  const W = 400, H = 110, m = { l: 4, r: 4, t: 6, b: 18 };
  const max = Math.max(1, ...items.map(val));
  const bw = (W - m.l - m.r) / items.length;
  const div = document.createElement("div");
  div.className = "adv-hist adv-cols-chart";
  const first = items[0]?.year, last = items[items.length - 1]?.year;
  div.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" preserveAspectRatio="none" role="img" aria-label="Events per year">
    ${items.map((it, i) => { const h = (val(it) / max) * (H - m.t - m.b); return `<g class="bin"><rect class="hit" x="${(m.l + i * bw).toFixed(2)}" y="${m.t}" width="${bw.toFixed(2)}" height="${H - m.t - m.b}"/><rect class="bar" x="${(m.l + i * bw + 0.4).toFixed(2)}" y="${(H - m.b - h).toFixed(2)}" width="${Math.max(0.5, bw - 0.8).toFixed(2)}" height="${h.toFixed(2)}" fill="#cf6a4a"/><title>${esc(label(it))}</title></g>`; }).join("")}
    <line x1="${m.l}" x2="${W - m.r}" y1="${H - m.b + 0.5}" y2="${H - m.b + 0.5}" class="axis"/>
    <text x="${m.l}" y="${H - 5}" class="tick">${first ?? ""}</text><text x="${W - m.r}" y="${H - 5}" text-anchor="end" class="tick">${last ?? ""}</text>
    <text x="${m.l + 2}" y="${m.t + 9}" class="tick">${max} max</text>
  </svg>`;
  return div;
}

