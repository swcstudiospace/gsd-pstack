"""Behaviour tests for core_app/static/app.js, run under node with a fake DOM.

The fake document throws on any innerHTML/outerHTML/insertAdjacentHTML use, so
a render path that parses untrusted strings as markup fails here.
"""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "core_app" / "static" / "app.js"

JS = r"""
const assert = require("node:assert");
const A = require(__APP__);
const tags = [];
const boom = (n) => { throw new Error("forbidden DOM API used: " + n); };
class Txt { constructor(t) { this.nodeType = 3; this.textContent = String(t); } }
class El {
  constructor(tag) { this.tag = tag; this.nodeType = 1; this.children = []; this.attrs = {};
    this._text = ""; this.className = ""; this.parentNode = null; this.dataset = {}; this.style = {}; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  hasAttribute(k) { return k in this.attrs; }
  removeAttribute(k) { delete this.attrs[k]; }
  get tabIndex() { return "tabindex" in this.attrs ? Number(this.attrs.tabindex) : -1; }
  set tabIndex(v) { this.attrs.tabindex = String(v); }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  append(...cs) { cs.forEach((c) => this.appendChild(typeof c === "string" ? new Txt(c) : c)); }
  removeChild(c) { const i = this.children.indexOf(c); if (i < 0) throw new Error("not a child");
    this.children.splice(i, 1); c.parentNode = null; return c; }
  replaceChildren(...cs) { this.children = []; this._text = ""; cs.forEach((c) => this.appendChild(c)); }
  get firstChild() { return this.children[0] || null; }
  get childNodes() { return this.children; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
  set textContent(v) { this.children = []; this._text = String(v); }
  get innerHTML() { return boom("innerHTML"); }
  set innerHTML(v) { boom("innerHTML"); }
  get outerHTML() { return boom("outerHTML"); }
  set outerHTML(v) { boom("outerHTML"); }
  insertAdjacentHTML() { boom("insertAdjacentHTML"); }
  addEventListener(ev, fn) { this._ev = this._ev || {}; this._ev[ev] = fn; }
  focus() {}
}
const doc = { createElement(t) { tags.push(t); return new El(t); }, createTextNode: (t) => new Txt(t) };
const walk = (el, fn) => { fn(el); el.children.forEach((c) => c.nodeType === 1 && walk(c, fn)); };
const dump = (el) => { let s = ""; walk(el, (e) => { s += e.tag + JSON.stringify(e.attrs) + e.className + e._text; }); return s; };
const N = (id, kind, label, status, children = [], depth = 0, detail = "") => ({ id, kind, label, status, detail, depth, children });
const TREE = [N("run1", "run", "Run One", "running", [
  N("unit-a", "unit", "Alpha", "succeeded", [N("sub-a", "subcommand", "build", "succeeded", [N("wb-a", "workbook", "book A", "succeeded", [], 3)], 2)], 1),
  N("unit-b", "unit", "Beta", "failed", [N("sub-b", "subcommand", "test", "failed", [N("wb-b", "workbook", "book B", "failed", [], 3)], 2)], 1),
  N("unit-c", "unit", "Gamma", "pending", [], 1)], 0)];
const NOF = { status: "", text: "" };
const ids = (rows) => rows.map((r) => r.id);
const by = (rows, id) => rows.find((r) => r.id === id);
const resp = (status, text) => ({ ok: status >= 200 && status < 300, status, text: async () => text, json: async () => JSON.parse(text) });
const checks = [];
const check = (name, fn) => checks.push([name, fn]);

check("flattenTree collapse, aria sizes and parents", () => {
  assert.deepStrictEqual(ids(A.flattenTree(TREE, new Set(), NOF)), ["run1"]);
  const rows = A.flattenTree(TREE, new Set(["run1", "unit-a"]), NOF);
  assert.deepStrictEqual(ids(rows), ["run1", "unit-a", "sub-a", "unit-b", "unit-c"]);
  assert.ok(by(rows, "run1").parentId == null);
  assert.deepStrictEqual([by(rows, "run1").level, by(rows, "run1").posinset, by(rows, "run1").setsize], [1, 1, 1]);
  const b = by(rows, "unit-b");
  assert.deepStrictEqual([b.level, b.posinset, b.setsize, b.parentId, b.hasChildren, b.expanded], [2, 2, 3, "run1", true, false]);
  const s = by(rows, "sub-a");
  assert.deepStrictEqual([s.level, s.posinset, s.setsize, s.parentId, s.hasChildren, s.expanded], [3, 1, 1, "unit-a", true, false]);
  assert.strictEqual(by(rows, "unit-c").hasChildren, false);
  assert.strictEqual(b.statusLabel, A.statusLabel("failed"));
});
check("flattenTree status filter keeps descendants and expanded ancestors", () => {
  const rows = A.flattenTree(TREE, new Set(), { status: "failed", text: "" });
  assert.deepStrictEqual(ids(rows), ["run1", "unit-b", "sub-b", "wb-b"]);
  assert.ok(rows.filter((r) => r.hasChildren).every((r) => r.expanded));
  assert.deepStrictEqual([by(rows, "unit-b").posinset, by(rows, "unit-b").setsize], [1, 1]);
  assert.deepStrictEqual(ids(A.flattenTree(TREE, new Set(), { status: "succeeded", text: "" })), ["run1", "unit-a", "sub-a", "wb-a"]);
});
check("flattenTree text filter is case-insensitive substring; no match is empty", () => {
  assert.deepStrictEqual(ids(A.flattenTree(TREE, new Set(), { status: "", text: "BOOK b" })), ["run1", "unit-b", "sub-b", "wb-b"]);
  assert.deepStrictEqual(ids(A.flattenTree(TREE, new Set(), { status: "", text: "lph" })), ["run1", "unit-a"]);
  assert.deepStrictEqual(A.flattenTree(TREE, new Set(), { status: "", text: "zzz" }), []);
  assert.deepStrictEqual(A.flattenTree(TREE, new Set(), { status: "pending", text: "zzz" }), []);
});
check("defaultExpanded collapses units above 50", () => {
  const at = A.defaultExpanded(TREE, 50), over = A.defaultExpanded(TREE, 51);
  assert.deepStrictEqual([...at].sort(), ["run1", "sub-a", "sub-b", "unit-a", "unit-b"]);
  assert.deepStrictEqual([...over].sort(), ["run1", "sub-a", "sub-b"]);
  assert.ok(!at.has("unit-c") && !at.has("wb-a"));
});
check("nextFocus WAI-ARIA matrix", () => {
  const rows = A.flattenTree(TREE, new Set(["run1", "unit-a"]), NOF); // run1 unit-a sub-a unit-b unit-c
  const f = (i, k) => A.nextFocus(rows, i, k);
  const is = (r, index, action) => assert.deepStrictEqual([r.index, r.action], [index, action]);
  is(f(0, "ArrowDown"), 1, null); is(f(4, "ArrowDown"), 4, null);
  is(f(0, "ArrowUp"), 0, null); is(f(3, "ArrowUp"), 2, null);
  is(f(3, "Home"), 0, null); is(f(1, "End"), 4, null);
  is(f(2, "ArrowRight"), 2, "expand"); is(f(0, "ArrowRight"), 1, null); is(f(4, "ArrowRight"), 4, null);
  is(f(0, "ArrowLeft"), 0, "collapse"); is(f(1, "ArrowLeft"), 1, "collapse");
  is(f(3, "ArrowLeft"), 0, null); is(f(2, "ArrowLeft"), 1, null); is(f(4, "ArrowLeft"), 0, null);
  const root = A.flattenTree(TREE, new Set(), NOF);
  is(A.nextFocus(root, 0, "ArrowLeft"), 0, null); is(A.nextFocus(root, 0, "ArrowRight"), 0, "expand");
  is(f(0, "Enter"), 0, "toggle"); is(f(3, " "), 3, "toggle");
  is(f(4, "Enter"), 4, null); is(f(4, " "), 4, null); is(f(2, "x"), 2, null);
});
check("describeView states and no body leakage", () => {
  const e = (status) => A.describeView({ error: { status } }).state;
  assert.deepStrictEqual([e(401), e(503), e(404), e(0), e(null), e(500), e(502), e(403)],
    ["unauthorized", "unavailable", "empty", "unreachable", "unreachable", "error", "error", "error"]);
  for (const s of ["empty", "live", "complete", "partial", "error"]) assert.strictEqual(A.describeView({ model: { state: s } }).state, s);
  assert.strictEqual(A.describeView({ model: { state: "bogus" } }).state, "error");
  assert.strictEqual(A.describeView({}).state, "loading");
  assert.strictEqual(A.describeView({ model: null, error: null }).state, "loading");
  const leaks = [A.describeView({ error: { status: 500, body: "LEAK-BODY<script>", message: "LEAK-BODY" } }),
    A.describeView({ model: { state: "bogus", message: "LEAK-BODY", detail: "LEAK-BODY" } }), A.describeView({ error: { status: 401, body: "LEAK-BODY" } })];
  for (const v of leaks) { assert.ok(typeof v.message === "string" && v.message.length > 0); assert.ok(!v.message.includes("LEAK-BODY")); }
});
check("statusLabel is always non-empty text", () => {
  const exp = { succeeded: "✓ succeeded", failed: "✗ failed", running: "… running", pending: "○ pending", parked: "⏸ parked" };
  for (const [k, v] of Object.entries(exp)) assert.strictEqual(A.statusLabel(k), v);
  for (const h of [null, undefined, "", "bogus", "<img onerror=alert(1)>", 123, {}, [], "toString", "__proto__", "constructor", "\u001b[31m"])
    assert.strictEqual(A.statusLabel(h), "? unknown");
});
check("pollDelay polls only while live", () => {
  assert.strictEqual(A.pollDelay("live"), 2000);
  for (const s of ["complete", "partial", "empty", "error", "unauthorized", "loading", "", null, undefined]) assert.strictEqual(A.pollDelay(s), null);
});
check("coalesce: a failed run neither rejects nor drops the trailing run", async () => {
  let runs = 0;
  const go = A.coalesce(async () => { if (++runs === 1) { await null; throw new Error("render"); } });
  const first = go();
  go();
  await first;
  assert.strictEqual(runs, 2);
  await go();
  assert.strictEqual(runs, 3);
});
check("coalesce: never two runs at once, even when called as a run settles", async () => {
  let active = 0, peak = 0, runs = 0;
  const go = A.coalesce(async () => { peak = Math.max(peak, ++active); runs++; await null; active--; });
  const chained = go().then(() => go());
  go();
  await Promise.all([chained, go()]);
  assert.strictEqual(peak, 1);
  assert.strictEqual(runs, 3);
});
check("detailText formats a row, omits an empty Detail line, and is empty for no row", () => {
  assert.strictEqual(typeof A.detailText, "function");
  for (const v of [null, undefined, "x", 5]) assert.strictEqual(A.detailText(v), "");
  const row = { kind: "unit", label: "u3-plan", statusLabel: "✗ failed", detail: "verify-failed: boom" };
  assert.strictEqual(A.detailText(row), "unit: u3-plan\nStatus: ✗ failed\nDetail: verify-failed: boom");
  const bare = A.detailText({ ...row, detail: "" });
  assert.strictEqual(bare.split("\n").length, 2);
  assert.ok(!bare.includes("Detail"));
  const hostile = "<img src=x onerror=alert(1)>";
  const h = A.detailText({ ...row, label: hostile });
  assert.strictEqual(typeof h, "string");
  assert.strictEqual(h, "unit: " + hostile + "\nStatus: ✗ failed\nDetail: verify-failed: boom");
});
check("apiCall request shape and result mapping", async () => {
  const calls = [];
  const fetchFn = async (url, init) => { calls.push([url, init]); return resp(200, '{"state":"live"}'); };
  const r = await A.apiCall(fetchFn, "tok-1", "run-tree", { run: "r1" });
  assert.deepStrictEqual(r, { ok: true, status: 200, body: { state: "live" } });
  assert.strictEqual(calls.length, 1);
  const [url, init] = calls[0];
  assert.strictEqual(url, "/dispatch");
  assert.deepStrictEqual(Object.keys(init).sort(), ["body", "cache", "credentials", "headers", "method"]);
  assert.deepStrictEqual([init.method, init.cache, init.credentials], ["POST", "no-store", "omit"]);
  assert.deepStrictEqual({ ...init.headers }, { "Content-Type": "application/json", Authorization: "Bearer tok-1" });
  assert.strictEqual(init.body, JSON.stringify({ subcommand: "run-tree", args: { run: "r1" } }));
  assert.deepStrictEqual(await A.apiCall(async () => { throw new TypeError("net"); }, "t", "runs", {}), { ok: false, status: 0, body: null });
  assert.deepStrictEqual(await A.apiCall(async () => resp(200, "<html>not json"), "t", "runs", {}), { ok: true, status: 200, body: null });
  const u = await A.apiCall(async () => resp(401, '{"error":"unauthorized"}'), "t", "runs", {});
  assert.deepStrictEqual([u.ok, u.status], [false, 401]);
});
const HOST = ["<img src=x onerror=alert(1)>", "\u001b[31mred", "A".repeat(10000), "\"><script>alert(1)</script>"];
const HT = [N("r", "run", HOST[0], "running", [N("u1", "unit", HOST[1], "failed", [N("s1", "subcommand", HOST[2], "parked",
  [N("w1", "workbook", HOST[3], null, [], 3, HOST[0])], 2)], 1), N("u2", "unit", "plain", "pending", [], 1)], 0)];
const items = (c) => { const out = []; walk(c, (e) => e.attrs.role === "treeitem" && out.push(e)); return out; };
check("render keeps hostile labels inert and ARIA correct", () => {
  const rows = A.flattenTree(HT, A.defaultExpanded(HT, 2), NOF);
  assert.strictEqual(rows.length, 5);
  const H = { onSelect() {}, onToggle() {}, onKey() {}, onFocus() {}, focusIndex: 2, focusId: rows[2].id };
  const c = doc.createElement("div");
  for (const handlers of [H, {}]) {
    A.render(doc, c, rows, handlers); // throws if innerHTML/outerHTML/insertAdjacentHTML touched
    const els = items(c);
    assert.strictEqual(els.length, rows.length, "re-render must clear previous rows");
    const text = c.textContent;
    for (const h of HOST) assert.ok(text.includes(h), "hostile string missing as text");
    assert.ok(text.includes("? unknown"));
    assert.ok(!tags.some((t) => /^(img|script|style|iframe)$/i.test(t)), "markup element created from data");
    walk(c, (e) => { for (const [k, v] of Object.entries(e.attrs)) {
      assert.ok(!/^on/i.test(k) && !v.includes("<") && !v.includes("\u001b") && v.length < 500, "unsafe attribute " + k); } });
    els.forEach((el, i) => { const r = rows[i];
      assert.strictEqual(el.getAttribute("aria-level"), String(r.level));
      assert.strictEqual(el.getAttribute("aria-posinset"), String(r.posinset));
      assert.strictEqual(el.getAttribute("aria-setsize"), String(r.setsize));
      assert.strictEqual(el.getAttribute("aria-expanded"), r.hasChildren ? String(r.expanded) : null);
      assert.ok(el.getAttribute("tabindex") === "0" || el.getAttribute("tabindex") === "-1"); });
    assert.strictEqual(els.filter((el) => el.getAttribute("tabindex") === "0").length, 1);
  }
});
check("bearer token never reaches DOM, attributes or results", async () => {
  const TOKEN = "tok-SECRET-9f8e7d6c";
  const r = await A.apiCall(async () => resp(200, '{"state":"live"}'), TOKEN, "run-tree", {});
  const rows = A.flattenTree(TREE, A.defaultExpanded(TREE, 3), NOF);
  const c = doc.createElement("div");
  A.render(doc, c, rows, {});
  const seen = JSON.stringify(r) + dump(c) + c.textContent + JSON.stringify(A.describeView({ error: { status: 401 } })) + JSON.stringify(A.describeView({ model: { state: "live" } }));
  assert.ok(!seen.includes(TOKEN) && !seen.includes("Bearer"));
  const f = await A.apiCall(async () => { throw new Error("net " + "x"); }, TOKEN, "runs", {});
  assert.ok(!JSON.stringify(f).includes(TOKEN));
});
check("live stream uses same-origin cookie auth and keeps the bearer token out of URLs", () => {
  assert.strictEqual(A.nextDelay("live", true), null);
  assert.strictEqual(A.nextDelay("live", false), 2000);
  assert.strictEqual(A.nextDelay("complete", false), null);
  assert.strictEqual(A.nextDelay("complete", true), null);
  const src = require("node:fs").readFileSync(__APP__, "utf8");
  assert.ok(src.includes('/stream/ticket'));
  assert.ok(src.includes('new EventSource("/stream")'));
  assert.ok(src.includes('credentials: "same-origin"'));
  assert.ok(!src.includes("?ticket="));
  assert.ok(!src.includes("streamUrl("));
  assert.ok(!/EventSource\([^)]*token/.test(src));
  assert.ok(!/EventSource\([^)]*ticket/.test(src));
});
check("breaker labels, stack rows and stack detail render safely", () => {
  assert.strictEqual(A.breakerLabel("closed"), "\u2713 closed");
  assert.strictEqual(A.breakerLabel("open"), "\u2717 open");
  assert.strictEqual(A.breakerLabel("half_open"), "\u2026 half_open");
  assert.strictEqual(A.breakerLabel("bogus"), "? unknown");
  assert.strictEqual(A.breakerLabel(null), "? unknown");
  const c = doc.createElement("div");
  const rows = [{ id: "alpha", title: "Alpha stack", steps: ["plan-forge", "ci-ship"], breakerState: "open" }];
  let selected = null;
  A.renderStacks(doc, c, rows, { selectedId: "alpha", onSelect: (r) => { selected = r.id; } });
  const text = dump(c);
  assert.ok(text.includes("Alpha stack (alpha)"));
  assert.ok(text.includes("plan-forge"));
  assert.ok(text.includes("ci-ship"));
  assert.ok(text.includes("\u2717 open"));
  assert.strictEqual(c.children[0].getAttribute("aria-selected"), "true");
  c.children[0]._ev.click();
  assert.strictEqual(selected, "alpha");
  selected = null;
  c.children[0]._ev.keydown({ key: "Enter", preventDefault() {} });
  assert.strictEqual(selected, "alpha");
  const plan = {
    stack: { id: "plan-build-ship", title: "Plan, build, prove, ship", goal: "Ship it" },
    steps: [{ index: 1, tool: "plan-forge", role: "plan", workflow: "gsd-plan-phase",
              workbooks: ["plugins/pstack/skills/poteto-mode/playbooks/multi-phase-plan.md"] }],
    resources: [{ kind: "gsd-workflow", path: "gsd-core/gsd-core/workflows/plan-phase.md" }],
    breaker: { failure_threshold: 2, cooldown_seconds: 3600 },
  };
  const d = A.stackDetail(plan);
  assert.ok(d.includes("stack: plan-build-ship"));
  assert.ok(d.includes("Goal: Ship it"));
  assert.ok(d.includes("1. plan-forge (plan)"));
  assert.ok(d.includes("workbook: plugins/pstack/skills/poteto-mode/playbooks/multi-phase-plan.md"));
  assert.ok(d.includes("gsd-workflow: gsd-core/gsd-core/workflows/plan-phase.md"));
  assert.ok(d.includes("failure_threshold=2"));
  const lanes = A.stackDetail({ stack: { id: "p" }, steps: [{ index: 1, tool: "investigate", role: "diagnose",
    workbooks: ["pb/investigation.md"], lanes: [{ tool: "trace-forensics", workbooks: ["pb/trace.md"] }, null,
      { tool: "<b>runtime</b>", workbooks: [] }] }, { index: 2, tool: "ralph-debug", role: "fix", workbooks: [] }] });
  assert.ok(lanes.includes("1. investigate (diagnose)"));
  assert.ok(lanes.includes("parallel lane: trace-forensics"));
  assert.ok(lanes.includes("       workbook: pb/trace.md"));
  assert.ok(lanes.includes("parallel lane: <b>runtime</b>"));
  assert.ok(!lanes.includes("parallel lane: ralph-debug"));
  const sp = A.stackDetail({ stack: { id: "p" }, steps: [
    { index: 1, tool: "execute-wave", role: "build", workbooks: [], superpowers: ["test-driven-development", "<i>x</i>"] },
    { index: 2, tool: "ci-ship", role: "ship", workbooks: [], superpowers: [] },
    { index: 3, tool: "verify-uat", role: "verify", workbooks: [], superpowers: "nope" }] });
  assert.ok(sp.includes("     superpowers: test-driven-development, <i>x</i>"));
  assert.strictEqual(sp.split("superpowers:").length, 2);
  assert.strictEqual(A.stackDetail(null), "");
  const src = require("node:fs").readFileSync(__APP__, "utf8");
  for (const lit of ['"stacks"', '"stack-breakers"', '"stack-plan"']) assert.ok(src.includes(lit), lit);
  assert.ok(!src.includes('apiCall(fetchFn, token, "stack-breaker",'), "no per-stack breaker call");
  const merged = A.mergeStackRows(
    [{ id: "alpha", title: "Alpha", steps: ["plan-forge"] }, { id: "beta" }],
    { stacks: [{ stack: "alpha", state: "open" }, { stack: "missing", state: "closed" }] },
  );
  assert.strictEqual(merged.length, 2);
  assert.strictEqual(merged[0].breakerState, "open");
  assert.strictEqual(merged[0].title, "Alpha");
  assert.strictEqual(merged[1].breakerState, "unknown");
  assert.deepStrictEqual(A.mergeStackRows([{ id: "a" }], null)[0].breakerState, "unknown");
  assert.strictEqual(A.stackFailureMessage(401), "Access denied: enter a valid token and connect.");
  assert.strictEqual(A.stackFailureMessage(0), A.MESSAGES ? A.MESSAGES.unreachable : "Cannot reach the server. Check the connection and refresh.");
  assert.ok(A.stackFailureMessage(503).includes("unavailable"));
  assert.strictEqual(A.stacksStatusLine(0, true, 0), "No workflow stacks available.");
  assert.strictEqual(A.stacksStatusLine(8, true, 0), "8 stacks");
  assert.strictEqual(A.stacksStatusLine(1, false, 0), "1 stack (breaker state unavailable)");
  assert.strictEqual(A.stacksStatusLine(7, true, 1), "7 stacks (1 stack error)");
  assert.ok(src.includes("stacksGen"));
  assert.ok(src.includes("Stack plan unavailable."));
});
check("pool rows, pool detail and pool status render safely", () => {
  const rows = A.poolRows({ pools: [
    { pool_id: "pool-aaaaaaaaaaaa", goal: "ship <img src=x onerror=1>", units: 4, waves: 2, parked: 1 },
    { pool_id: 7 }, null, { pool_id: "pool-bbbbbbbbbbbb", units: "x", waves: null },
  ] });
  assert.strictEqual(rows.length, 2);
  assert.deepStrictEqual(rows[1], { id: "pool-bbbbbbbbbbbb", goal: "", units: 0, waves: 0, parked: 0 });
  assert.deepStrictEqual(A.poolRows(null), []);
  assert.deepStrictEqual(A.poolRows({ pools: "x" }), []);
  const c = doc.createElement("div");
  let picked = null;
  A.renderPools(doc, c, rows, { selectedId: "pool-aaaaaaaaaaaa", onSelect: (r) => { picked = r.id; } });
  const text = dump(c);
  assert.ok(text.includes("pool-aaaaaaaaaaaa \u2014 ship <img src=x onerror=1>"), "untrusted goal stays text");
  assert.ok(text.includes("4 units, 2 waves, 1 parked"));
  assert.ok(text.includes("0 units, 0 waves"));
  assert.strictEqual(c.children[0].getAttribute("aria-selected"), "true");
  assert.strictEqual(c.children[1].getAttribute("aria-selected"), null);
  c.children[0]._ev.click();
  assert.strictEqual(picked, "pool-aaaaaaaaaaaa");
  picked = null;
  c.children[1]._ev.keydown({ key: " ", preventDefault() {} });
  assert.strictEqual(picked, "pool-bbbbbbbbbbbb");
  const plan = {
    pool_id: "pool-aaaaaaaaaaaa", goal: "ship", pool_size: 3, bound: 3, parked: 1,
    units: [
      { id: "b", wave: 1, worker: 2, tool: "refactor", agent: "a14-maintenance", affinity: false, status: "bound", workbooks: ["pb/refactoring.md"] },
      { id: "a", wave: 1, worker: 1, tool: "perf-issue", agent: "a13-observability", affinity: false, status: "bound", workbooks: ["pb/perf-issue.md"] },
      { id: "c", wave: 2, worker: 1, tool: "perf-issue", agent: "a13-observability", affinity: true, status: "bound", workbooks: ["pb/perf-issue.md"] },
      { id: "d", wave: null, worker: null, tool: null, status: "parked", reason: "ambiguous-selection: x, y", workbooks: [] },
    ],
    shared_workbooks: { "pb/zeta.md": ["b", "d"], "pb/perf-issue.md": ["a", "c"] },
  };
  const d = A.poolDetail(plan);
  assert.ok(d.includes("pool: pool-aaaaaaaaaaaa \u2014 ship"));
  assert.ok(d.includes("Workers: 3 \u00b7 bound 3 \u00b7 parked 1 \u00b7 waves 2"));
  assert.ok(d.indexOf("worker 1 \u00b7 perf-issue") < d.indexOf("worker 2 \u00b7 refactor"), "workers sorted within a wave");
  assert.ok(d.indexOf("Wave 1") < d.indexOf("Wave 2"));
  assert.ok(d.includes("worker 1 \u00b7 perf-issue \u00b7 a13-observability (unit c) \u00b7 reuses its workbook's worker"));
  assert.ok(d.includes("workbook: pb/refactoring.md"));
  assert.ok(d.includes("unit d: ambiguous-selection: x, y"));
  assert.ok(d.includes("pb/perf-issue.md: a, c"));
  assert.ok(d.indexOf("pb/perf-issue.md: a, c") < d.indexOf("pb/zeta.md: b, d"), "shared workbooks sorted");
  assert.strictEqual(A.poolDetail(null), "");
  assert.strictEqual(A.poolsStatusLine(0), "No workpools persisted yet.");
  assert.strictEqual(A.poolsStatusLine(1), "1 workpool");
  assert.strictEqual(A.poolsStatusLine(3), "3 workpools");
  const src = require("node:fs").readFileSync(__APP__, "utf8");
  for (const lit of ['"pools"', '"pool"']) assert.ok(src.includes(lit), lit);
  assert.ok(src.includes("poolsGen"));
  assert.ok(src.includes("Pool plan unavailable."));
});
(async () => {
  for (const [name, fn] of checks) {
    let r;
    try { await fn(); r = { name, ok: true, error: "" }; }
    catch (e) { r = { name, ok: false, error: String((e && e.message) || e).slice(0, 600) }; }
    console.log(JSON.stringify(r));
  }
})();
"""

NAMES = re.findall(r'^check\("([^"]+)"', JS, re.M)

# Drives the real init() with a fake DOM, fetch, EventSource and timers.
LIVE_JS = r"""
const assert = require("node:assert");
class Txt { constructor(t) { this.nodeType = 3; this.textContent = String(t); } }
const doc = { activeElement: null };
class El {
  constructor() { this.nodeType = 1; this.children = []; this.attrs = {}; this._text = ""; this.className = "";
    this.value = ""; this._ev = {}; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  set tabIndex(v) { this.attrs.tabindex = String(v); }
  appendChild(c) { this.children.push(c); return c; }
  replaceChildren() { if (this.children.includes(doc.activeElement)) doc.activeElement = null;
    this.children = []; this._text = ""; }
  get childNodes() { return this.children; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
  set textContent(v) { this.replaceChildren(); this._text = String(v); }
  addEventListener(ev, fn) { this._ev[ev] = fn; }
  focus() { doc.activeElement = this; if (this._ev.focus) this._ev.focus(); }
}
const els = Object.fromEntries(["connect", "token", "run", "status-filter", "search", "refresh", "status",
  "summary", "tree", "detail", "stack-list", "stacks-status", "pool-list", "pools-status"].map((i) => [i, new El()]));
Object.assign(doc, { getElementById: (i) => els[i] || null, createElement: () => new El(),
  createTextNode: (t) => new Txt(t) });
global.document = doc;
let timers = [];
global.setTimeout = (fn, ms) => { const t = { fn, ms }; timers.push(t); return t; };
global.clearTimeout = (t) => { timers = timers.filter((x) => x !== t); };
const sources = [];
global.EventSource = class {
  constructor() { this.ev = {}; this.closed = false; sources.push(this); }
  addEventListener(n, fn) { this.ev[n] = fn; }
  close() { this.closed = true; }
};
let state = "live", version = 0, ticketStatus = 200, statuses = {}, pending = [], calls = [];
const node = (id, label, children) => ({ id, kind: "unit", label, status: "running", depth: 0, children });
const answer = (sub) => ({
  runs: { runs: [{ run_id: "r1" }], latest: "r1" },
  "run-tree": { state, tree: [node("a", "A v" + version, []), node("b", "B v" + version, [])] },
  stacks: { stacks: [{ id: "alpha", title: "Alpha v" + version, steps: [] }] },
  "stack-breakers": { stacks: [] },
  "stack-plan": { stack: { id: "alpha", title: "PLAN v" + version }, steps: [] },
  pools: { pools: [{ pool_id: "p1" }] },
  pool: { plan: { pool_id: "p1" } },
})[sub];
global.window = { fetch: (url, init) => {
  if (url === "/stream/ticket") {
    calls.push("ticket");
    return Promise.resolve({ ok: ticketStatus === 200, status: ticketStatus });
  }
  const sub = JSON.parse(init.body).subcommand;
  calls.push(sub);
  const body = JSON.stringify({ result: answer(sub) });
  return new Promise((resolve) => pending.push({ age: 0, done: () =>
    resolve({ status: statuses[sub] || 200, text: async () => body }) }));
} };
require(__APP__);
const tick = () => new Promise((r) => setImmediate(r));
const settle = async () => {
  for (let i = 0; i < 10; i++) { await tick(); pending.splice(0).forEach((p) => p.done()); }
  await tick();
};
const fire = async (name) => { sources[sources.length - 1].ev[name](); await tick(); };
const runTimer = async () => { assert.strictEqual(timers.length, 1); const t = timers.shift(); t.fn(); await tick(); return t.ms; };
const connect = async () => {
  els.token.value = "tok";
  els.connect._ev.submit({ preventDefault() {} });
  await settle();
  await fire("open");
  await settle();
  assert.strictEqual(timers.length, 0, "opening the stream left a poll armed");
};
const polls = () => timers.filter((t) => t.ms === 2000).length;

const scenarios = {
  async subscribe() {
    els.token.value = "tok";
    els.connect._ev.submit({ preventDefault() {} });
    await settle();
    // The run finishes after the first load but before the stream subscribes.
    state = "complete";
    version = 1;
    await fire("open");
    await settle();
    assert.ok(els.tree.textContent.includes("A v1"), "change made before subscribing was lost");
  },
  async plans() {
    await connect();
    els["stack-list"].childNodes[0]._ev.click();
    version = 1;
    els["stack-list"].childNodes[0]._ev.click();
    const [older, newer] = pending.splice(0);
    newer.done();
    await tick();
    older.done();
    await tick();
    assert.ok(els.detail.textContent.includes("PLAN v1"), "older plan reply overwrote a newer one");
  },
  async outage() {
    await connect();
    await fire("error");
    await settle();
    assert.strictEqual(polls(), 1, "live run not polled exactly once while the stream is down");
    statuses.runs = 503;
    els.refresh._ev.click();
    await settle();
    assert.strictEqual(polls(), 1, "a failed refresh cancelled or duplicated the pending poll");
    assert.strictEqual(els.tree.childNodes.length, 0);
    const poll = timers.find((t) => t.ms === 2000);
    timers = timers.filter((t) => t !== poll);
    poll.fn();
    await settle();
    assert.ok(els.tree.textContent.includes("A v0"), "the kept poll did not restore the live run");
    statuses = {};
    state = "complete";
    els.refresh._ev.click();
    await settle();
    assert.ok(!timers.some((t) => t.ms === 2000), "a finished run is still polled");
  },
  async reentry() {
    await connect();
    version = 1;
    els.run._ev.change();
    const [before] = pending.splice(0);
    version = 2;
    els.token.value = "tok";
    els.connect._ev.submit({ preventDefault() {} });
    before.done(); // lands before any reply of the new session
    await tick();
    assert.ok(!els.tree.textContent.includes("A v1"), "reply from before reconnecting was shown");
    await settle();
    assert.ok(els.tree.textContent.includes("A v2"), "the new session's tree was not shown");
  },
  async signedout() {
    await connect();
    els.refresh._ev.click();
    const held = pending.splice(0);
    statuses.pool = 401;
    els["pool-list"].childNodes[0]._ev.click();
    await settle();
    held.forEach((p) => p.done());
    await settle();
    assert.strictEqual(els["stack-list"].childNodes.length, 0, "a late reply restored stacks after sign-out");
    assert.strictEqual(els["pool-list"].childNodes.length, 0, "a late reply restored pools after sign-out");
    assert.ok(els.status.textContent.includes("Access denied"), "a late reply replaced the sign-out status");
  },
  async resubmit() {
    state = "complete";
    await connect();
    await fire("error");
    await settle();
    assert.strictEqual(timers.length, 1);
    els.token.value = "tok";
    els.connect._ev.submit({ preventDefault() {} });
    await settle();
    assert.strictEqual(timers.length, 0, "Connect left the old retry pending");
    assert.strictEqual(sources.length, 2);
  },
  async oldtoken() {
    await connect();
    els["stack-list"].childNodes[0]._ev.click();
    const [plan] = pending.splice(0);
    els.token.value = "tok2";
    els.connect._ev.submit({ preventDefault() {} });
    plan.done();
    await tick();
    assert.ok(!els.detail.textContent.includes("PLAN"), "plan fetched with the old token was shown");
  },
  async trees() {
    await connect();
    version = 1;
    els.run._ev.change();
    version = 2;
    els.run._ev.change();
    const [older, newer] = pending.splice(0);
    newer.done();
    await tick();
    older.done();
    await tick();
    assert.ok(els.tree.textContent.includes("A v2"), "older tree reply overwrote a newer one");
  },
  async burst() {
    await connect();
    version = 1;
    els.run._ev.change();
    version = 2;
    els.run._ev.change();
    const [older, newer] = pending.splice(0);
    older.done();
    await tick();
    assert.ok(els.tree.textContent.includes("A v1"), "a reply was dropped only because a newer request is pending");
    newer.done();
    await tick();
    assert.ok(els.tree.textContent.includes("A v2"), "the newer reply was not applied");
  },
  async unauthorized() {
    for (const sub of ["stacks", "stack-breakers", "stack-plan", "pools", "pool"]) {
      statuses = {};
      await connect();
      statuses[sub] = 401;
      if (sub === "stack-plan") els["stack-list"].childNodes[0]._ev.click();
      else if (sub === "pool") els["pool-list"].childNodes[0]._ev.click();
      else els.refresh._ev.click();
      await settle();
      assert.ok(els.status.textContent.includes("Access denied"), sub + ": 401 did not sign out");
      assert.strictEqual(els.tree.childNodes.length, 0, sub + ": tree left on screen");
      assert.strictEqual(els["stack-list"].childNodes.length, 0, sub + ": stacks left on screen");
      assert.strictEqual(els["pool-list"].childNodes.length, 0, sub + ": pools left on screen");
      assert.ok(sources[sources.length - 1].closed, sub + ": stream left open");
    }
  },
  async rerender() {
    await connect();
    calls = [];
    const seen = new Set();
    for (let i = 1; i <= 60; i++) {
      version = i;
      await fire("change");
      // every reply takes three change intervals to arrive
      pending.forEach((p) => p.age++);
      const due = pending.filter((p) => p.age >= 3);
      pending = pending.filter((p) => p.age < 3);
      due.forEach((p) => p.done());
      await tick();
      seen.add(els.tree.textContent);
      assert.ok(!els.status.textContent.includes("Loading"), "background refresh flashed loading");
    }
    assert.ok(seen.size >= 5, "tree re-rendered " + seen.size + " times while events kept arriving");
    assert.ok(calls.filter((c) => c === "runs").length <= 20, "more than one refresh in flight");
    await settle();
    assert.ok(els.tree.textContent.includes("A v60"), "trailing refresh missing");
  },
  async detail() {
    await connect();
    els.tree.childNodes[1].focus();
    version = 1;
    await fire("change");
    await settle();
    assert.strictEqual(doc.activeElement, els.tree.childNodes[1], "tree focus lost on redraw");
    assert.ok(els.detail.textContent.includes("B v1"));
    const stack = els["stack-list"].childNodes[0];
    stack.focus();
    stack._ev.click();
    await settle();
    assert.ok(els.detail.textContent.includes("PLAN"));
    assert.strictEqual(doc.activeElement, els["stack-list"].childNodes[0], "stack focus lost on redraw");
    version = 2;
    await fire("change");
    await settle();
    els["status-filter"]._ev.change();
    assert.ok(els.tree.textContent.includes("A v2"));
    assert.ok(els.detail.textContent.includes("PLAN"), "tree redraw overwrote the stack plan");
    els.tree.childNodes[0].focus();
    assert.ok(els.detail.textContent.includes("A v2"));
    calls = [];
    await fire("change");
    await settle();
    assert.ok(!calls.includes("stack-plan"), "plan refetched while the tree owns the detail panel");
  },
  async reconnect() {
    state = "complete";
    await connect();
    calls = [];
    await fire("error");
    assert.ok(sources[0].closed);
    for (const sub of ["runs", "stacks", "pools"]) assert.ok(calls.includes(sub), "no refresh on fallback: " + sub);
    await settle();
    const delays = [await runTimer()];
    for (let i = 0; i < 6; i++) { await fire("error"); delays.push(await runTimer()); }
    assert.deepStrictEqual(delays, [1000, 2000, 4000, 8000, 16000, 30000, 30000]);
    assert.strictEqual(sources.length, 8);
    await settle();
    calls = [];
    await fire("open");
    assert.ok(calls.includes("runs") && calls.includes("stacks"), "no refresh after reconnecting");
    await settle();
    ticketStatus = 500;
    await fire("error");
    assert.strictEqual(await runTimer(), 1000, "backoff resets once open");
    assert.strictEqual(timers[0].ms, 2000, "a failed ticket request is retried");
    ticketStatus = 401;
    await runTimer();
    assert.strictEqual(timers.length, 0, "a rejected token is not retried");
    await settle();
    assert.ok(els.status.textContent.includes("Access denied"), "a rejected ticket went unreported");
    assert.ok(els["stacks-status"].textContent.includes("Access denied"));
    assert.strictEqual(els.tree.childNodes.length, 0, "stale tree kept after sign-out");
    assert.strictEqual(els["stack-list"].childNodes.length, 0, "stale stacks kept after sign-out");
    assert.strictEqual(els.run.childNodes.length, 0, "stale run ids kept after sign-out");
  },
};
scenarios[process.argv[2]]().then(() => console.log("OK"),
  (e) => { console.log("FAIL " + String((e && e.stack) || e)); process.exit(1); });
"""


class CoreLiveUiTest(unittest.TestCase):
    def _run(self, scenario: str) -> None:
        node = shutil.which("node")
        if node is None:
            self.fail("node is required to run the core UI behaviour tests (CI has node 22)")
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "live.cjs"
            script.write_text(LIVE_JS.replace("__APP__", json.dumps(str(APP))), encoding="utf-8")
            proc = subprocess.run([node, str(script), scenario], capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK", proc.stdout, proc.stderr)

    def test_first_stream_open_refreshes(self) -> None:
        self._run("subscribe")

    def test_older_plan_reply_does_not_overwrite_newer(self) -> None:
        self._run("plans")

    def test_failed_refresh_keeps_polling_a_live_run(self) -> None:
        self._run("outage")

    def test_connect_again_leaves_one_stream_and_no_stale_retry(self) -> None:
        self._run("resubmit")

    def test_plan_reply_for_a_replaced_token_is_dropped(self) -> None:
        self._run("oldtoken")

    def test_late_reply_is_dropped_after_reentering_the_same_token(self) -> None:
        self._run("reentry")

    def test_late_reply_is_dropped_after_sign_out(self) -> None:
        self._run("signedout")

    def test_older_tree_reply_does_not_overwrite_newer(self) -> None:
        self._run("trees")

    def test_reply_is_shown_while_a_newer_request_is_pending(self) -> None:
        self._run("burst")

    def test_401_from_any_panel_signs_out(self) -> None:
        self._run("unauthorized")

    def test_tree_rerenders_while_change_events_keep_arriving(self) -> None:
        self._run("rerender")

    def test_detail_panel_and_focus_survive_background_redraws(self) -> None:
        self._run("detail")

    def test_stream_reconnects_with_capped_backoff_and_refreshes(self) -> None:
        self._run("reconnect")


class CoreUiJsTest(unittest.TestCase):
    def test_app_js_behaviour_under_node(self) -> None:
        node = shutil.which("node")
        if node is None:
            self.fail("node is required to run the core UI behaviour tests (CI has node 22)")
        self.assertTrue(APP.is_file(), f"missing {APP}")
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "check.cjs"
            script.write_text(JS.replace("__APP__", json.dumps(str(APP))), encoding="utf-8")
            proc = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=60)
        results = {}
        for line in proc.stdout.splitlines():
            if line.startswith("{"):
                item = json.loads(line)
                results[item["name"]] = item
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertGreaterEqual(len(NAMES), 10)
        for name in NAMES:
            with self.subTest(name):
                self.assertIn(name, results, f"check did not run; stderr: {proc.stderr}")
                self.assertTrue(results[name]["ok"], results[name]["error"])


if __name__ == "__main__":
    unittest.main()
