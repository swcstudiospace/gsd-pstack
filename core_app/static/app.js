"use strict";
/* Dispatch run tree UI. Plain ES2020, no imports. Untrusted strings reach the DOM
   only through textContent / createTextNode; the token lives in one closure variable. */

const STATUS_LABELS = Object.freeze({
  succeeded: "\u2713 succeeded",
  failed: "\u2717 failed",
  running: "\u2026 running",
  pending: "\u25CB pending",
  parked: "\u23F8 parked",
});
const UNKNOWN_LABEL = "? unknown";
const POLL_MS = 2000;
const NOT_CONNECTED = "Not connected: enter the access token and press Connect.";
const KEYS = ["ArrowDown", "ArrowUp", "Home", "End", "ArrowRight", "ArrowLeft", "Enter", " "];
const MESSAGES = {
  unauthorized: "Access denied: the token was rejected or missing. Enter a valid token and connect.",
  unavailable: "The dispatch service is unavailable (the bridge is not ready). Try again later.",
  unreachable: "Cannot reach the server. Check the connection and refresh.",
  empty: "No run events found for this run yet.",
  loading: "Loading run tree\u2026",
  live: "Run in progress: updating every 2 seconds.",
  complete: "Run complete.",
  partial: "Run finished partially: some units did not succeed or are not finished.",
  error: "The server reported an error. Details are not shown here.",
};

const hasOwn = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
const isStatus = (s) => typeof s === "string" && hasOwn(STATUS_LABELS, s);

function statusLabel(s) {
  return isStatus(s) ? STATUS_LABELS[s] : UNKNOWN_LABEL;
}

function defaultExpanded(tree, totalUnits) {
  const out = new Set();
  const open = totalUnits <= 50;
  const visit = (n) => {
    if (!n || !Array.isArray(n.children)) return;
    if (n.children.length > 0 && (n.kind === "run" || n.kind === "subcommand" || (n.kind === "unit" && open))) out.add(n.id);
    n.children.forEach(visit);
  };
  (Array.isArray(tree) ? tree : []).forEach(visit);
  return out;
}

function flattenTree(tree, expanded, filter) {
  const status = (filter && filter.status) || "";
  const text = ((filter && filter.text) || "").toLowerCase();
  const active = Boolean(status || text);
  const kids = (n) => (Array.isArray(n.children) ? n.children : []);
  const matches = (n) =>
    (!status || n.status === status) && (!text || String(n.label == null ? "" : n.label).toLowerCase().includes(text));
  // With a filter active, prune to nodes that match or have a matching descendant.
  const prune = (n) => {
    const sub = kids(n).map(prune).filter(Boolean);
    return matches(n) || sub.length > 0 ? { n, sub } : null;
  };
  const rows = [];
  const emit = (n, sub, depth, parentId, pos, size) => {
    const hasChildren = sub.length > 0;
    const open = hasChildren && (active || expanded.has(n.id));
    rows.push({
      id: n.id, kind: n.kind, label: n.label, status: n.status == null ? null : n.status,
      statusLabel: statusLabel(n.status), detail: n.detail == null ? "" : n.detail,
      level: (typeof n.depth === "number" ? n.depth : depth) + 1,
      hasChildren, expanded: open, posinset: pos, setsize: size, parentId,
    });
    if (open) sub.forEach((c, i) => emit(c.n, c.sub, depth + 1, n.id, i + 1, sub.length));
  };
  const roots = Array.isArray(tree) ? tree : [];
  if (active) {
    const kept = roots.map(prune).filter(Boolean);
    kept.forEach((c, i) => emit(c.n, c.sub, 0, null, i + 1, kept.length));
  } else {
    // No filter: collapsed subtrees are never traversed.
    const walk = (n, depth, parentId, pos, size) => {
      const children = kids(n);
      const hasChildren = children.length > 0;
      const open = hasChildren && expanded.has(n.id);
      rows.push({
        id: n.id, kind: n.kind, label: n.label, status: n.status == null ? null : n.status,
        statusLabel: statusLabel(n.status), detail: n.detail == null ? "" : n.detail,
        level: (typeof n.depth === "number" ? n.depth : depth) + 1,
        hasChildren, expanded: open, posinset: pos, setsize: size, parentId,
      });
      if (open) children.forEach((c, i) => walk(c, depth + 1, n.id, i + 1, children.length));
    };
    roots.forEach((n, i) => walk(n, 0, null, i + 1, roots.length));
  }
  return rows;
}

function nextFocus(rows, index, key) {
  const last = rows.length - 1;
  if (last < 0) return { index: 0, action: null };
  const i = Math.min(Math.max(Number.isInteger(index) ? index : 0, 0), last);
  const row = rows[i];
  const at = (n) => ({ index: n, action: null });
  switch (key) {
    case "ArrowDown": return at(Math.min(i + 1, last));
    case "ArrowUp": return at(Math.max(i - 1, 0));
    case "Home": return at(0);
    case "End": return at(last);
    case "ArrowRight":
      if (!row.hasChildren) return at(i);
      return row.expanded ? at(Math.min(i + 1, last)) : { index: i, action: "expand" };
    case "ArrowLeft": {
      if (row.hasChildren && row.expanded) return { index: i, action: "collapse" };
      for (let j = i - 1; j >= 0; j--) if (row.parentId != null && rows[j].id === row.parentId) return at(j);
      return at(i);
    }
    case "Enter":
    case " ":
      return { index: i, action: row.hasChildren ? "toggle" : null };
    default: return at(i);
  }
}

function describeView(input) {
  const v = input || {};
  const done = (state) => ({ state, message: MESSAGES[state] });
  if (v.error) {
    const s = v.error.status;
    if (s === 401) return done("unauthorized");
    if (s === 503) return done("unavailable");
    if (s === 404) return done("empty");
    if (typeof s !== "number" || !(s > 0)) return done("unreachable");
    return done("error");
  }
  if (v.model) {
    const s = v.model.state;
    const ok = s === "empty" || s === "live" || s === "complete" || s === "partial" || s === "error";
    return done(ok ? s : "error");
  }
  return done("loading");
}

function pollDelay(state) {
  return state === "live" ? POLL_MS : null;
}

async function apiCall(fetchFn, token, subcommand, args) {
  try {
    const resp = await fetchFn("/dispatch", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
      body: JSON.stringify({ subcommand, args }),
      cache: "no-store",
      credentials: "omit",
    });
    const status = Number(resp.status) || 0;
    let body = null;
    try { body = JSON.parse(await resp.text()); } catch (e) { body = null; }
    return { ok: status >= 200 && status < 300, status, body };
  } catch (e) {
    return { ok: false, status: 0, body: null };
  }
}

function render(doc, container, rows, handlers) {
  const h = handlers || {};
  if (typeof container.replaceChildren === "function") container.replaceChildren();
  else while (container.firstChild) container.removeChild(container.firstChild);
  let focus = 0;
  if (Number.isInteger(h.focusIndex) && h.focusIndex >= 0 && h.focusIndex < rows.length) focus = h.focusIndex;
  else if (h.focusId != null) {
    const found = rows.findIndex((r) => r.id === h.focusId);
    if (found >= 0) focus = found;
  }
  const span = (cls, text) => {
    const s = doc.createElement("span");
    s.className = cls;
    s.textContent = text;
    return s;
  };
  rows.forEach((row, i) => {
    const el = doc.createElement("div");
    el.className = "row st-" + (isStatus(row.status) ? row.status : "unknown");
    el.setAttribute("role", "treeitem");
    el.setAttribute("aria-level", String(row.level));
    el.setAttribute("aria-posinset", String(row.posinset));
    el.setAttribute("aria-setsize", String(row.setsize));
    if (row.hasChildren) el.setAttribute("aria-expanded", row.expanded ? "true" : "false");
    if (h.selectedId != null && row.id === h.selectedId) el.setAttribute("aria-selected", "true");
    el.tabIndex = i === focus ? 0 : -1;
    el.appendChild(span("kind", String(row.kind == null ? "" : row.kind)));
    el.appendChild(doc.createTextNode(" "));
    el.appendChild(span("label", String(row.label == null ? "" : row.label)));
    el.appendChild(doc.createTextNode(" "));
    el.appendChild(span("status", row.statusLabel));
    if (row.detail) {
      el.appendChild(doc.createTextNode(" "));
      el.appendChild(span("detail", String(row.detail)));
    }
    el.addEventListener("click", () => {
      if (typeof h.onSelect === "function") h.onSelect(row, i);
      if (row.hasChildren && typeof h.onToggle === "function") h.onToggle(row, i);
    });
    el.addEventListener("focus", () => { if (typeof h.onFocus === "function") h.onFocus(row, i); });
    el.addEventListener("keydown", (ev) => { if (typeof h.onKey === "function") h.onKey(ev, row, i); });
    container.appendChild(el);
  });
}

function detailText(row) {
  if (row === null || typeof row !== "object") return "";
  return [row.kind + ": " + row.label, "Status: " + row.statusLabel, row.detail ? "Detail: " + row.detail : ""].filter(Boolean).join("\n");
}

function init() {
  const $ = (id) => document.getElementById(id);
  const form = $("connect"), tokenEl = $("token"), runEl = $("run"), filterEl = $("status-filter");
  const searchEl = $("search"), refreshEl = $("refresh"), statusEl = $("status"), summaryEl = $("summary");
  const treeEl = $("tree"), detailEl = $("detail");
  let token = null; // closure only: never written to the DOM, URL, storage or console
  let timer = null, gen = 0, lastState = null;
  let tree = [], rows = [], runId = "", runKey = null;
  let expanded = new Set(), known = new Set(), focusId = null, selectedId = null;

  const fetchFn = window.fetch.bind(window);
  const setState = (view) => {
    if (view.state !== lastState) { lastState = view.state; statusEl.textContent = view.message; }
  };
  const stopPoll = () => { if (timer !== null) { clearTimeout(timer); timer = null; } };
  const showDetail = (row) => {
    detailEl.textContent = detailText(row);
  };
  const countUnits = (nodes) => {
    let n = 0;
    const visit = (x) => { if (x && x.kind === "unit") n++; if (x && Array.isArray(x.children)) x.children.forEach(visit); };
    (Array.isArray(nodes) ? nodes : []).forEach(visit);
    return n;
  };
  const filter = () => ({ status: filterEl.value, text: searchEl.value.trim() });
  const rowIndex = (id) => rows.findIndex((r) => r.id === id);
  const draw = (refocus) => {
    rows = flattenTree(tree, expanded, filter());
    render(document, treeEl, rows, { focusId, selectedId, onSelect, onToggle, onFocus });
    if (refocus) {
      const el = treeEl.childNodes[Math.max(rowIndex(focusId), 0)];
      if (el && typeof el.focus === "function") el.focus();
    }
    const fi = rowIndex(focusId);
    showDetail(fi >= 0 ? rows[fi] : null);
  };
  function onFocus(row) { focusId = row.id; showDetail(row); }
  function onSelect(row) {
    focusId = row.id; selectedId = row.id; showDetail(row);
    if (!row.hasChildren) draw(true);
  }
  function onToggle(row) {
    if (expanded.has(row.id)) expanded.delete(row.id); else expanded.add(row.id);
    draw(true);
  }
  const showSummary = (body) => {
    const counts = body && body.model && body.model.counts;
    const parts = [];
    if (counts && typeof counts === "object") {
      for (const k of Object.keys(STATUS_LABELS)) if (hasOwn(counts, k) && Number.isFinite(counts[k])) parts.push(k + " " + counts[k]);
    }
    summaryEl.textContent = parts.length ? "Units: " + parts.join(", ") : "";
  };
  const clearTree = () => { tree = []; rows = []; focusId = null; selectedId = null; showSummary(null); showDetail(null); draw(false); };

  async function load() {
    stopPoll();
    if (token === null || !runId) return;
    const mine = ++gen;
    const r = await apiCall(fetchFn, token, "run-tree", { run_id: runId });
    if (mine !== gen) return;
    const result = r.ok && r.body && r.body.result && typeof r.body.result === "object" ? r.body.result : null;
    if (!result) {
      if (r.status === 401) token = null;
      setState(describeView({ error: { status: r.ok ? 500 : r.status } }));
      clearTree();
      return;
    }
    const view = describeView({ model: { state: result.state } });
    setState(view);
    tree = Array.isArray(result.tree) ? result.tree : [];
    if (runKey !== runId) { runKey = runId; expanded = new Set(); known = new Set(); focusId = null; selectedId = null; showDetail(null); }
    defaultExpanded(tree, countUnits(tree)).forEach((id) => { if (!known.has(id)) { known.add(id); expanded.add(id); } });
    showSummary(result);
    draw(false);
    const delay = pollDelay(view.state);
    if (delay !== null) timer = setTimeout(load, delay);
  }

  async function loadRuns() {
    stopPoll();
    if (token === null) { setState(describeView({ error: { status: 401 } })); return; }
    const mine = ++gen;
    setState(describeView({}));
    const r = await apiCall(fetchFn, token, "runs", { limit: 50 });
    if (mine !== gen) return;
    const result = r.ok && r.body && r.body.result;
    if (!result || !Array.isArray(result.runs)) {
      if (r.status === 401) token = null;
      setState(describeView({ error: { status: r.ok ? 500 : r.status } }));
      clearTree();
      return;
    }
    const prev = runEl.value;
    runEl.replaceChildren();
    result.runs.forEach((x) => {
      if (!x || typeof x.run_id !== "string") return;
      const o = document.createElement("option");
      o.value = x.run_id;
      o.textContent = x.run_id;
      runEl.appendChild(o);
    });
    const ids = Array.from(runEl.childNodes).map((o) => o.value);
    const want = ids.includes(prev) ? prev : typeof result.latest === "string" && ids.includes(result.latest) ? result.latest : ids[0];
    if (want === undefined) { runId = ""; setState(describeView({ error: { status: 404 } })); clearTree(); return; }
    runEl.value = want;
    runId = want;
    await load();
  }

  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const t = tokenEl.value;
    tokenEl.value = "";
    token = t ? t : null;
    return loadRuns();
  });
  refreshEl.addEventListener("click", () => loadRuns());
  runEl.addEventListener("change", () => { runId = runEl.value; return load(); });
  filterEl.addEventListener("change", () => draw(false));
  searchEl.addEventListener("input", () => draw(false));
  treeEl.addEventListener("keydown", (ev) => {
    if (!KEYS.includes(ev.key) || rows.length === 0) return;
    ev.preventDefault();
    const idx = Math.max(rowIndex(focusId), 0);
    const res = nextFocus(rows, idx, ev.key);
    const row = rows[res.index];
    if (res.action === "toggle") { onToggle(row); return; }
    if (res.action === "expand") expanded.add(row.id);
    else if (res.action === "collapse") expanded.delete(row.id);
    focusId = row.id;
    showDetail(row);
    draw(true);
  });
  statusEl.textContent = NOT_CONNECTED;
  lastState = "disconnected";
}

if (typeof module === "object" && module.exports) {
  module.exports = { STATUS_LABELS, statusLabel, defaultExpanded, flattenTree, nextFocus, describeView, apiCall, pollDelay, render, detailText };
}
if (typeof document !== "undefined" && document.getElementById) {
  init();
}
