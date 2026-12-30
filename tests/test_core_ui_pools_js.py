"""Pool panel races in core_app/static/app.js (phase 65), run under node.

Loads the REAL app.js with a fake DOM and a fake ``fetch`` whose responses the
test resolves out of order, so a stale pool list or a stale pool plan must not
overwrite a newer one.
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "core_app" / "static" / "app.js"

JS = r"""
const assert = require("node:assert");
class Txt { constructor(t) { this.nodeType = 3; this.textContent = String(t); } }
class El {
  constructor(id) { this.id = id; this.nodeType = 1; this.children = []; this.attrs = {}; this._text = "";
    this.className = ""; this.value = ""; this._ev = {}; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  set tabIndex(v) { this.attrs.tabindex = String(v); }
  appendChild(c) { this.children.push(c); return c; }
  removeChild(c) { this.children.splice(this.children.indexOf(c), 1); return c; }
  replaceChildren(...cs) { this.children = []; this._text = ""; cs.forEach((c) => this.children.push(c)); }
  get firstChild() { return this.children[0] || null; }
  get childNodes() { return this.children; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
  set textContent(v) { this.children = []; this._text = String(v); }
  addEventListener(ev, fn) { this._ev[ev] = fn; }
  focus() {}
}
const ids = ["connect", "token", "run", "status-filter", "search", "refresh", "status", "summary", "tree",
  "detail", "stack-list", "stacks-status", "pool-list", "pools-status"];
const els = Object.fromEntries(ids.map((i) => [i, new El(i)]));
global.document = { getElementById: (i) => els[i] || null, createElement: () => new El(""),
  createTextNode: (t) => new Txt(t) };
const pending = { pools: [], pool: [] };
global.window = { fetch: (url, init) => {
  const call = JSON.parse(init.body);
  const reply = (status, body) => ({ status, text: async () => JSON.stringify(body) });
  if (call.subcommand === "pools" || call.subcommand === "pool") {
    return new Promise((resolve) => pending[call.subcommand].push({ args: call.args, resolve: (b) => resolve(reply(200, b)) }));
  }
  return Promise.resolve(reply(503, { error: "bridge_unavailable" }));
} };
global.EventSource = undefined;
require(__APP__);
const tick = () => new Promise((r) => setTimeout(r, 0));
const row = (id, units) => ({ pool_id: id, goal: "g-" + id, units, waves: 1, parked: 0 });
const plan = (id, tool) => ({ result: { plan: { pool_id: id, goal: "plan-" + id, pool_size: 1, bound: 1, parked: 0,
  units: [{ id: "u", wave: 1, worker: 1, tool, agent: "task", affinity: false, status: "bound", workbooks: [] }] } } });
const listText = () => els["pool-list"].textContent;
(async () => {
  els.token.value = "tok";
  els.connect._ev.submit({ preventDefault() {} });
  await tick();
  assert.strictEqual(els["pools-status"].textContent !== "", true);
  assert.strictEqual(pending.pools.length, 1, "connect asks for the pool list once");

  // a refresh issued while the first list is in flight: only the newest answer may render
  els.refresh._ev.click();
  await tick();
  assert.strictEqual(pending.pools.length, 2);
  pending.pools[1].resolve({ result: { pools: [row("pool-bbbbbbbbbbbb", 2)] } });
  await tick();
  pending.pools[0].resolve({ result: { pools: [row("pool-aaaaaaaaaaaa", 1)] } });
  await tick();
  assert.ok(listText().includes("pool-bbbbbbbbbbbb") && !listText().includes("pool-aaaaaaaaaaaa"),
    "a stale pool list must not overwrite a newer one");
  assert.strictEqual(els["pools-status"].textContent, "1 workpool");

  // two plans in flight: the plan of the pool selected last wins, in either arrival order
  pending.pools.length = 0;
  els.refresh._ev.click();
  await tick();
  pending.pools[0].resolve({ result: { pools: [row("pool-aaaaaaaaaaaa", 1), row("pool-bbbbbbbbbbbb", 2)] } });
  await tick();
  const [rowA, rowB] = els["pool-list"].children;
  rowA._ev.click();
  await tick();
  rowB._ev.click();
  await tick();
  assert.strictEqual(pending.pool.length, 2);
  assert.deepStrictEqual(pending.pool.map((p) => p.args.pool_id), ["pool-aaaaaaaaaaaa", "pool-bbbbbbbbbbbb"]);
  pending.pool[1].resolve(plan("pool-bbbbbbbbbbbb", "refactor"));
  await tick();
  pending.pool[0].resolve(plan("pool-aaaaaaaaaaaa", "perf-issue"));
  await tick();
  assert.ok(els.detail.textContent.includes("pool: pool-bbbbbbbbbbbb") && els.detail.textContent.includes("refactor"),
    "a stale pool plan must not overwrite the selected one");
  assert.ok(!els.detail.textContent.includes("perf-issue"));
  console.log("OK");
})().catch((e) => { console.log("FAIL " + String((e && e.message) || e)); process.exit(1); });
"""


class CorePoolUiRaceTest(unittest.TestCase):
    def test_stale_pool_responses_never_overwrite_newer_ones(self) -> None:
        node = shutil.which("node")
        if node is None:
            self.fail("node is required to run the core UI behaviour tests (CI has node 22)")
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "check.cjs"
            script.write_text(JS.replace("__APP__", json.dumps(str(APP))), encoding="utf-8")
            proc = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
