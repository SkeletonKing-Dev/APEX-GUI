/* APEX dashboard. Talks to the brain only through /api (apex.brain.api). No external libraries. */
"use strict";

const CLASSES = ["centered_between_sides", "fixed_offset_from_left", "free_position"];
const CLASS_LABEL = { centered_between_sides: "Stay centred", fixed_offset_from_left: "Fixed from left",
  fixed_offset_from_right: "Fixed from right", free_position: "Free to move", unknown: "Unknown" };
const CLASS_VAR = { centered_between_sides: "--series-1", fixed_offset_from_left: "--series-2", free_position: "--series-3" };
const OUTCOME = {
  preserved: { cls: "good", icon: "✓", text: "preserved" },
  violated: { cls: "bad", icon: "✕", text: "violated" },
  possible_violation: { cls: "warn", icon: "!", text: "can move" },
  inconclusive: { cls: "neutral", icon: "?", text: "inconclusive" },
};
const ACTION = {
  warn: { cls: "bad", icon: "!", text: "warn" }, clear: { cls: "good", icon: "✓", text: "clear" },
  silent: { cls: "neutral", icon: "–", text: "silent" }, clarify: { cls: "warn", icon: "?", text: "clarify" },
  show_on_request: { cls: "neutral", icon: "i", text: "on request" },
};

const S = { state: null, view: null, selected: "", traces: [], hud: null, renders: [], model: null,
  fixtures: [], scrub: 1, playing: false, chat: null };

/* ----- helpers --------------------------------------------------------------------------- */
const $ = (id) => document.getElementById(id);
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (v, d = 1) => (v == null || Number.isNaN(v) ? "–" : (Math.round(v * 10 ** d) / 10 ** d).toString());
const lerp = (a, b, t) => a + (b - a) * t;
const badge = (m) => `<span class="badge ${m.cls}"><span aria-hidden="true">${m.icon}</span>${esc(m.text)}</span>`;
const svgEl = (tag, attrs, text) => {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  if (text != null) e.textContent = text;
  return e;
};
function toast(msg) {
  const t = $("toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.h); toast.h = setTimeout(() => { t.hidden = true; }, 2600);
}
const SCREENSHOT = new URLSearchParams(location.search).has("screenshot");
function apiSync(path, body) {
  /* Screenshot mode only: load data before the load event so headless captures are complete. */
  const x = new XMLHttpRequest(); x.open(body === undefined ? "GET" : "POST", path, false);
  if (body !== undefined) x.setRequestHeader("Content-Type", "application/json");
  x.send(body === undefined ? null : JSON.stringify(body)); return JSON.parse(x.responseText);
}
async function api(path, body) {
  if (SCREENSHOT) return apiSync(path, body);
  const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, opts);
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}
const scopeKey = (s) => (s ? `${s.document}/${s.sketch}` : "");
function viewScope() { return S.view ? S.view.scope : null; }
function latestEval() {
  const tr = S.view && S.view.trace;
  return tr && tr.diagnosis.evaluations.length ? tr.diagnosis.evaluations[0] : null;
}
function message(action, extra) {
  const scope = viewScope();
  return api("/api/message", Object.assign({ op: "diagnostic", action, scope }, extra || {}));
}

/* ----- data flow ------------------------------------------------------------------------- */
async function refresh() {
  try {
    const state = await api("/api/state");
    S.state = state;
    if (!S.hud && state.hud_steps) S.hud = { steps: state.hud_steps };
    if (S.selected) {
      const [doc, sk] = S.selected.split("/");
      const sc = (state.scopes.find((x) => x.scope.document === doc && x.scope.sketch === sk) || {}).scope;
      S.view = sc ? await api("/api/scope?" + new URLSearchParams(sc)) : null;
    } else {
      S.view = state.view;
    }
    render();
  } catch (e) { console.error(e); }
}
let refreshTimer = null;
function scheduleRefresh() { clearTimeout(refreshTimer); refreshTimer = setTimeout(refresh, 80); }

function connect() {
  const es = new EventSource("/api/events");
  es.addEventListener("hello", () => { setConn(true); refresh(); });
  es.onerror = () => setConn(false);
  es.addEventListener("chat", (ev) => { S.chat = JSON.parse(ev.data); renderChat(); });
  for (const type of ["trace", "snapshot", "hud", "focus", "decision", "intents", "rendered", "settings", "closed", "intent_view"]) {
    es.addEventListener(type, (ev) => {
      const rec = JSON.parse(ev.data);
      if (type === "trace") { S.traces.push(rec); S.traces = S.traces.slice(-80); }
      if (type === "hud") S.hud = rec;
      if (type === "rendered") { S.renders.push(rec); S.renders = S.renders.slice(-20); }
      scheduleRefresh();
    });
  }
}
function setConn(ok) { const c = $("conn"); c.textContent = ok ? "brain online" : "offline"; c.className = "pill conn " + (ok ? "ok" : "bad"); }

/* ----- render: header -------------------------------------------------------------------- */
function render() {
  renderHeader(); renderSketch(); renderPipeline(); renderIntent(); renderProbe(); renderHud(); renderGraph(); renderLog(); renderSim();
}
function renderHeader() {
  const st = S.state; if (!st) return;
  const sel = $("scope-select");
  const opts = [`<option value="">Follow the active sketch</option>`].concat(st.scopes.map((x) => {
    const k = scopeKey(x.scope);
    const tag = x.scope.epoch === "sim" ? "simulated" : x.platform || "cad";
    return `<option value="${esc(k)}" ${k === S.selected ? "selected" : ""}>${esc(x.scope.document)} / ${esc(x.scope.sketch)} (${esc(tag)})</option>`;
  }));
  sel.innerHTML = opts.join("");
  $("level-select").value = st.feedback_level;
  $("use-inferred").checked = !!st.use_inferred;
  $("inferred-warn").checked = !!st.allow_inferred_warnings;
  $("inferred-warn").disabled = !st.use_inferred;
  const sc = viewScope(); const pill = $("source-pill");
  if (!sc) { pill.textContent = "no sketch"; pill.className = "pill"; }
  else if (sc.epoch === "sim") { pill.textContent = "Simulator"; pill.className = "pill sim"; }
  else { pill.textContent = "FreeCAD live"; pill.className = "pill live"; }
}

/* ----- render: sketch -------------------------------------------------------------------- */
function geometryOf(snapshot) {
  const g = {}; for (const x of snapshot.geometry) g[x.key] = x; return g;
}
function renderSketch() {
  const svg = $("sketch"); svg.innerHTML = "";
  const v = S.view;
  if (!v) { svg.appendChild(svgEl("text", { x: 300, y: 190, "text-anchor": "middle" }, "Waiting for a sketch. Open one in FreeCAD or load a fixture below.")); $("sketch-meta").textContent = ""; return; }
  const snap = v.snapshot; const geo = geometryOf(snap); const rect = v.graph.rectangle;
  $("sketch-meta").textContent = `${snap.label || snap.scope.sketch} · revision ${snap.revision} · DoF ${snap.solver.dof == null ? "unknown" : snap.solver.dof}`;
  const ev = latestEval(); const res = ev && ev.result;
  const showWhatIf = $("whatif-toggle").checked && res && res.after && res.after.width != null;
  const t = showWhatIf ? S.scrub : 0;

  // bounds
  let xs = [], ys = [];
  for (const g of snap.geometry) {
    if (g.kind === "line") { xs.push(g.params.start[0], g.params.end[0]); ys.push(g.params.start[1], g.params.end[1]); }
    if (g.kind === "circle") { xs.push(g.params.center[0] - g.params.radius, g.params.center[0] + g.params.radius); ys.push(g.params.center[1] - g.params.radius, g.params.center[1] + g.params.radius); }
  }
  if (showWhatIf) xs.push(res.after.x_left, res.after.x_right);
  if (!xs.length) { svg.appendChild(svgEl("text", { x: 300, y: 190, "text-anchor": "middle" }, "Empty sketch")); return; }
  const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const W = 600, H = 380, pad = 56;
  const k = Math.min((W - 2 * pad) / Math.max(maxx - minx, 1), (H - 2 * pad - 30) / Math.max(maxy - miny, 1));
  const X = (x) => pad + (x - minx) * k, Y = (y) => H - pad - (y - miny) * k;
  const root = svgEl("g"); svg.appendChild(root);

  // live geometry
  for (const g of snap.geometry) {
    if (g.kind === "line") root.appendChild(svgEl("line", { x1: X(g.params.start[0]), y1: Y(g.params.start[1]), x2: X(g.params.end[0]), y2: Y(g.params.end[1]), class: g.construction ? "ghost-edge" : "edge" }));
  }
  const hole = ev ? geo[ev.target] : snap.geometry.find((g) => g.kind === "circle");
  if (rect) {
    const mid = (rect.x_left + rect.x_right) / 2;
    root.appendChild(svgEl("line", { x1: X(mid), y1: Y(rect.y_bottom) + 10, x2: X(mid), y2: Y(rect.y_top) - 10, class: "mid" }));
    root.appendChild(svgEl("text", { x: X(mid), y: Y(rect.y_bottom) + 24, "text-anchor": "middle" }, `midpoint ${fmt(mid)}`));
    // width dimension
    const yd = Y(rect.y_top) - 22;
    root.appendChild(svgEl("path", { d: `M${X(rect.x_left)},${yd + 6}V${yd - 6}M${X(rect.x_left)},${yd}H${X(rect.x_right)}M${X(rect.x_right)},${yd + 6}V${yd - 6}`, class: "dim" }));
    const wname = v.trace && v.trace.diagnosis.context.width ? v.trace.diagnosis.context.width.name || "Width" : "Width";
    root.appendChild(svgEl("text", { x: (X(rect.x_left) + X(rect.x_right)) / 2, y: yd - 6, "text-anchor": "middle", class: "label-strong" }, `${wname} ${fmt(rect.width)} mm`));
  }
  for (const g of snap.geometry) {
    if (g.kind !== "circle") continue;
    root.appendChild(svgEl("circle", { cx: X(g.params.center[0]), cy: Y(g.params.center[1]), r: Math.max(3, g.params.radius * k), class: g.construction ? "ghost-edge" : "hole" }));
    root.appendChild(svgEl("circle", { cx: X(g.params.center[0]), cy: Y(g.params.center[1]), r: 2, fill: css("--ink") }));
  }
  // what drives the hole
  if (hole && ev && rect) {
    const xd = ev.drivers.filter((d) => d.axis === "x" || d.axis === "xy");
    let label = "x is free (no constraint)";
    if (xd.length) {
      const d = xd[0];
      if (d.expression) label = `${d.detail.name || d.constraint} = ${d.expression.replace(/^\./, "")}`;
      else if (d.kind === "symmetric") label = "symmetric between corners";
      else label = `${d.detail.name || d.constraint} ${fmt(Math.abs(d.value))} mm from ${d.reference.replace("_", " ")}`;
    }
    const cx = X(hole.params.center[0]), cy = Y(hole.params.center[1]);
    if (xd.length && xd[0].kind === "distance_x" && !xd[0].expression && ["left_edge", "origin"].includes(xd[0].reference)) {
      const yy = cy + hole.params.radius * k + 16;
      root.appendChild(svgEl("path", { d: `M${X(rect.x_left)},${yy}H${cx}M${cx},${yy - 5}V${yy + 5}`, class: "dim" }));
    }
    root.appendChild(svgEl("text", { x: cx, y: cy - hole.params.radius * k - 10, "text-anchor": "middle" }, label));
  }
  // HUD ring, as drawn in FreeCAD
  const shown = S.state && S.state.shown_finding;
  if (shown && ev && ev.finding && ev.finding.id === shown && hole && t < 0.05) {
    root.appendChild(svgEl("circle", { cx: X(hole.params.center[0]), cy: Y(hole.params.center[1]), r: ev.finding.anchor.radius * k, class: "ring" }));
  }

  // the tested change
  const legend = [];
  if (showWhatIf && rect && hole) {
    const b = res.before, a = res.after;
    const xr = lerp(b.x_right, a.x_right, t), xl = lerp(b.x_left, a.x_left, t);
    const mid = (xl + xr) / 2, hx = lerp(b.x_center, a.x_center, t), r = hole.params.radius;
    const outcome = OUTCOME[res.outcome] || OUTCOME.inconclusive;
    const color = res.outcome === "preserved" ? css("--good") : res.outcome === "violated" ? css("--critical") : css("--warning");
    root.appendChild(svgEl("rect", { x: X(xl), y: Y(rect.y_top), width: X(xr) - X(xl), height: Y(rect.y_bottom) - Y(rect.y_top), class: "ghost-edge" }));
    root.appendChild(svgEl("line", { x1: X(mid), y1: Y(rect.y_bottom) + 4, x2: X(mid), y2: Y(rect.y_top) - 4, class: "ghost-mid" }));
    const expected = lerp(b.expected_x, a.expected_x, t);
    root.appendChild(svgEl("circle", { cx: X(expected), cy: Y(hole.params.center[1]), r: r * k, fill: "none", stroke: css("--good"), "stroke-width": 1.6, "stroke-dasharray": "3 3" }));
    root.appendChild(svgEl("circle", { cx: X(hx), cy: Y(hole.params.center[1]), r: r * k, class: "after-hole", stroke: color }));
    if (t > 0.98) {
      const dev = Math.abs(a.deviation_mm);
      if (dev > 0.01) {
        const yy = Y(hole.params.center[1]) + r * k + 30;
        root.appendChild(svgEl("path", { d: `M${X(hx)},${yy}H${X(expected)}M${X(hx)},${yy - 5}V${yy + 5}M${X(expected)},${yy - 5}V${yy + 5}`, stroke: color, "stroke-width": 2, fill: "none" }));
        root.appendChild(svgEl("text", { x: (X(hx) + X(expected)) / 2, y: yy + 16, "text-anchor": "middle", class: "label-strong" }, `${fmt(dev)} mm off`));
      }
      const w = res.witness && res.witness.measure;
      if (res.outcome === "possible_violation" && w && Math.abs(w.x_center - a.x_center) > 0.01) {
        root.appendChild(svgEl("circle", { cx: X(w.x_center), cy: Y(hole.params.center[1]), r: r * k, fill: "none", stroke: css("--warning"), "stroke-width": 2, "stroke-dasharray": "6 4" }));
        root.appendChild(svgEl("text", { x: X(w.x_center), y: Y(hole.params.center[1]) - r * k - 8, "text-anchor": "middle" }, "also feasible"));
      }
      root.appendChild(svgEl("text", { x: X(xr) + 6, y: Y(rect.y_top) + 14 }, `${fmt(a.width)} mm`));
      root.appendChild(svgEl("text", { x: X(mid), y: Y(rect.y_top) - 6, "text-anchor": "middle", style: `fill:${css("--accent")}` }, `new midpoint ${fmt(mid)}`));
    }
    $("whatif-label").innerHTML = `${esc(res.request_id ? "" : "")}${esc((ev.request || {}).edit ? `${ev.request.edit.name} ${fmt(ev.request.edit.from)} → ${fmt(ev.request.edit.to)} mm` : "")} ${badge(outcome)}`;
    legend.push(`<span class="key"><i style="border-color:${css("--ghost")};border-top-style:dashed"></i>after the change</span>`);
    legend.push(`<span class="key"><i style="border-color:${css("--good")};border-top-style:dashed"></i>where the intent wants the hole</span>`);
    legend.push(`<span class="key"><i style="border-color:${color}"></i>where the constraints put it</span>`);
  } else {
    $("whatif-label").textContent = res ? "" : "no change was tested for this revision";
  }
  $("sketch-legend").innerHTML = legend.join("");
}

/* ----- render: pipeline ------------------------------------------------------------------ */
function stage(name, status, detail, ms) {
  const icon = { ok: "✓", warn: "!", fail: "✕", skip: "–" }[status];
  return `<li class="stage ${status}"><span class="icon" aria-hidden="true">${icon}</span><span class="name">${esc(name)}</span>
    <span class="detail">${detail}</span><span class="ms">${ms == null ? "" : fmt(ms, 1) + " ms"}</span></li>`;
}
function renderPipeline() {
  const v = S.view, tr = v && v.trace;
  if (!v || !tr) { $("pipeline").innerHTML = stage("Snapshot", "skip", "waiting for a committed sketch", null); $("pipe-meta").textContent = ""; return; }
  const snap = v.snapshot, d = tr.diagnosis, ctx = d.context, ev = d.evaluations[0], tm = tr.timings_ms;
  const rows = [];
  rows.push(stage("Snapshot", snap.phase === "committed" ? "ok" : "warn", `rev ${snap.revision} · ${esc(snap.cause)} · ${esc(snap.phase)} · ${snap.geometry.length} geometry, ${snap.constraints.length} constraints`, tm.queue));
  rows.push(stage("Graph", ctx.rectangle ? "ok" : "skip", ctx.rectangle ? `rectangle ${fmt(ctx.rectangle.width)}×${fmt(ctx.rectangle.height)} mm · ${ctx.holes.length} hole(s) · width set by ${esc(ctx.width ? ctx.width.name || ctx.width.constraint : "–")}` : "no rectangle yet", null));
  if (ev) {
    const b = ev.belief; const st = b.source === "declared" && b.status === "resolved" ? "ok" : b.source === "none" ? "skip" : "warn";
    rows.push(stage("Intent", st, `${esc(CLASS_LABEL[b.relation] || b.relation)} · ${esc(b.source)} · ${esc(b.status)}`, tm.intent));
  } else rows.push(stage("Intent", "skip", "no target", null));
  const okPre = ctx.preconditions.filter((p) => p.ok).length;
  rows.push(stage("Rule", ctx.applicable ? "ok" : "fail", ctx.applicable ? `${okPre}/${ctx.preconditions.length} preconditions · ${esc(ctx.rule)}` : esc(ctx.unsupported.join("; ")), tm.graph_and_rule));
  if (ev && ev.result) {
    const o = OUTCOME[ev.result.outcome];
    rows.push(stage("Probe", { good: "ok", bad: "fail", warn: "warn", neutral: "warn" }[o.cls], `${o.text} · ${esc(ev.result.backend)}${ev.result.reason ? " · " + esc(ev.result.reason) : ""}`, ev.result.elapsed_s * 1000));
  } else rows.push(stage("Probe", "skip", esc(ev ? ev.note || "not run" : "not run"), null));
  if (tr.stale) rows.push(stage("Policy", "skip", "discarded: " + esc(tr.stale), null));
  else if (tr.decision) {
    const a = tr.decision.action;
    rows.push(stage("Policy", a === "warn" ? "fail" : a === "clarify" || a === "show_on_request" ? "warn" : "ok", `${esc(ACTION[a].text)} · ${esc(tr.decision.reason)}`, tm.policy_and_publish));
  }
  const shown = S.state.shown_finding && tr.finding && tr.finding.id === S.state.shown_finding;
  const ack = S.renders.filter((r) => r.publish_to_render_ms != null).slice(-1)[0];
  rows.push(stage("HUD", shown ? "fail" : "ok", shown ? `hint drawn in the sketch${ack ? " · rendered " + fmt(ack.publish_to_render_ms) + " ms after publish" : ""}` : tr.focused ? "nothing drawn" : "not the active sketch: hidden", null));
  $("pipeline").innerHTML = rows.join("");
  $("pipe-meta").textContent = `${fmt(tm.receive_to_decision, 1)} ms receive → decision${tm.capture_to_decision != null ? ` · ${fmt(tm.capture_to_decision, 0)} ms from capture` : ""}`;
}

/* ----- render: intent -------------------------------------------------------------------- */
function currentDeclaration() {
  const st = S.state, sc = viewScope(); if (!st || !sc) return null;
  const decls = st.declarations.filter((d) => (d.document == null || d.document === sc.document) && (d.sketch == null || d.sketch === sc.sketch));
  decls.sort((a, b) => ((a.document != null) + (a.sketch != null) - (b.document != null) - (b.sketch != null)) || a.seq - b.seq);
  return decls.length ? decls[decls.length - 1] : null;
}
function renderIntent() {
  const d = currentDeclaration();
  for (const b of document.querySelectorAll("[data-intent]")) b.classList.toggle("on", d ? b.dataset.intent === d.relation : b.dataset.intent === "clear");
  const dist = $("intent-distance");
  if (d && d.distance_mm != null && document.activeElement !== dist) dist.value = d.distance_mm;
  const side = d && d.relation === "fixed_offset_from_right" ? "right" : "left";
  $("intent-declared").innerHTML = d ? `Holes should <strong>${esc(d.relation.startsWith("fixed_offset") ? `stay ${fmt(d.distance_mm)} mm from the ${side} edge` : (CLASS_LABEL[d.relation] || d.relation).toLowerCase())}</strong> <span class="muted small">(${esc(d.source)}${d.exercise ? " · " + esc(d.exercise) : ""})</span>`
    : `<span class="muted">Nothing declared: the brain infers the intent from the sketch.</span>`;
  renderInUse();
  // learned belief: latest point of the temporal filter, available even when intent is declared
  const ev = latestEval(); const tl = S.view && ev ? (S.view.intent_timeline[ev.target] || []) : [];
  const last = tl.length ? tl[tl.length - 1] : null; const gate = S.model ? S.model.gate : null;
  if (!last) {
    $("belief-bars").innerHTML = `<span class="muted small">${S.state && S.state.inferrer ? "No observations yet." : "No trained model loaded (run apex train-intent)."}</span>`;
    $("belief-verdict").textContent = ""; $("belief-timeline").innerHTML = ""; $("intent-meta").textContent = S.state && S.state.inferrer ? S.state.inferrer : ""; return;
  }
  $("intent-meta").textContent = S.state.inferrer || "";
  $("belief-bars").innerHTML = CLASSES.map((c) => {
    const p = last.p[c] || 0;
    return `<div class="bar" title="${esc(CLASS_LABEL[c])}: ${fmt(p * 100)}%"><span>${esc(CLASS_LABEL[c])}</span><span class="track">
      <span class="fill" style="width:${(p * 100).toFixed(1)}%;background:var(${CLASS_VAR[c]})"></span>
      ${gate ? `<span class="gate" style="left:${gate.min_p * 100}%" title="decision threshold ${gate.min_p}"></span>` : ""}</span>
      <span class="val">${fmt(p * 100, 0)}%</span></div>`;
  }).join("");
  const sorted = CLASSES.map((c) => [c, last.p[c] || 0]).sort((a, b) => b[1] - a[1]);
  const margin = sorted[0][1] - sorted[1][1];
  const decides = gate && sorted[0][1] >= gate.min_p && margin >= gate.min_margin;
  $("belief-verdict").innerHTML = decides
    ? `${badge({ cls: "neutral", icon: "→", text: "leans" })} <strong>${esc(CLASS_LABEL[sorted[0][0]])}</strong> (p = ${fmt(sorted[0][1], 2)}, margin ${fmt(margin, 2)})${d ? " <span class='muted small'>· declared intent takes precedence</span>" : ""}`
    : `${badge({ cls: "warn", icon: "?", text: "abstains" })} the evidence does not separate <strong>${esc(CLASS_LABEL[sorted[0][0]])}</strong> from <strong>${esc(CLASS_LABEL[sorted[1][0]])}</strong> well enough to act on.`;
  drawTimeline(tl);
}
function renderInUse() {
  /* The intent the brain actually used for each hole: the same view the FreeCAD dock shows. */
  const v = S.view && S.view.intent_view; const box = $("intent-inuse");
  if (!v) { box.innerHTML = ""; return; }
  const src = { declared: { cls: "good", icon: "✓", text: "declared" }, inferred: { cls: "warn", icon: "~", text: "inferred" }, none: { cls: "neutral", icon: "–", text: "not set" } };
  box.innerHTML = `<div><span class="muted small">In use:</span> <strong>${esc(v.headline)}</strong>${!v.declared && v.holes.some((h) => h.source === "inferred" && h.status === "resolved") ? ` <span class="muted small">${v.inferred_warnings ? "· may warn (experimental)" : "· shown only"}</span>` : ""}</div>` +
    v.holes.map((h) => `<div class="small">${badge(src[h.source] || src.none)} ${esc(h.label)}: ${esc(h.text)}${h.p != null && h.source === "inferred" ? ` <span class="muted">(${fmt(h.p * 100, 0)}%)</span>` : ""}</div>`).join("");
}
function drawTimeline(tl) {
  const svg = $("belief-timeline"); svg.innerHTML = "";
  const W = 420, H = 120, l = 30, r = 96, t = 10, b = 22;
  const n = tl.length; if (n < 1) return;
  const X = (i) => l + (n === 1 ? (W - l - r) / 2 : (i * (W - l - r)) / (n - 1)), Y = (p) => t + (1 - p) * (H - t - b);
  for (const p of [0, 0.5, 1]) {
    svg.appendChild(svgEl("line", { x1: l, x2: W - r, y1: Y(p), y2: Y(p), class: "axis" }));
    svg.appendChild(svgEl("text", { x: l - 6, y: Y(p) + 4, "text-anchor": "end" }, p.toFixed(1)));
  }
  svg.appendChild(svgEl("text", { x: l, y: H - 6 }, `rev ${tl[0].revision}`));
  svg.appendChild(svgEl("text", { x: W - r, y: H - 6, "text-anchor": "end" }, `rev ${tl[n - 1].revision}`));
  const ends = [];
  for (const c of CLASSES) {
    const color = css(CLASS_VAR[c]);
    const d = tl.map((pt, i) => `${i ? "L" : "M"}${X(i)},${Y(pt.p[c] || 0)}`).join("");
    svg.appendChild(svgEl("path", { d, fill: "none", stroke: color, "stroke-width": 2, "stroke-linejoin": "round" }));
    tl.forEach((pt, i) => {
      const dot = svgEl("circle", { cx: X(i), cy: Y(pt.p[c] || 0), r: 4, fill: color, stroke: css("--surface"), "stroke-width": 2 });
      dot.appendChild(svgEl("title", {}, `rev ${pt.revision} · ${CLASS_LABEL[c]}: ${fmt((pt.p[c] || 0) * 100)}%`));
      svg.appendChild(dot);
    });
    ends.push({ c, y: Y(tl[n - 1].p[c] || 0) });
  }
  ends.sort((a, b2) => a.y - b2.y);
  for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 12) ends[i].y = ends[i - 1].y + 12;
  for (const e of ends) svg.appendChild(svgEl("text", { x: W - r + 8, y: e.y + 4 }, CLASS_LABEL[e.c]));
}

/* ----- render: probe --------------------------------------------------------------------- */
function renderProbe() {
  const ev = latestEval(); const el = $("probe");
  if (!ev) { el.innerHTML = `<p class="muted">No hole to check yet.</p>`; $("probe-meta").textContent = ""; return; }
  if (!ev.request) {
    const ctx = S.view.trace.diagnosis.context;
    el.innerHTML = `<p>${esc(ctx.applicable ? ev.note : ctx.unsupported.join("; "))}</p><p class="muted small">A probe runs only for a checkable relationship (centred or a fixed offset) on a committed, supported sketch.</p>`;
    $("probe-meta").textContent = ""; return;
  }
  const r = ev.result, req = ev.request, o = OUTCOME[r.outcome];
  const w = r.witness && r.witness.kind === "alternate_feasible" ? r.witness.measure : null;
  const row = (name, key) => `<tr><td>${name}</td><td class="num">${fmt(r.before[key], 2)}</td><td class="num">${r.after[key] == null ? "–" : fmt(r.after[key], 2)}</td>${w ? `<td class="num">${fmt(w[key], 2)}</td>` : ""}</tr>`;
  el.innerHTML = `<dl class="kv">
      <dt>edit</dt><dd>${esc(req.edit.name)} ${fmt(req.edit.from)} → ${fmt(req.edit.to)} mm</dd>
      <dt>intent</dt><dd>${esc(CLASS_LABEL[req.relationship.relation] || req.relationship.relation)}${req.relationship.distance_mm != null ? " " + fmt(req.relationship.distance_mm) + " mm" : ""}</dd>
      <dt>invariant</dt><dd>${esc(req.invariant.predicate)} (±${req.invariant.tolerance_mm} mm)</dd>
      <dt>outcome</dt><dd>${badge(o)} ${r.reason ? esc(r.reason) : ""}</dd>
    </dl>
    ${r.after && r.after.width != null ? `<table style="margin-top:8px"><thead><tr><th>x (mm)</th><th class="num">before</th><th class="num">after</th>${w ? '<th class="num">witness</th>' : ""}</tr></thead><tbody>
      ${row("left edge", "x_left")}${row("right edge", "x_right")}${row("midpoint", "midpoint")}${row("hole centre", "x_center")}${row("deviation", "deviation_mm")}
    </tbody></table>` : ""}
    <p class="muted small">${r.after && r.after.center_x_determined === false ? "The constraints do not determine the centre's x, so the result is one of many feasible positions (\"can move\"). " : ""}${(r.notes || []).map(esc).join(" ")}</p>`;
  $("probe-meta").textContent = `${r.backend} ${r.backend_version} · ${fmt(r.elapsed_s * 1000, 1)} ms · detached copy`;
}

/* ----- render: HUD ----------------------------------------------------------------------- */
function renderHud() {
  const sc = viewScope(); const tr = S.view && S.view.trace;
  const steps = S.hud && S.hud.steps ? S.hud.steps.filter((s) => s.payload.scope && sc && s.payload.scope.document === sc.document && s.payload.scope.sketch === sc.sketch) : [];
  const panel = steps.find((s) => s.id === "diag:panel"); const msg = steps.find((s) => s.id === "diag:message");
  let html = "";
  if (panel) {
    const can = (tr && tr.finding && tr.finding.status === "possible_violation");
    html += `<div class="hint-title ${can ? "can" : ""}"><span aria-hidden="true">${can ? "!" : "✕"}</span> ${esc(panel.payload.lines[0])}</div><div>${esc(panel.payload.lines[1])}</div>`;
  }
  if (msg) html += `<div style="margin-top:${panel ? 10 : 0}px">${badge(ACTION[msg.payload.action] || ACTION.show_on_request)} ${esc(msg.payload.lines[0])}</div>`;
  $("hud-body").innerHTML = html || `<span class="muted">Nothing shown. The brain stays quiet unless the evidence supports a hint.</span>`;
  $("hud-dismiss").disabled = !panel; $("hud-check").disabled = !sc;
  $("hud-dismiss").dataset.finding = panel ? panel.payload.finding_id : "";
  if (tr && tr.decision) $("decision").innerHTML = `Last decision: ${badge(ACTION[tr.decision.action])} <span class="muted">${esc(tr.decision.reason)}</span>`;
  else if (tr && tr.stale) $("decision").innerHTML = `Last result discarded: <span class="muted">${esc(tr.stale)}</span>`;
  else $("decision").textContent = "";
}

/* ----- render: constraint graph ---------------------------------------------------------- */
const SHORT = { coincident: "C", horizontal: "H", vertical: "V", distance_x: "dx", distance_y: "dy", distance: "dist", radius: "R", diameter: "Ø", symmetric: "sym", point_on_object: "on", equal: "=", parallel: "∥", perpendicular: "⊥", block: "block" };
function renderGraph() {
  const svg = $("graph"); svg.innerHTML = "";
  const v = S.view; if (!v) return;
  const g = v.graph; const ev = latestEval();
  const drivers = new Set(ev ? ev.drivers.filter((d) => d.axis === "x" || d.axis === "xy").map((d) => d.constraint) : []);
  const W = 420, geoNodes = g.nodes.filter((n) => n.group !== "constraint"), cons = g.nodes.filter((n) => n.group === "constraint");
  const pos = {};
  geoNodes.forEach((n, i) => { pos[n.id] = { x: 30 + (i * (W - 60)) / Math.max(geoNodes.length - 1, 1), y: 130 }; });
  const refs = {}; for (const e of g.edges) if (e.role !== "depends_on") (refs[e.source] = refs[e.source] || []).push(e.target);
  const labelOf = (n) => (n.label && n.label.includes("=") ? n.label.split(" = ")[0] : SHORT[n.kind] || n.kind);
  const widthOf = (n) => Math.max(20, labelOf(n).length * 6.5 + 8);
  const ROWS = [24, 60, 200, 236];
  const placed = cons.map((c, i) => ({ c, w: widthOf(c), row: i % 4,
    x: (refs[c.id] || []).reduce((s, t) => s + (pos[t] ? pos[t].x : W / 2), 0) / Math.max((refs[c.id] || []).length, 1) }));
  for (const row of [0, 1, 2, 3]) {
    const items = placed.filter((p) => p.row === row).sort((a, b) => a.x - b.x);
    for (let i = 1; i < items.length; i++) {
      const gap = (items[i - 1].w + items[i].w) / 2 + 4;
      if (items[i].x - items[i - 1].x < gap) items[i].x = items[i - 1].x + gap;
    }
    const over = items.length ? items[items.length - 1].x + items[items.length - 1].w / 2 - (W - 4) : 0;
    if (over > 0) items.forEach((p) => { p.x -= over; });
    items.forEach((p) => { pos[p.c.id] = { x: Math.max(4 + p.w / 2, p.x), y: ROWS[row] }; });
  }
  const accent = css("--accent");
  for (const e of g.edges) {
    const a = pos[e.source], b = pos[e.target]; if (!a || !b) continue;
    const hi = drivers.has(e.source);
    if (e.role === "depends_on") svg.appendChild(svgEl("path", { d: `M${a.x},${a.y}Q${(a.x + b.x) / 2},${a.y - 30} ${b.x},${b.y}`, fill: "none", stroke: accent, "stroke-width": 1.5, "stroke-dasharray": "4 3" }));
    else svg.appendChild(svgEl("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: hi ? accent : css("--grid"), "stroke-width": hi ? 2 : 1 }));
  }
  for (const n of geoNodes) {
    const p = pos[n.id]; const isHole = ev && n.id === ev.target;
    const node = svgEl("g");
    node.appendChild(svgEl("circle", { cx: p.x, cy: p.y, r: 13, fill: css("--surface"), stroke: isHole ? accent : css("--ink-2"), "stroke-width": isHole ? 2.5 : 1.5 }));
    node.appendChild(svgEl("text", { x: p.x, y: p.y + 28, "text-anchor": "middle" }, (n.label || n.id).replace(" edge", "")));
    node.appendChild(svgEl("text", { x: p.x, y: p.y + 4, "text-anchor": "middle" }, n.id));
    node.appendChild(svgEl("title", {}, `${n.id}: ${n.label}`));
    svg.appendChild(node);
  }
  for (const n of cons) {
    const p = pos[n.id]; const hi = drivers.has(n.id);
    const label = labelOf(n);
    const w = widthOf(n);
    const node = svgEl("g");
    node.appendChild(svgEl("rect", { x: p.x - w / 2, y: p.y - 10, width: w, height: 20, rx: 4, fill: hi ? accent : css("--surface-2"), stroke: hi ? accent : css("--border") }));
    node.appendChild(svgEl("text", { x: p.x, y: p.y + 4, "text-anchor": "middle", style: hi ? `fill:${css("--accent-ink")}` : "" }, label));
    node.appendChild(svgEl("title", {}, `${n.id}: ${n.label}${n.expression ? " · " + n.expression : ""}${n.driving === false ? " (reference)" : ""}`));
    svg.appendChild(node);
  }
  const facts = ev && ev.finding ? ev.finding.facts : [];
  $("facts").innerHTML = facts.length ? `<ul>${facts.map((f) => `<li>${esc(f)}</li>`).join("")}</ul>` : (drivers.size ? `Highlighted: what fixes the hole's horizontal position.` : "");
}

/* ----- render: log ----------------------------------------------------------------------- */
function renderLog() {
  const sc = viewScope();
  const rows = S.traces.filter((t) => sc && t.scope.document === sc.document && t.scope.sketch === sc.sketch).slice(-40).reverse();
  $("log").querySelector("tbody").innerHTML = rows.map((t) => {
    const a = t.decision ? ACTION[t.decision.action] : { cls: "neutral", icon: "×", text: "discarded" };
    return `<tr data-seq="${t.seq}"><td class="num">${t.revision}</td><td>${esc(t.trigger)}${t.on_request ? " (request)" : ""}</td><td>${badge(a)}</td>
      <td class="small">${esc(t.decision ? t.decision.reason : t.stale)}</td><td class="num">${fmt(t.timings_ms.receive_to_decision, 1)}</td></tr>`;
  }).join("") || `<tr><td colspan="5" class="muted">No decisions yet.</td></tr>`;
}

/* ----- render: simulator ----------------------------------------------------------------- */
function renderSim() {
  const sim = S.state && S.state.sim; if (!sim) return;
  $("fixture-chips").innerHTML = S.fixtures.map((f) => `<button class="chip ${sim.fixture === f.id ? "on" : ""}" data-fixture="${f.id}" title="${esc(f.story)}">${esc(f.title)}</button>`).join("");
  const modeSel = $("sim-mode");
  if (!modeSel.options.length) modeSel.innerHTML = Object.entries(sim.modes).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
  if (document.activeElement !== modeSel) modeSel.value = sim.params.hole_mode;
  if (document.activeElement !== $("sim-x")) $("sim-x").value = fmt(sim.params.hole_x, 2);
  if (document.activeElement !== $("sim-width")) $("sim-width").value = fmt(sim.params.width + 20, 2);
  $("sim-undo").disabled = !sim.can_undo;
  $("sim-finish").disabled = sim.params.phase === "committed";
}

/* ----- fixtures tab ---------------------------------------------------------------------- */
async function runFixtures() {
  $("run-fixtures").disabled = true;
  try {
    const rows = await api("/api/fixtures/run", { backend: "analytic" });
    const exp = (f) => (f.expected_outcome ? OUTCOME[f.expected_outcome].text : "no probe");
    $("fixtures-table").querySelector("tbody").innerHTML = rows.map((r) => {
      const f = r.fixture;
      return `<tr><td><strong>${esc(f.title)}</strong>${f.pair ? ` <span class="badge neutral">pair</span>` : ""}</td><td class="small">${esc(f.story)}</td>
        <td class="small">${esc(exp(f))} · ${esc(ACTION[f.expected_auto].text)} · ${esc(ACTION[f.expected_on_request].text)}</td>
        <td>${r.outcome ? badge(OUTCOME[r.outcome]) : '<span class="muted">none</span>'}</td>
        <td>${badge(ACTION[r.auto.action])}</td><td>${badge(ACTION[r.on_request.action])}</td>
        <td>${badge(r.pass ? { cls: "good", icon: "✓", text: "PASS" } : { cls: "bad", icon: "✕", text: "FAIL" })}</td>
        <td><button class="btn small" data-load="${f.id}">Load in simulator</button></td></tr>`;
    }).join("");
    const pass = rows.filter((r) => r.pass).length;
    $("fixtures-summary").textContent = `${pass}/${rows.length} fixtures behave as the plan specifies.`;
  } catch (e) { toast(e.message); }
  $("run-fixtures").disabled = false;
}

/* ----- model tab ------------------------------------------------------------------------- */
function renderModel() {
  const m = S.model;
  if (!m) { $("metrics-table").innerHTML = `<tr><td>No trained model loaded. Run <code>apex train-intent</code>.</td></tr>`; return; }
  $("model-version").textContent = `${m.version} · ${m.variant} · gate p ≥ ${m.gate.min_p}, margin ≥ ${m.gate.min_margin}`;
  const ev = m.evaluation; const cols = [["test", "static"], ["test", "temporal"], ["unfamiliar", "static"], ["unfamiliar", "temporal"]];
  const metric = (name, f, d = 3) => `<tr><td>${name}</td>${cols.map(([s, v]) => `<td class="num">${fmt(f(ev[s][v]), d)}</td>`).join("")}</tr>`;
  $("metrics-table").innerHTML = `<thead><tr><th></th>${cols.map(([s, v]) => `<th class="num">${s}<br>${v}</th>`).join("")}</tr></thead><tbody>
    ${metric("checkpoints", (r) => r.n, 0)}${metric("accuracy", (r) => r.accuracy)}${metric("macro F1", (r) => r.macro_f1)}
    ${metric("NLL", (r) => r.nll)}${metric("Brier", (r) => r.brier)}${metric("ECE", (r) => r.ece)}
    ${metric("coverage at gate", (r) => r.selective.coverage, 2)}${metric("risk at gate", (r) => r.selective.risk)}
    ${metric("abstains on ambiguous", (r) => (r.identifiability_slice || {}).abstention_rate, 2)}</tbody>`;
  // risk-coverage
  const svg = $("risk-chart"); svg.innerHTML = "";
  const W = 760, H = 360, l = 48, r = 96, t = 28, b = 44;
  const X = (c) => l + c * (W - l - r), Y = (v) => t + (1 - v / 0.5) * (H - t - b);
  for (const v of [0, 0.1, 0.2, 0.3, 0.4, 0.5]) {
    svg.appendChild(svgEl("line", { x1: l, x2: W - r, y1: Y(v), y2: Y(v), class: "axis" }));
    svg.appendChild(svgEl("text", { x: l - 6, y: Y(v) + 4, "text-anchor": "end" }, v.toFixed(1)));
  }
  for (const c of [0, 0.25, 0.5, 0.75, 1]) svg.appendChild(svgEl("text", { x: X(c), y: H - b + 16, "text-anchor": "middle" }, c.toFixed(2)));
  svg.appendChild(svgEl("text", { x: (l + W - r) / 2, y: H - 4, "text-anchor": "middle" }, "coverage (share of decisions kept)"));
  svg.appendChild(svgEl("text", { x: l - 6, y: 12, "text-anchor": "end" }, "risk"));
  const series = [["static", "--series-1"], ["temporal", "--series-2"]];
  for (const [name, varName] of series) {
    const pts = ev.test[name].risk_coverage; const color = css(varName);
    svg.appendChild(svgEl("path", { d: pts.map((p, i) => `${i ? "L" : "M"}${X(p.coverage)},${Y(Math.min(p.risk, 0.5))}`).join(""), fill: "none", stroke: color, "stroke-width": 2 }));
    for (const p of pts) { const dot = svgEl("circle", { cx: X(p.coverage), cy: Y(Math.min(p.risk, 0.5)), r: 4, fill: color, stroke: css("--surface"), "stroke-width": 2 }); dot.appendChild(svgEl("title", {}, `${name}: coverage ${fmt(p.coverage, 2)}, risk ${fmt(p.risk, 3)}`)); svg.appendChild(dot); }
    const last = pts[pts.length - 1];
    svg.appendChild(svgEl("text", { x: W - r + 8, y: Y(Math.min(last.risk, 0.5)) + (name === "static" ? -4 : 12) }, name));
  }
  $("risk-legend").innerHTML = series.map(([n, v]) => `<span class="key"><i style="border-color:${css(v)}"></i>${n}</span>`).join("") + `<span>target risk ${m.target_risk}</span>`;
  // weights
  const maxAbs = Math.max(...m.weights.flat().map(Math.abs), 1e-9);
  const cell = (w) => { const a = Math.min(Math.abs(w) / maxAbs, 1) * 0.55; const c = w >= 0 ? "37,125,224" : "220,60,61"; return `<td class="w" style="background:rgba(${c},${a.toFixed(2)})">${w > 0.005 ? "+" : ""}${Math.abs(w) < 0.005 ? "0.00" : w.toFixed(2)}</td>`; };
  $("weights-table").innerHTML = `<thead><tr><th>feature</th>${m.classes.map((c) => `<th class="num">${esc(CLASS_LABEL[c])}</th>`).join("")}</tr></thead><tbody>` +
    m.features.map((f, j) => `<tr><td>${esc(f)}</td>${m.classes.map((_, k) => cell(m.weights[k][j])).join("")}</tr>`).join("") + `</tbody>`;
}

/* ----- render: guide chat ---------------------------------------------------------------- */
const ORIGIN = { dashboard: "dashboard", freecad: "FreeCAD", autocad: "AutoCAD", qcad: "QCAD" };
const STATUS = { transcribing: "warn", thinking: "warn", error: "bad", done: "ok", idle: "" };
function chat(action, extra) {
  return api("/api/chat", Object.assign({ action }, extra || {})).then((r) => { S.chat = r.state; renderChat(); }).catch((e) => toast(e.message));
}
function renderChat() {
  const c = S.chat; if (!c) return;
  const active = c.active;
  $("guide-dot").hidden = !(active || (c.status && ["thinking", "transcribing"].includes(c.status.state)));
  $("chat-backend").textContent = c.enabled ? (c.backend || "") : "";
  const st = c.status || { state: "idle", text: "" };
  $("chat-status").textContent = !c.enabled ? "off" : st.state === "idle" ? (active ? "guiding" : "ready") : st.state;
  $("chat-status").className = "pill " + (!c.enabled ? "bad" : STATUS[st.state] || (active ? "live" : ""));
  for (const id of ["chat-back", "chat-next", "chat-stop"]) $(id).disabled = !active;
  $("chat-back").disabled = !active || active.index === 0;
  $("chat-clear").disabled = !c.turns.length;
  $("chat-input").disabled = !c.enabled;
  const level = $("guide-level");
  level.disabled = !c.enabled;
  if (document.activeElement !== level) level.value = c.level || "basic";
  const log = $("chat-log");
  if (!c.enabled) { log.innerHTML = `<div class="muted">${esc(c.reason)}</div>`; }
  else if (!c.turns.length && st.state !== "thinking") { log.innerHTML = `<div class="muted">No conversation yet. Ask here or in the FreeCAD dock.</div>`; }
  else {
    log.innerHTML = c.turns.map((t) => {
      if (t.role === "user") return `<div class="msg user"><div class="bubble">${esc(t.text)}</div><div class="who">from ${esc(ORIGIN[t.origin] || t.origin)}</div></div>`;
      if (t.kind === "error") return `<div class="msg bot error"><div class="bubble">${badge({ cls: "bad", icon: "!", text: "error" })} ${esc(t.text)}</div></div>`;
      if (t.kind === "note") return `<div class="msg bot note"><div class="bubble">${esc(t.text)}</div></div>`;
      const live = active && active.turn === t.id;
      const steps = t.steps.map((s, i) => {
        const cls = live ? (i < active.index ? "done" : i === active.index ? "current" : "") : "";
        return `<li class="${cls}" ${live ? `data-goto="${i}" title="Jump to this step"` : ""}><span class="n">${i + 1}</span><span class="txt">${esc(s.instruction)}${s.tool ? ` <code>${esc(s.tool)}</code>` : ""}</span></li>`;
      }).join("");
      const src = t.sources && t.sources.length ? `<div class="cites small muted">Sources: ${t.sources.map((s, i) => `[${i + 1}] ${esc(s.title)}`).join(" · ")}</div>` : "";
      return `<div class="msg bot ${live ? "live" : ""}"><div class="bubble"><div class="plan-title">${esc(t.title)}${live ? ` <span class="muted small">step ${active.index + 1} of ${active.total}</span>` : ""}</div><ol class="steps">${steps}</ol>${src}</div></div>`;
    }).join("") + (st.state === "thinking" ? `<div class="msg bot"><div class="bubble typing">Thinking<span>.</span><span>.</span><span>.</span></div></div>` : "");
    log.scrollTop = log.scrollHeight;
  }
  const turn = active ? c.turns.find((t) => t.id === active.turn) : [...c.turns].reverse().find((t) => t.kind === "plan");
  const cur = active && turn ? turn.steps[active.index] : null;
  $("chat-step-meta").textContent = active ? `${active.title} · ${active.index + 1}/${active.total}` : "";
  $("chat-current").innerHTML = cur
    ? `<div class="big-step">${esc(cur.instruction)}</div>${cur.tool ? `<div class="small">Toolbar button highlighted in FreeCAD: <code>${esc(cur.tool)}</code></div>` : ""}${cur.region ? `<div class="small">Area circled in the sketch: ${esc(cur.region)}</div>` : ""}${cur.expect ? `<div class="small muted">Advances by itself on: ${esc(cur.expect)}</div>` : ""}`
    : `<span class="muted">${st.state === "error" ? esc(st.text) : st.state === "done" ? esc(st.text) : "No active plan."}</span>`;
  $("hud-guide").hidden = !cur;
  $("hud-guide").innerHTML = cur ? `<span class="muted small">Guide · step ${active.index + 1}/${active.total}</span><div>${esc(cur.instruction)}</div>` : "";
  const sources = turn && turn.sources ? turn.sources : [];
  $("chat-sources").innerHTML = sources.length
    ? sources.map((s, i) => `<div class="source"><div><strong>[${i + 1}] ${esc(s.title)}</strong> <span class="muted small">${esc(s.source || "")}${s.score != null ? ` · score ${fmt(s.score, 2)}` : ""}</span></div><div class="small">${esc(s.snippet || "")}</div></div>`).join("")
    : `<span class="muted small">None. Retrieval adds FreeCAD documentation passages here when the knowledge base is on.</span>`;
}

/* ----- render: what the guide knows (polled while the Guide tab is open) ------------------ */
let contextTimer = null;
async function refreshContext() {
  try {
    const c = await api("/api/guide-context");
    $("ctx-meta").textContent = !c.enabled ? "guide off" : c.has_state ? `${c.history.length} change(s) recorded` : "no CAD state yet";
    const tools = c.tools
      ? `\n\nTools listed with the last question: ${c.tools.core} core tools, plus ${c.tools.retrieved.length} retrieved for it:\n`
        + (c.tools.retrieved.map((t) => `- ${t.label} (${t.tool}, ${t.reason})`).join("\n") || "- none")
      : "";
    $("chat-context").textContent = (!c.enabled ? c.reason
      : c.has_state ? c.text : "No CAD state yet. It arrives when the FreeCAD plugin connects.\n\n" + c.text) + tools;
  } catch (e) { /* dashboard offline: keep the last text */ }
}
function watchContext(on) {
  clearInterval(contextTimer); contextTimer = null;
  if (on) { refreshContext(); if (!SCREENSHOT) contextTimer = setInterval(refreshContext, 2000); }
}

/* ----- events ---------------------------------------------------------------------------- */
function bind() {
  for (const b of document.querySelectorAll(".tabs button")) b.addEventListener("click", () => {
    document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
    document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x.id === "tab-" + b.dataset.tab));
    if (b.dataset.tab === "model") renderModel();
    watchContext(b.dataset.tab === "guide");
    if (b.dataset.tab === "fixtures" && !$("fixtures-table").querySelector("tbody").children.length) runFixtures();
  });
  $("scope-select").addEventListener("change", (e) => { S.selected = e.target.value; refresh(); });
  $("level-select").addEventListener("change", (e) => api("/api/message", { op: "diagnostic", action: "feedback", level: e.target.value }));
  $("use-inferred").addEventListener("change", (e) => api("/api/settings", { use_inferred: e.target.checked }).then(refresh));
  $("inferred-warn").addEventListener("change", (e) => api("/api/settings", { allow_inferred_warnings: e.target.checked }).then(refresh));
  $("theme-toggle").addEventListener("click", () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("apex-theme", root.dataset.theme); } catch (e) { /* storage unavailable */ }
    render(); renderModel();
  });
  const declare = (rel) => {
    if (!viewScope()) return toast("Open or load a sketch first.");
    if (rel === "clear") return message("clear_intent");
    const extra = { relation: rel, source: "learner" };
    if (rel.startsWith("fixed_offset")) extra.distance_mm = parseFloat($("intent-distance").value);
    return message("intent", extra);
  };
  for (const b of document.querySelectorAll("[data-intent]")) b.addEventListener("click", () => {
    const rel = b.dataset.intent; const v = S.view && S.view.intent_view;
    const hole = v && v.holes.length ? v.holes[0] : null;
    if (hole && rel === "fixed_offset_from_left") $("intent-distance").value = hole.offset_left_mm;
    if (hole && rel === "fixed_offset_from_right") $("intent-distance").value = hole.offset_right_mm;
    declare(rel);
  });
  $("intent-distance").addEventListener("change", () => {
    const d = currentDeclaration(); if (d && d.relation.startsWith("fixed_offset")) declare(d.relation);
  });
  $("chat-form").addEventListener("submit", (e) => {
    e.preventDefault(); const text = $("chat-input").value.trim(); if (!text) return;
    $("chat-input").value = ""; chat("ask", { text });
  });
  $("chat-back").addEventListener("click", () => chat("back"));
  $("chat-next").addEventListener("click", () => chat("next"));
  $("chat-stop").addEventListener("click", () => chat("stop"));
  $("chat-clear").addEventListener("click", () => chat("clear"));
  $("guide-level").addEventListener("change", (e) => chat("level", { level: e.target.value }));
  $("chat-log").addEventListener("click", (e) => { const li = e.target.closest("[data-goto]"); if (li) chat("goto", { index: +li.dataset.goto }); });
  $("hud-check").addEventListener("click", () => message("check"));
  $("hud-dismiss").addEventListener("click", () => message("dismiss", { finding_id: $("hud-dismiss").dataset.finding }));
  $("log").addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-seq]"); if (!tr) return;
    const rec = S.traces.find((t) => String(t.seq) === tr.dataset.seq);
    const pre = $("inspect"); pre.hidden = false; pre.textContent = JSON.stringify(rec, null, 1);
  });
  // whatif
  $("whatif-toggle").addEventListener("change", renderSketch);
  $("whatif-scrub").addEventListener("input", (e) => { S.scrub = e.target.value / 100; renderSketch(); });
  $("whatif-play").addEventListener("click", () => {
    if (S.playing) return; S.playing = true; const t0 = performance.now();
    const step = (now) => {
      const t = Math.min((now - t0) / 1400, 1); S.scrub = t; $("whatif-scrub").value = Math.round(t * 100); renderSketch();
      if (t < 1) requestAnimationFrame(step); else S.playing = false;
    };
    requestAnimationFrame(step);
  });
  // simulator
  const sim = (body) => api("/api/sim", body).then(() => { S.selected = ""; $("scope-select").value = ""; scheduleRefresh(); }).catch((e) => toast(e.message));
  $("fixture-chips").addEventListener("click", (e) => { const b = e.target.closest("[data-fixture]"); if (b) { S.scrub = 1; $("whatif-scrub").value = 100; sim({ action: "load_fixture", id: b.dataset.fixture }); } });
  $("sim-mode").addEventListener("change", (e) => sim({ action: "mode", mode: e.target.value }));
  $("sim-move").addEventListener("click", () => sim({ action: "move", x: parseFloat($("sim-x").value) }));
  $("sim-resize").addEventListener("click", () => sim({ action: "resize", width: parseFloat($("sim-width").value) }));
  $("sim-undo").addEventListener("click", () => sim({ action: "undo" }));
  $("sim-finish").addEventListener("click", () => sim({ action: "finish" }));
  $("sim-focus").addEventListener("click", () => sim({ action: "focus" }));
  $("run-fixtures").addEventListener("click", runFixtures);
  $("fixtures-table").addEventListener("click", (e) => {
    const b = e.target.closest("[data-load]"); if (!b) return;
    sim({ action: "load_fixture", id: b.dataset.load }); document.querySelector('.tabs [data-tab="live"]').click();
  });
}

async function init() {
  try { const th = localStorage.getItem("apex-theme"); if (th) document.documentElement.dataset.theme = th; } catch (e) { /* ignore */ }
  bind();
  try { S.fixtures = await api("/api/fixtures"); } catch (e) { S.fixtures = []; }
  try { S.model = await api("/api/model"); } catch (e) { S.model = null; }
  try { S.traces = await api("/api/traces"); } catch (e) { S.traces = []; }
  try { S.chat = await api("/api/chat"); renderChat(); } catch (e) { S.chat = null; }
  await refresh();
  const tab = new URLSearchParams(location.search).get("tab");
  if (tab) document.querySelector(`.tabs [data-tab="${tab}"]`).click();
  if (!SCREENSHOT) connect();
}
init();
