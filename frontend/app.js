/* Ledger — Revenue Intelligence dashboard client.
   Vanilla JS. All charts are hand-rolled inline SVG (no chart library, no CDN).
   Data comes from the FastAPI service mounted on the same origin. */

"use strict";

const SVGNS = "http://www.w3.org/2000/svg";
const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/* ------------------------------------------------------------------ helpers */

async function api(path) {
  const res = await fetch(`/api${path}`, { headers: { Accept: "application/json" } });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(`${path} → ${res.status} ${detail}`);
  }
  return res.json();
}

function money(n, { sign = false } = {}) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  const s = n < 0 ? "−" : sign ? "+" : "";
  const a = Math.abs(n);
  if (a >= 1e6) return `${s}£${(a / 1e6).toFixed(2)}M`;
  if (a >= 1e3) return `${s}£${Math.round(a / 1e3)}K`;
  return `${s}£${Math.round(a)}`;
}

function moneyFull(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `£${Math.round(n).toLocaleString("en-GB")}`;
}

const intFmt = (n) => (n === null || n === undefined ? "—" : Math.round(n).toLocaleString("en-GB"));
const pctFmt = (r) => (r === null || r === undefined ? "—" : `${(r * 100).toFixed(1)}%`);
const titleCase = (s) => s.replace(/\w\S*/g, (t) => t[0].toUpperCase() + t.slice(1).toLowerCase());

function elem(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "html") node.innerHTML = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  for (const c of [].concat(children)) if (c) node.append(c);
  return node;
}

function s(tag, attrs = {}) {
  const node = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
}

function svgFrame(w, h) {
  const el = s("svg", { viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "xMidYMid meet", role: "img" });
  return el;
}

function countUp(node, target, format) {
  // Always show the final value first, so the figure is correct even if the
  // tab is backgrounded and rAF never runs. The animation is enhancement only.
  node.textContent = format(target);
  if (REDUCED_MOTION || !Number.isFinite(target)) return;
  const dur = 900, start = performance.now();
  function step(now) {
    const t = Math.min((now - start) / dur, 1);
    node.textContent = format(target * (1 - Math.pow(1 - t, 3)));
    if (t < 1) requestAnimationFrame(step);
    else node.textContent = format(target);
  }
  requestAnimationFrame(step);
}

function showError(msg) {
  const b = document.getElementById("error-banner");
  b.hidden = false;
  b.textContent = msg;
}

/* ------------------------------------------------------------------ charts */

function hbars(container, rows, { color = "var(--signal)", fmt = money, maxHint } = {}) {
  container.textContent = "";
  const W = 520, rowH = 30, padL = 4, padR = 4, labelW = 150, valueW = 66;
  const H = rows.length * rowH + 8;
  const barMax = W - labelW - valueW - padL - padR;
  const max = maxHint || Math.max(...rows.map((r) => r.value), 1);
  const frame = svgFrame(W, H);

  rows.forEach((r, i) => {
    const y = i * rowH + 4;
    const w = Math.max((r.value / max) * barMax, 1);
    frame.append(s("text", { x: padL, y: y + rowH / 2 + 4, class: "bar-label" }));
    frame.lastChild.textContent = r.label.length > 22 ? r.label.slice(0, 21) + "…" : r.label;
    frame.append(s("rect", {
      x: padL + labelW, y: y + 5, width: w, height: rowH - 12,
      rx: 1, fill: r.color || color, opacity: r.dim ? 0.5 : 1,
    }));
    const val = s("text", { x: W - padR, y: y + rowH / 2 + 4, class: "bar-value", "text-anchor": "end" });
    val.textContent = fmt(r.value);
    frame.append(val);
  });
  container.append(frame);
}

function columns(container, rows, { color = "var(--signal)", fmt = money, highlight = [] } = {}) {
  container.textContent = "";
  const W = 520, H = 190, padB = 26, padT = 10, padX = 6;
  const max = Math.max(...rows.map((r) => r.value), 1);
  const bw = (W - padX * 2) / rows.length;
  const frame = svgFrame(W, H);
  frame.append(s("line", { x1: padX, y1: H - padB, x2: W - padX, y2: H - padB, class: "axis-line" }));

  rows.forEach((r, i) => {
    const h = (r.value / max) * (H - padB - padT);
    const x = padX + i * bw;
    const hot = highlight.includes(r.key);
    frame.append(s("rect", {
      x: x + bw * 0.16, y: H - padB - h, width: bw * 0.68, height: Math.max(h, 1),
      rx: 1, fill: hot ? "var(--proj)" : color, opacity: r.value === 0 ? 0.25 : 1,
    }));
    const lab = s("text", { x: x + bw / 2, y: H - padB + 15, class: "bar-label", "text-anchor": "middle" });
    lab.textContent = r.short;
    frame.append(lab);
  });
  container.append(frame);
}

function renderBridge(overview, forecast) {
  const host = document.getElementById("chart-bridge");
  host.textContent = "";
  const { gross, returns, net } = overview.revenue_bridge;
  const q = forecast ? forecast.points.slice(0, 3) : [];
  const fcTotal = q.length ? q.reduce((a, p) => a + p.forecast, 0) : null;
  const fcLo = q.length ? q.reduce((a, p) => a + p.lower_80, 0) : null;
  const fcHi = q.length ? q.reduce((a, p) => a + p.upper_80, 0) : null;

  const W = 900, H = 300, padB = 46, padT = 26, padX = 12;
  const cols = [
    { label: "Gross takings", from: 0, to: gross, fill: "var(--ink)", note: "12 months" },
    { label: "Returns", from: net, to: gross, fill: "var(--flag)", note: money(returns) },
    { label: "Net revenue", from: 0, to: net, fill: "var(--signal)", note: "kept" },
  ];
  if (fcTotal !== null) {
    cols.push({ label: "Next 3 months", from: 0, to: fcTotal, fill: "url(#hatch)", note: "projected · gross",
      band: [fcLo, fcHi], proj: true });
  }

  const max = Math.max(gross, fcHi || 0) * 1.12;
  const plotH = H - padB - padT;
  const y = (v) => padT + plotH - (v / max) * plotH;
  const bw = (W - padX * 2) / cols.length * 0.54;
  const gap = (W - padX * 2) / cols.length;

  const frame = svgFrame(W, H);
  const defs = s("defs");
  const pat = s("pattern", { id: "hatch", width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" });
  pat.append(s("rect", { width: 7, height: 7, fill: "var(--proj-wash)" }));
  pat.append(s("line", { x1: 0, y1: 0, x2: 0, y2: 7, stroke: "var(--proj)", "stroke-width": 2 }));
  defs.append(pat);
  frame.append(defs);
  frame.append(s("line", { x1: padX, y1: y(0), x2: W - padX, y2: y(0), class: "axis-line" }));

  let prevTopX = null, prevTopY = null;
  cols.forEach((c, i) => {
    const cx = padX + gap * i + gap / 2;
    const x = cx - bw / 2;
    const yTop = y(c.to), yBot = y(c.from);
    if (prevTopX !== null && !c.proj) {
      frame.append(s("line", { x1: prevTopX, y1: prevTopY, x2: x, y2: prevTopY, class: "connector" }));
    }
    if (c.proj) {
      frame.append(s("line", { x1: x - gap * 0.32, y1: padT, x2: x - gap * 0.32, y2: y(0), stroke: "var(--sheet-line)", "stroke-width": 1, "stroke-dasharray": "3 3" }));
    }
    frame.append(s("rect", { x, y: yTop, width: bw, height: Math.max(yBot - yTop, 2), rx: 1,
      fill: c.fill, stroke: c.proj ? "var(--proj)" : "none", "stroke-width": c.proj ? 1 : 0 }));

    if (c.band) {
      const bx = x + bw / 2;
      frame.append(s("line", { x1: bx, y1: y(c.band[0]), x2: bx, y2: y(c.band[1]), stroke: "var(--proj)", "stroke-width": 1.5 }));
      [c.band[0], c.band[1]].forEach((v) =>
        frame.append(s("line", { x1: bx - 5, y1: y(v), x2: bx + 5, y2: y(v), stroke: "var(--proj)", "stroke-width": 1.5 })));
    }

    const vlab = s("text", { x: cx, y: yTop - 8, "text-anchor": "middle", class: "bar-value" });
    vlab.textContent = money(c.to);
    frame.append(vlab);
    const nlab = s("text", { x: cx, y: y(0) + 18, "text-anchor": "middle", class: "bar-label" });
    nlab.textContent = c.label;
    frame.append(nlab);
    const nnote = s("text", { x: cx, y: y(0) + 32, "text-anchor": "middle", class: "bar-label", opacity: 0.7 });
    nnote.textContent = c.note;
    frame.append(nnote);

    prevTopX = x + bw;
    prevTopY = yTop;
  });
  host.append(frame);
}

function renderForecastChart(fc) {
  const host = document.getElementById("chart-forecast");
  host.textContent = "";
  // Drop the partial trailing month: the forecast already covers it, and keeping
  // it would put two points on the same month and drag the projection line down.
  const hist = fc.history.filter((h) => !h.partial).map((h) => ({ ...h, kind: "hist" }));
  const proj = fc.points.map((p) => ({ label: p.label, gross: p.forecast, lo: p.lower_80, hi: p.upper_80, kind: "proj" }));
  const all = hist.concat(proj);

  const W = 760, H = 300, padB = 40, padT = 20, padL = 54, padR = 14;
  const max = Math.max(...all.map((d) => d.hi || d.gross)) * 1.1;
  const plotW = W - padL - padR, plotH = H - padB - padT;
  const x = (i) => padL + (i / (all.length - 1)) * plotW;
  const y = (v) => padT + plotH - (v / max) * plotH;

  const frame = svgFrame(W, H);
  for (let g = 0; g <= 4; g++) {
    const gv = (max / 4) * g;
    frame.append(s("line", { x1: padL, y1: y(gv), x2: W - padR, y2: y(gv), class: "grid-line" }));
    const t = s("text", { x: padL - 8, y: y(gv) + 4, "text-anchor": "end", class: "bar-label" });
    t.textContent = money(gv);
    frame.append(t);
  }

  // 80% band (projection only)
  const firstProj = hist.length - 1;
  let band = `M ${x(firstProj)} ${y(hist[hist.length - 1].gross)} `;
  proj.forEach((d, k) => (band += `L ${x(firstProj + 1 + k)} ${y(d.hi)} `));
  for (let k = proj.length - 1; k >= 0; k--) band += `L ${x(firstProj + 1 + k)} ${y(proj[k].lo)} `;
  band += "Z";
  frame.append(s("path", { d: band, fill: "var(--proj-wash)", stroke: "none" }));

  // history line
  let hp = "";
  hist.forEach((d, i) => (hp += `${i ? "L" : "M"} ${x(i)} ${y(d.gross)} `));
  frame.append(s("path", { d: hp, fill: "none", stroke: "var(--signal)", "stroke-width": 2 }));

  // projection line (dashed gold), starting from last actual
  let pp = `M ${x(firstProj)} ${y(hist[hist.length - 1].gross)} `;
  proj.forEach((d, k) => (pp += `L ${x(firstProj + 1 + k)} ${y(d.gross)} `));
  frame.append(s("path", { d: pp, fill: "none", stroke: "var(--proj)", "stroke-width": 2, "stroke-dasharray": "5 4" }));

  all.forEach((d, i) => {
    const isProj = d.kind === "proj";
    const partial = d.partial;
    frame.append(s("circle", {
      cx: x(i), cy: y(d.gross), r: 3.2,
      fill: partial ? "var(--sheet)" : isProj ? "var(--proj)" : "var(--signal)",
      stroke: partial ? "var(--signal)" : isProj ? "var(--proj)" : "var(--signal)",
      "stroke-width": 1.5,
    }));
    if (i % 3 === 0 || i === all.length - 1) {
      const t = s("text", { x: x(i), y: H - padB + 16, "text-anchor": "middle", class: "bar-label" });
      t.textContent = d.label.replace(" 20", " '");
      frame.append(t);
    }
  });
  host.append(frame);
}

/* ------------------------------------------------------------------ sections */

function renderHero(ov) {
  const net = ov.revenue_bridge.net;
  countUp(document.getElementById("hero-net"), net, (v) => moneyFull(v));
  const rr = ov.revenue_bridge.return_rate;
  document.getElementById("hero-dek").textContent =
    `Gross takings of ${money(ov.revenue_bridge.gross)} less ${money(Math.abs(ov.revenue_bridge.returns))} of returns ` +
    `(${pctFmt(rr)} of gross). ${ov.period_covered.complete_months} complete months of trading.`;
}

function renderKpis(ov) {
  const host = document.getElementById("kpi-tiles");
  host.textContent = "";
  const fmtFor = { currency: money, count: intFmt, percent: pctFmt };
  ov.kpis.forEach((k) => {
    const f = fmtFor[k.format] || String;
    const tile = elem("div", { class: "tile" });
    tile.append(elem("span", { class: "caption", text: k.label }));
    tile.append(elem("div", { class: "tile-value", text: k.value === null ? "—" : f(k.value) }));
    if (k.delta_pct !== null && k.delta_pct !== undefined) {
      const dir = k.delta_pct > 0.5 ? "up" : k.delta_pct < -0.5 ? "down" : "flat";
      const arrow = dir === "up" ? "▲" : dir === "down" ? "▼" : "■";
      tile.append(elem("div", { class: `tile-delta ${dir}`, text: `${arrow} ${Math.abs(k.delta_pct).toFixed(1)}%` }));
    }
    if (k.delta_basis) tile.append(elem("span", { class: "tile-basis", text: k.delta_basis }));
    host.append(tile);
  });
}

function renderQuality(ov) {
  const host = document.getElementById("quality-body");
  host.textContent = "";
  const q = ov.data_quality;
  const labels = {
    raw_rows: "Raw rows",
    exact_duplicate_rows_removed: "Exact duplicates removed",
    non_product_rows_removed: "Non-product lines removed",
    zero_or_negative_price_rows_removed: "Zero / negative price removed",
    missing_description_rows: "Missing description",
    product_lines_kept: "Product lines kept",
    sales_lines: "Sales lines",
    return_lines: "Return lines",
    guest_revenue_share: "Guest revenue share",
    identified_customer_row_share: "Rows with a customer ID",
  };
  for (const [key, label] of Object.entries(labels)) {
    if (!(key in q)) continue;
    let v = q[key];
    if (key.endsWith("share")) v = pctFmt(v);
    else v = intFmt(v);
    const row = elem("div", { class: "quality-row" });
    row.append(elem("span", { text: label }));
    row.append(elem("span", { text: v }));
    host.append(row);
  }
}

function renderForecast(fc) {
  document.getElementById("forecast-dek").textContent =
    `${fc.method_reason.split(" had")[0].split(" won")[0]} — projected ${fc.horizon_months} months out, gross.`;
  renderForecastChart(fc);
  document.getElementById("forecast-method").textContent = fc.method.replace(/_/g, " ");
  document.getElementById("forecast-reason").textContent = fc.method_reason;

  const list = document.getElementById("backtest-list");
  list.textContent = "";
  Object.entries(fc.backtest.all_models).forEach(([name, mape]) => {
    const li = elem("li", { class: name === fc.method ? "chosen" : "" });
    li.append(elem("span", { text: name.replace(/_/g, " ") }));
    li.append(elem("span", { text: `${mape.toFixed(1)}%` }));
    list.append(li);
  });

  const cav = document.getElementById("forecast-caveats");
  cav.textContent = "";
  fc.caveats.forEach((c) => cav.append(elem("li", { text: c })));
}

function renderSegments(seg) {
  document.getElementById("risk-callout").innerHTML =
    `<strong>${moneyFull(seg.revenue_at_risk)}</strong> of identified lifetime revenue sits with ` +
    `${seg.customers_at_risk} customers who have gone quiet — win-back candidates.`;

  hbars(
    document.getElementById("chart-segments"),
    seg.segments.map((r) => ({ label: r.segment, value: r.revenue })),
    { color: "var(--signal)" }
  );

  const tb = document.querySelector("#segments-table tbody");
  tb.textContent = "";
  seg.segments.forEach((r) => {
    const tr = elem("tr");
    tr.append(elem("td", { text: r.segment }));
    tr.append(elem("td", { class: "num", text: intFmt(r.customers) }));
    tr.append(elem("td", { class: "num", text: money(r.revenue) }));
    tr.append(elem("td", { class: "num", text: money(r.avg_customer_value) }));
    tr.append(elem("td", { text: r.action }));
    tb.append(tr);
  });
}

function skuRow(p, valueText, cls) {
  const tr = elem("tr");
  tr.append(elem("td", {}, elem("span", { class: "sku-name", text: titleCase(p.description), title: p.description })));
  tr.append(elem("td", { class: "num" }, elem("span", { class: cls ? `pill ${cls}` : "", text: valueText })));
  return tr;
}

function renderProducts(top, trend, returns) {
  document.getElementById("pareto-note").textContent = top.pareto_note;
  hbars(
    document.getElementById("chart-topproducts"),
    top.products.slice(0, 8).map((p) => ({ label: titleCase(p.description), value: p.revenue })),
    { color: "var(--ink)" }
  );

  document.getElementById("trend-basis").textContent = `Gaining momentum · ${trend.basis}`;
  const rising = document.querySelector("#rising-table tbody");
  const falling = document.querySelector("#falling-table tbody");
  rising.textContent = "";
  falling.textContent = "";
  trend.rising.slice(0, 5).forEach((p) =>
    rising.append(skuRow(p, `+${p.growth_pct >= 250 ? (1 + p.growth_pct / 100).toFixed(0) + "×" : p.growth_pct.toFixed(0) + "%"}`, "up")));
  trend.falling.slice(0, 5).forEach((p) =>
    falling.append(skuRow(p, `${p.growth_pct.toFixed(0)}%`, "down")));

  const rt = document.querySelector("#returns-table tbody");
  rt.textContent = "";
  returns.products.slice(0, 6).forEach((p) => rt.append(skuRow(p, money(p.returned_value), "down")));
}

function renderMarkets(geo) {
  document.getElementById("markets-dek").textContent =
    `${pctFmt(geo.domestic_share)} of revenue is domestic across ${geo.markets} markets; the rest is a thin band of high-value export accounts.`;
  hbars(
    document.getElementById("chart-countries"),
    geo.countries.map((c) => ({ label: c.country, value: c.revenue })),
    { color: "var(--signal)" }
  );
  const tb = document.querySelector("#countries-table tbody");
  tb.textContent = "";
  geo.countries.forEach((c) => {
    const tr = elem("tr");
    tr.append(elem("td", { text: c.country }));
    tr.append(elem("td", { class: "num", text: money(c.revenue) }));
    tr.append(elem("td", { class: "num", text: intFmt(c.orders) }));
    tr.append(elem("td", { class: "num", text: intFmt(c.customers) }));
    tr.append(elem("td", { class: "num", text: moneyFull(c.avg_order_value) }));
    tb.append(tr);
  });
}

function renderRhythm(pat) {
  const dark = pat.non_trading_days.length ? ` No orders land on ${pat.non_trading_days.join(", ")}.` : "";
  const peak = pat.peak_hours.map((h) => `${String(h).padStart(2, "0")}:00`).join(", ");
  document.getElementById("rhythm-dek").textContent =
    `Order flow is a weekday operation peaking around ${peak}.${dark} Set dispatch cut-offs and campaign send-times to match.`;

  columns(
    document.getElementById("chart-weekday"),
    pat.weekday_revenue.map((d) => ({ key: d.weekday, short: d.weekday.slice(0, 3), value: d.revenue })),
    { color: "var(--signal)" }
  );
  columns(
    document.getElementById("chart-hour"),
    pat.hourly_revenue.map((d) => ({ key: d.hour, short: d.hour % 3 === 0 ? String(d.hour) : "", value: d.revenue })),
    { color: "var(--signal)", highlight: pat.peak_hours }
  );
}

function renderInsights(items) {
  const host = document.getElementById("insights-list");
  host.textContent = "";
  items.forEach((it) => {
    const li = elem("li", { class: "insight" });
    li.append(elem("div", { class: `sev ${it.severity}`, text: it.severity }));
    const body = elem("div");
    body.append(elem("h3", { text: it.title }));
    body.append(elem("p", { text: it.detail }));
    li.append(body);
    host.append(li);
  });
}

/* ------------------------------------------------------------------ nav + boot */

function wireScrollSpy() {
  const links = [...document.querySelectorAll(".rail-nav a")];
  const map = new Map(links.map((l) => [l.getAttribute("href").slice(1), l]));
  const obs = new IntersectionObserver(
    (entries) => {
      entries.forEach((e) => {
        if (e.isIntersecting) {
          links.forEach((l) => l.classList.remove("active"));
          map.get(e.target.id)?.classList.add("active");
        }
      });
    },
    { rootMargin: "-20% 0px -70% 0px" }
  );
  document.querySelectorAll(".sheet").forEach((sec) => obs.observe(sec));
}

async function boot() {
  wireScrollSpy();
  const dot = document.getElementById("status-dot");
  const fresh = document.getElementById("freshness-text");

  try {
    const health = await api("/health");
    dot.className = "dot live";
    fresh.textContent = `Data through ${health.data_through} · ${health.months_observed} months`;
    document.getElementById("colophon-meta").textContent =
      `${health.environment} · v${health.version} · data through ${health.data_through}`;
  } catch (e) {
    dot.className = "dot down";
    fresh.textContent = "Service offline";
    showError(`Couldn't reach the API. Is the service running on this origin? (${e.message})`);
    return;
  }

  const results = await Promise.allSettled([
    api("/overview"),
    api("/forecast?months=6"),
    api("/customers/segments"),
    api("/products/top?n=10"),
    api("/products/trending"),
    api("/products/returns?n=8"),
    api("/geography?n=8"),
    api("/patterns"),
    api("/insights"),
  ]);
  const [ov, fc, seg, top, trend, rtn, geo, pat, ins] = results.map((r) => (r.status === "fulfilled" ? r.value : null));

  const failed = results.filter((r) => r.status === "rejected");
  if (failed.length) showError(`${failed.length} section(s) failed to load: ${failed.map((f) => f.reason.message).join("; ")}`);

  if (ov) { renderHero(ov); renderKpis(ov); renderQuality(ov); }
  if (ov && fc) renderBridge(ov, fc);
  if (fc) renderForecast(fc);
  if (seg) renderSegments(seg);
  if (top && trend && rtn) renderProducts(top, trend, rtn);
  if (geo) renderMarkets(geo);
  if (pat) renderRhythm(pat);
  if (ins) renderInsights(ins);
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", boot);
} else {
  boot();
}
