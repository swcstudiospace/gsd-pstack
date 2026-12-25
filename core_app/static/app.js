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
const BREAKER_LABELS = Object.freeze({
  closed: "\u2713 closed",
  open: "\u2717 open",
  half_open: "\u2026 half_open",
});
const POLL_MS = 2000;
const RECONNECT_MS = 1000;
const RECONNECT_MAX_MS = 30000;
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

function nextDelay(state, streaming) {
  return streaming ? null : pollDelay(state);
}

function reconnectDelay(attempt) {
  return Math.min(RECONNECT_MS * 2 ** attempt, RECONNECT_MAX_MS);
}

// At most one run of `task` in flight; calls made meanwhile collapse into one trailing run.
// A failed run neither rejects the shared promise nor cancels that trailing run.
function coalesce(task) {
  let running = null, dirty = false;
  return () => {
    dirty = true;
    if (running === null) {
      running = (async () => {
        try {
          while (dirty) {
            dirty = false;
            // Nobody awaits a background refresh, so report here; the next event retries.
            try { await task(); } catch (e) { console.error(e); }
          }
        } finally { running = null; }
      })();
    }
    return running;
  };
}

// Numbers requests so that a reply is dropped only when a newer one was already applied.
// Requiring the newest issued instead would drop every reply while change events arrive
// faster than the server answers. discard() drops every request still in flight.
function latest() {
  let issued = 0, applied = 0;
  const next = () => {
    const mine = ++issued;
    return () => {
      if (mine < applied) return false;
      applied = mine;
      return true;
    };
  };
  next.discard = () => { applied = issued + 1; };
  return next;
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

function breakerLabel(state) {
  return typeof state === "string" && hasOwn(BREAKER_LABELS, state) ? BREAKER_LABELS[state] : UNKNOWN_LABEL;
}

function renderStacks(doc, container, rows, handlers) {
  const h = handlers || {};
  if (typeof container.replaceChildren === "function") container.replaceChildren();
  else while (container.firstChild) container.removeChild(container.firstChild);
  (Array.isArray(rows) ? rows : []).forEach((row, i) => {
    const el = doc.createElement("div");
    el.className = "stack-row";
    el.setAttribute("role", "listitem");
    if (h.selectedId != null && row.id === h.selectedId) el.setAttribute("aria-selected", "true");
    el.tabIndex = 0;
    const title = doc.createElement("span");
    title.className = "stack-title";
    title.textContent = String(row.title || row.id) + " (" + String(row.id) + ")";
    el.appendChild(title);
    const chain = doc.createElement("span");
    chain.className = "stack-steps";
    const steps = Array.isArray(row.steps) ? row.steps : [];
    chain.textContent = " " + steps.map((s) => String(s)).join(" \u2192 ");
    el.appendChild(chain);
    const breaker = doc.createElement("span");
    breaker.className = "stack-breaker";
    breaker.textContent = " " + breakerLabel(row.breakerState);
    el.appendChild(breaker);
    const pick = () => { if (typeof h.onSelect === "function") h.onSelect(row, i); };
    el.addEventListener("click", pick);
    el.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
    container.appendChild(el);
  });
}

function stackDetail(plan) {
  if (plan === null || typeof plan !== "object") return "";
  const stack = plan.stack && typeof plan.stack === "object" ? plan.stack : {};
  const lines = [];
  lines.push("stack: " + String(stack.id || "") + (stack.title ? " \u2014 " + String(stack.title) : ""));
  if (stack.goal) lines.push("Goal: " + String(stack.goal));
  const steps = Array.isArray(plan.steps) ? plan.steps : [];
  lines.push("Steps:");
  steps.forEach((step, i) => {
    const idx = Number.isInteger(step.index) ? step.index : i + 1;
    lines.push("  " + idx + ". " + String(step.tool) + (step.role ? " (" + String(step.role) + ")" : ""));
    const wbs = Array.isArray(step.workbooks) ? step.workbooks : [];
    wbs.forEach((wb) => lines.push("     workbook: " + String(wb)));
    if (step.workflow) lines.push("     workflow: " + String(step.workflow));
    if (Array.isArray(step.superpowers) && step.superpowers.length) {
      lines.push("     superpowers: " + step.superpowers.map(String).join(", "));
    }
    (Array.isArray(step.lanes) ? step.lanes : []).forEach((lane) => {
      if (!lane || typeof lane !== "object") return;
      lines.push("     parallel lane: " + String(lane.tool));
      (Array.isArray(lane.workbooks) ? lane.workbooks : []).forEach((wb) => lines.push("       workbook: " + String(wb)));
    });
  });
  const resources = Array.isArray(plan.resources) ? plan.resources : [];
  if (resources.length) {
    lines.push("Resources:");
    resources.forEach((r) => lines.push("  " + String(r.kind) + ": " + String(r.path)));
  }
  const b = plan.breaker && typeof plan.breaker === "object" ? plan.breaker : {};
  if (b.failure_threshold != null || b.cooldown_seconds != null) {
    lines.push("Breaker: failure_threshold=" + String(b.failure_threshold) +
      " cooldown_seconds=" + String(b.cooldown_seconds));
  }
  return lines.join("\n");
}

function mergeStackRows(stacks, breakers) {
  const states = {};
  if (breakers && Array.isArray(breakers.stacks)) {
    breakers.stacks.forEach((b) => {
      if (b && typeof b.stack === "string" && typeof b.state === "string") states[b.stack] = b.state;
    });
  }
  return stacks.map((s) => {
    if (!s || typeof s.id !== "string") return null;
    return {
      id: s.id,
      title: typeof s.title === "string" ? s.title : s.id,
      steps: Array.isArray(s.steps) ? s.steps : [],
      breakerState: states[s.id] || "unknown",
    };
  }).filter(Boolean);
}

function stackFailureMessage(status) {
  if (status === 401) return "Access denied: enter a valid token and connect.";
  if (status === 0) return MESSAGES.unreachable;
  return MESSAGES.unavailable;
}

function stacksStatusLine(count, breakersOk, errorCount) {
  if (!count) return "No workflow stacks available.";
  let line = String(count) + (count === 1 ? " stack" : " stacks");
  if (!breakersOk) line += " (breaker state unavailable)";
  if (errorCount > 0) {
    line += " (" + String(errorCount) + (errorCount === 1 ? " stack error" : " stack errors") + ")";
  }
  return line;
}

function poolRows(result) {
  if (!result || !Array.isArray(result.pools)) return [];
  const int = (v) => (Number.isInteger(v) ? v : 0);
  return result.pools.map((p) => {
    if (!p || typeof p.pool_id !== "string") return null;
    return { id: p.pool_id, goal: typeof p.goal === "string" ? p.goal : "",
             units: int(p.units), waves: int(p.waves), parked: int(p.parked) };
  }).filter(Boolean);
}

function renderPools(doc, container, rows, handlers) {
  const h = handlers || {};
  if (typeof container.replaceChildren === "function") container.replaceChildren();
  else while (container.firstChild) container.removeChild(container.firstChild);
  (Array.isArray(rows) ? rows : []).forEach((row, i) => {
    const el = doc.createElement("div");
    el.className = "pool-row";
    el.setAttribute("role", "listitem");
    if (h.selectedId != null && row.id === h.selectedId) el.setAttribute("aria-selected", "true");
    el.tabIndex = 0;
    const title = doc.createElement("span");
    title.className = "pool-title";
    title.textContent = String(row.id) + (row.goal ? " \u2014 " + String(row.goal) : "");
    el.appendChild(title);
    const meta = doc.createElement("span");
    meta.className = "pool-meta";
    meta.textContent = " " + String(row.units) + " units, " + String(row.waves) + " waves" +
      (row.parked ? ", " + String(row.parked) + " parked" : "");
    el.appendChild(meta);
    const pick = () => { if (typeof h.onSelect === "function") h.onSelect(row, i); };
    el.addEventListener("click", pick);
    el.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
    container.appendChild(el);
  });
}

function poolDetail(plan) {
  if (plan === null || typeof plan !== "object") return "";
  const units = Array.isArray(plan.units) ? plan.units.filter((u) => u && typeof u === "object") : [];
  const waves = {};
  units.forEach((u) => { if (Number.isInteger(u.wave)) (waves[u.wave] = waves[u.wave] || []).push(u); });
  const numbers = Object.keys(waves).map(Number); // integer keys enumerate in ascending order
  const lines = ["pool: " + String(plan.pool_id || "") + (plan.goal ? " \u2014 " + String(plan.goal) : "")];
  lines.push("Workers: " + String(plan.pool_size) + " \u00b7 bound " + String(plan.bound) +
    " \u00b7 parked " + String(plan.parked) + " \u00b7 waves " + String(numbers.length));
  numbers.forEach((n) => {
    lines.push("Wave " + n);
    waves[n].slice().sort((a, b) => (a.worker || 0) - (b.worker || 0)).forEach((u) => {
      lines.push("  worker " + String(u.worker) + " \u00b7 " + String(u.tool) + " \u00b7 " + String(u.agent || "task") +
        " (unit " + String(u.id) + ")" + (u.affinity ? " \u00b7 reuses its workbook's worker" : ""));
      (Array.isArray(u.workbooks) ? u.workbooks : []).forEach((wb) => lines.push("     workbook: " + String(wb)));
    });
  });
  const parked = units.filter((u) => u.status === "parked");
  if (parked.length) {
    lines.push("Parked (needs a human):");
    parked.forEach((u) => lines.push("  unit " + String(u.id) + ": " + String(u.reason || "no reason recorded")));
  }
  const shared = plan.shared_workbooks && typeof plan.shared_workbooks === "object" ? plan.shared_workbooks : {};
  const sharedKeys = Object.keys(shared).sort();
  if (sharedKeys.length) {
    lines.push("Shared workbooks:");
    sharedKeys.forEach((k) => lines.push("  " + k + ": " + (Array.isArray(shared[k]) ? shared[k].map(String).join(", ") : "")));
  }
  return lines.join("\n");
}

function poolsStatusLine(count) {
  if (!count) return "No workpools persisted yet.";
  return String(count) + (count === 1 ? " workpool" : " workpools");
}

function init() {
  const $ = (id) => document.getElementById(id);
  const form = $("connect"), tokenEl = $("token"), runEl = $("run"), filterEl = $("status-filter");
  const searchEl = $("search"), refreshEl = $("refresh"), statusEl = $("status"), summaryEl = $("summary");
  const treeEl = $("tree"), detailEl = $("detail");
  const stackListEl = $("stack-list"), stacksStatusEl = $("stacks-status");
  const poolListEl = $("pool-list"), poolsStatusEl = $("pools-status");
  let token = null; // closure only: never written to the DOM, URL, storage or console
  let timer = null, lastState = null;
  const runsGen = latest(), treeGen = latest(), stacksGen = latest(), poolsGen = latest(), planGen = latest();
  // Called whenever the token is set or cleared: earlier requests belong to the session that ended.
  const discardReplies = () => [runsGen, treeGen, stacksGen, poolsGen, planGen].forEach((g) => g.discard());
  let stream = null, streamActive = false, streamGen = 0;
  let retryTimer = null, retries = 0, dropped = false;
  let tree = [], rows = [], runId = "", runKey = null;
  let expanded = new Set(), known = new Set(), focusId = null, selectedId = null;
  let stackRows = [], drawnStackIds = [], selectedStackId = null;
  let poolRowsState = [], drawnPoolIds = [], selectedPoolId = null;
  let detailOwner = "tree", restoring = false; // only the owning view writes the detail panel

  const fetchFn = window.fetch.bind(window);
  const setState = (view) => {
    if (view.state !== lastState) { lastState = view.state; statusEl.textContent = view.message; }
  };
  const stopPoll = () => { if (timer !== null) { clearTimeout(timer); timer = null; } };
  const closeStream = () => {
    streamGen++;
    streamActive = false;
    if (stream !== null) {
      try { stream.close(); } catch (e) {}
      stream = null;
    }
  };
  const stopStream = () => {
    closeStream();
    if (retryTimer !== null) { clearTimeout(retryTimer); retryTimer = null; }
    retries = 0;
    dropped = false;
  };
  const refreshRuns = coalesce(() => loadRuns(true));
  const refreshStacks = coalesce(() => loadStacks());
  const refreshPools = coalesce(() => loadPools());
  const refresh = () => { refreshRuns(); refreshStacks(); refreshPools(); };
  const retryStream = () => {
    if (token === null || retryTimer !== null) return;
    if (!dropped) { dropped = true; refresh(); }
    retryTimer = setTimeout(() => { retryTimer = null; openStream(); }, reconnectDelay(retries++));
  };
  // Never runs beside a live source: Connect calls stopStream() first (which also cancels the
  // retry timer), and a retry is only scheduled while no source exists. streamGen drops stale calls.
  const openStream = async () => {
    if (typeof EventSource !== "function" || token === null) return;
    const mine = ++streamGen;
    let resp;
    try {
      resp = await fetchFn("/stream/ticket", {
        method: "POST",
        headers: { Authorization: "Bearer " + token },
        cache: "no-store",
        credentials: "same-origin",
      });
    } catch (e) { resp = null; }
    if (mine !== streamGen) return;
    if (!resp || !resp.ok) {
      // A rejected token is never retried, and nothing else may notice it on a finished run.
      if (resp && resp.status === 401) signOut(); else retryStream();
      return;
    }
    let es;
    try { es = new EventSource("/stream"); } catch (e) { retryStream(); return; }
    stream = es;
    es.addEventListener("open", () => {
      if (stream !== es) return;
      streamActive = true;
      stopPoll();
      retries = 0;
      dropped = false;
      refresh(); // nothing replays events from before this subscription
    });
    es.addEventListener("change", () => {
      if (stream !== es) return;
      refresh();
    });
    es.addEventListener("error", () => {
      if (stream !== es) return;
      closeStream();
      retryStream();
    });
  };
  const showDetail = (row) => {
    if (detailOwner === "tree") detailEl.textContent = detailText(row);
  };
  const releaseDetail = (owner) => {
    if (detailOwner !== owner) return;
    detailOwner = "tree";
    detailEl.textContent = "";
  };
  // Redraws a row list, keeping keyboard focus on the same row if the list had it (first row if
  // that row is gone). The containers hold only the rows `paint` creates, so childNodes[i] is
  // drawn[i]; `at` is -1, and focus stays put, when the list did not have it.
  const repaint = (container, drawn, items, paint) => {
    const at = Array.prototype.indexOf.call(container.childNodes, document.activeElement);
    paint();
    const next = items.map((x) => x.id);
    if (at >= 0) {
      const el = container.childNodes[Math.max(next.indexOf(drawn[at]), 0)];
      if (el && typeof el.focus === "function") el.focus();
    }
    return next;
  };
  const drawStacks = () => {
    if (!stackListEl) return;
    drawnStackIds = repaint(stackListEl, drawnStackIds, stackRows, () => renderStacks(document, stackListEl, stackRows, {
      selectedId: selectedStackId,
      onSelect: (row) => {
        selectedStackId = row.id;
        detailOwner = "stack";
        drawStacks();
        loadStackPlan(row.id);
      },
    }));
  };
  const drawPools = () => {
    if (!poolListEl) return;
    drawnPoolIds = repaint(poolListEl, drawnPoolIds, poolRowsState, () => renderPools(document, poolListEl, poolRowsState, {
      selectedId: selectedPoolId,
      onSelect: (row) => {
        selectedPoolId = row.id;
        detailOwner = "pool";
        drawPools();
        loadPoolPlan(row.id);
      },
    }));
  };
  // Stack and pool plans share planGen because they share the one detail panel; a reply for a
  // view that no longer owns it returns before accept(), so it never outdates the owner's.
  async function loadPoolPlan(id) {
    if (token === null) return;
    const accept = planGen();
    const r = await apiCall(fetchFn, token, "pool", { pool_id: id });
    const body = r.ok && r.body && r.body.result && typeof r.body.result === "object" ? r.body.result.plan : null;
    // A 401 signs out even when the view has lost the detail panel.
    if (selectedPoolId !== id || (detailOwner !== "pool" && r.status !== 401) || !accept()) return;
    if (r.status === 401) { signOut(); return; }
    detailEl.textContent = body && typeof body === "object" ? poolDetail(body) : "Pool plan unavailable.";
  }
  async function loadPools() {
    if (token === null || !poolListEl) return;
    const accept = poolsGen();
    const r = await apiCall(fetchFn, token, "pools", { limit: 20 });
    if (!accept()) return;
    if (r.status === 401) { signOut(); return; }
    const result = r.ok && r.body && r.body.result && typeof r.body.result === "object" ? r.body.result : null;
    if (!result || !Array.isArray(result.pools)) {
      poolRowsState = [];
      selectedPoolId = null;
      releaseDetail("pool");
      drawPools();
      if (poolsStatusEl) poolsStatusEl.textContent = stackFailureMessage(r && r.status);
      return;
    }
    poolRowsState = poolRows(result);
    if (selectedPoolId !== null && !poolRowsState.some((x) => x.id === selectedPoolId)) {
      selectedPoolId = null;
      releaseDetail("pool");
    }
    drawPools();
    if (poolsStatusEl) poolsStatusEl.textContent = poolsStatusLine(poolRowsState.length);
    if (selectedPoolId !== null && detailOwner === "pool") await loadPoolPlan(selectedPoolId);
  }
  async function loadStackPlan(id) {
    if (token === null) return;
    const accept = planGen();
    const r = await apiCall(fetchFn, token, "stack-plan", { stack: id });
    const plan = r.ok && r.body && r.body.result && typeof r.body.result === "object" ? r.body.result : null;
    // A 401 signs out even when the view has lost the detail panel.
    if (selectedStackId !== id || (detailOwner !== "stack" && r.status !== 401) || !accept()) return;
    if (r.status === 401) { signOut(); return; }
    detailEl.textContent = plan ? stackDetail(plan) : "Stack plan unavailable.";
  }
  async function loadStacks() {
    if (token === null || !stackListEl) return;
    const accept = stacksGen();
    const [r, br] = await Promise.all([
      apiCall(fetchFn, token, "stacks", {}),
      apiCall(fetchFn, token, "stack-breakers", {}),
    ]);
    if (!accept()) return;
    if (r.status === 401 || br.status === 401) { signOut(); return; }
    const result = r.ok && r.body && r.body.result && typeof r.body.result === "object" ? r.body.result : null;
    if (!result || !Array.isArray(result.stacks)) {
      stackRows = [];
      selectedStackId = null;
      releaseDetail("stack");
      drawStacks();
      if (stacksStatusEl) stacksStatusEl.textContent = stackFailureMessage(r && r.status);
      return;
    }
    const brResult = br && br.ok && br.body && br.body.result && typeof br.body.result === "object" ? br.body.result : null;
    const breakersOk = Boolean(brResult && Array.isArray(brResult.stacks));
    const errorCount = Array.isArray(result.errors) ? result.errors.length : 0;
    stackRows = mergeStackRows(result.stacks, brResult);
    if (selectedStackId !== null && !stackRows.some((x) => x.id === selectedStackId)) {
      selectedStackId = null;
      releaseDetail("stack");
    }
    drawStacks();
    if (stacksStatusEl) stacksStatusEl.textContent = stacksStatusLine(stackRows.length, breakersOk, errorCount);
    if (selectedStackId !== null && detailOwner === "stack") await loadStackPlan(selectedStackId);
  }
  const countUnits = (nodes) => {
    let n = 0;
    const visit = (x) => { if (x && x.kind === "unit") n++; if (x && Array.isArray(x.children)) x.children.forEach(visit); };
    (Array.isArray(nodes) ? nodes : []).forEach(visit);
    return n;
  };
  const filter = () => ({ status: filterEl.value, text: searchEl.value.trim() });
  const rowIndex = (id) => rows.findIndex((r) => r.id === id);
  const draw = (refocus) => {
    const keep = refocus || Array.prototype.indexOf.call(treeEl.childNodes, document.activeElement) >= 0;
    rows = flattenTree(tree, expanded, filter());
    render(document, treeEl, rows, { focusId, selectedId, onSelect, onToggle, onFocus });
    if (keep) {
      const el = treeEl.childNodes[Math.max(rowIndex(focusId), 0)];
      restoring = true;
      if (el && typeof el.focus === "function") el.focus();
      restoring = false;
    }
    const fi = rowIndex(focusId);
    showDetail(fi >= 0 ? rows[fi] : null);
  };
  function onFocus(row) {
    focusId = row.id;
    if (restoring) return;
    detailOwner = "tree";
    showDetail(row);
  }
  function onSelect(row) {
    focusId = row.id; selectedId = row.id; detailOwner = "tree"; showDetail(row);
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
  // The server rejected the token: forget it and everything it showed.
  const signOut = () => {
    token = null;
    discardReplies();
    stopStream();
    stopPoll();
    stackRows = [];
    poolRowsState = [];
    selectedStackId = null;
    selectedPoolId = null;
    runId = "";
    runEl.replaceChildren();
    releaseDetail("stack");
    releaseDetail("pool");
    drawStacks();
    drawPools();
    if (stacksStatusEl) stacksStatusEl.textContent = stackFailureMessage(401);
    if (poolsStatusEl) poolsStatusEl.textContent = stackFailureMessage(401);
    setState(describeView({ error: { status: 401 } }));
    clearTree();
  };

  async function load() {
    stopPoll();
    if (token === null || !runId) return;
    // Every tree request is numbered here (timer, run change and refresh all come through
    // load), so an older reply can never overwrite a newer one.
    const id = runId, accept = treeGen();
    const r = await apiCall(fetchFn, token, "run-tree", { run_id: id });
    if (id !== runId || !accept()) return;
    const result = r.ok && r.body && r.body.result && typeof r.body.result === "object" ? r.body.result : null;
    if (!result) {
      if (r.status === 401) { signOut(); return; }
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
    const delay = nextDelay(view.state, streamActive);
    stopPoll();
    if (delay !== null) timer = setTimeout(load, delay);
  }

  async function loadRuns(background) {
    if (background && token === null) return;
    // A poll is pending only while the shown run is live, and it stays armed here: if this reply
    // fails or is superseded, it keeps that run updating. On success load() stops or re-arms it.
    if (token === null) { stopStream(); setState(describeView({ error: { status: 401 } })); return; }
    const accept = runsGen();
    if (!background) setState(describeView({}));
    const r = await apiCall(fetchFn, token, "runs", { limit: 50 });
    if (!accept()) return;
    const result = r.ok && r.body && r.body.result;
    if (!result || !Array.isArray(result.runs)) {
      if (r.status === 401) { signOut(); return; }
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
    discardReplies();
    stopStream();
    const done = loadRuns();
    openStream();
    loadStacks();
    loadPools();
    return done;
  });
  refreshEl.addEventListener("click", () => { loadRuns(); loadStacks(); loadPools(); });
  runEl.addEventListener("change", () => { runId = runEl.value; detailOwner = "tree"; return load(); });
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
    detailOwner = "tree";
    showDetail(row);
    draw(true);
  });
  statusEl.textContent = NOT_CONNECTED;
  if (stacksStatusEl) stacksStatusEl.textContent = NOT_CONNECTED;
  if (poolsStatusEl) poolsStatusEl.textContent = NOT_CONNECTED;
  lastState = "disconnected";
}

if (typeof module === "object" && module.exports) {
  module.exports = { STATUS_LABELS, statusLabel, defaultExpanded, flattenTree, nextFocus, describeView, apiCall, pollDelay, nextDelay, reconnectDelay, coalesce, render, detailText, breakerLabel, renderStacks, stackDetail, mergeStackRows, stackFailureMessage, stacksStatusLine, poolRows, renderPools, poolDetail, poolsStatusLine };
}
if (typeof document !== "undefined" && document.getElementById) {
  init();
}
