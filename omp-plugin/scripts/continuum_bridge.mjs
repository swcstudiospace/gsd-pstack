/**
 * Continuum bridge for Core (gsd-pstack) — Wave 3 adapter driver.
 *
 * Node bridge implementing the kernel driver discipline (SPEC §6)
 * for the C1 runner FSM, mirroring the reference driver
 * (kernel/driver/continuum.mjs) artefact-for-artefact:
 *   (1) send the event to the node's XState actor;
 *   (2) if history did not grow -> refusal, recorded locally, never mirrored;
 *   (3) for LAND, resolve the evidence ref BEFORE touching the actor;
 *   (4) insert one row into continuum_transitions (seq = history length);
 *   (5) publish the transition JSON to JetStream subject
 *       continuum.machine.<node_id> on stream CONTINUUM_MACHINES;
 *   (6) persist the snapshot (DELETE + INSERT into continuum_snapshots).
 *
 * Modes:
 *   ensure-schema                          apply continuum_schema.sql (idempotent)
 *   seed-receipt <id> <tool> <outcome> <detail> [correlation]
 *   create <node_id> <title> <owner>       register graph + node at proposed (idempotent)
 *   step <node_id> <title> <owner> <event-json-file>
 *                                          one transition; on refusal prints
 *                                          {"refused":true,"why":...} and exits 3;
 *                                          on success prints {"state","history","record"}
 *   state <node_id>                        current snapshot summary or {"exists":false}
 *   board <prefix>                         held + gated nodes under the prefix
 *
 * Plane parameters come from the environment, with Texas defaults:
 *   CONTINUUM_BENDSQL        (~/src/wave3/continuum-tools/bendsql)
 *   CONTINUUM_PASS_FILE      (~/.continuum/databend-omega.pass) — read at
 *                            runtime, never printed or logged
 *   CONTINUUM_KERNEL_PACKAGE (~/src/wave3/continuum-kernel/package)
 *   CONTINUUM_PYTHON         (~/src/wave3/continuum-tools/.venv/bin/python)
 *   CONTINUUM_PUBLISH_PY     (sibling continuum_publish.py)
 *   CONTINUUM_NATS_URL       (nats://127.0.0.1:4422, used by the publisher)
 *   CONTINUUM_NATS_CONF      (/etc/omega-plane-nats/nats-server.conf)
 *   CONTINUUM_LEDGER_DB      (kanbanos_bridge)
 *   CONTINUUM_DATABEND_HOST  (127.0.0.1)
 *   CONTINUUM_DATABEND_PORT  (8000, the canonical Nomad cosmo-databend
 *                            HTTP port; the legacy 18000 loopback
 *                            address was retired when the instance
 *                            moved behind the tailnet shim)
 */
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const HOME = process.env.HOME;
const PKG = process.env.CONTINUUM_KERNEL_PACKAGE || `${HOME}/src/wave3/continuum-kernel/package`;
const { createActor } = await import(`${PKG}/node_modules/xstate/dist/xstate.esm.js`);
const { phaseStateMachine, KERNEL_VERSION, PHASE_MACHINE_VERSION } = await import(`${PKG}/dist/src/index.js`);

const BENDSQL = process.env.CONTINUUM_BENDSQL || `${HOME}/src/wave3/continuum-tools/bendsql`;
const PASS_FILE = process.env.CONTINUUM_PASS_FILE || `${HOME}/.continuum/databend-omega.pass`;
const PW = readFileSync(PASS_FILE, 'utf8').trim();
const DB_HOST = process.env.CONTINUUM_DATABEND_HOST || '127.0.0.1';
const DB_PORT = process.env.CONTINUUM_DATABEND_PORT || '8000';
if (!/^[A-Za-z0-9.-]+$/.test(DB_HOST) || !/^\d+$/.test(DB_PORT) || +DB_PORT < 1 || +DB_PORT > 65535) {
  throw new Error(`invalid Databend endpoint: CONTINUUM_DATABEND_HOST=${DB_HOST} CONTINUUM_DATABEND_PORT=${DB_PORT}`);
}
let DSN = `databend://omega_prime:${encodeURIComponent(PW)}@${DB_HOST}:${DB_PORT}/default?sslmode=disable`;
// Legacy-endpoint fallback (F-11): the default moved from 18000 to
// 8000 in phase 101. When the operator set neither env var and a
// query against the default endpoint fails, sql() probes the legacy
// port once; if it answers, the bridge switches to it and says so on
// stderr instead of leaving the environment failing silently.
const ENDPOINT_EXPLICIT = Boolean(process.env.CONTINUUM_DATABEND_HOST || process.env.CONTINUUM_DATABEND_PORT);
let legacyProbed = false;
function probeLegacy() {
  legacyProbed = true;
  const legacy = `databend://omega_prime:${encodeURIComponent(PW)}@${DB_HOST}:18000/default?sslmode=disable`;
  try {
    execFileSync(BENDSQL, ['--query=SELECT 1'], {
      encoding: 'utf8', timeout: 10000,
      env: { ...process.env, DATABEND_DSN: legacy, BENDSQL_DSN: legacy, BENDSQL_PASSWORD: PW, DATABEND_PASSWORD: PW },
    });
  } catch {
    return false;
  }
  console.error(`continuum_bridge: Databend at ${DB_HOST}:${DB_PORT} did not answer; using the legacy endpoint ${DB_HOST}:18000 — set CONTINUUM_DATABEND_PORT to make this explicit`);
  DSN = legacy;
  return true;
}
const DB = process.env.CONTINUUM_LEDGER_DB || 'kanbanos_bridge';
const PY = process.env.CONTINUUM_PYTHON || `${HOME}/src/wave3/continuum-tools/.venv/bin/python`;
const PUBLISH = process.env.CONTINUUM_PUBLISH_PY || `${HERE}/continuum_publish.py`;

function sql(q) {
  // Credentials go via the environment, never argv: on Linux argv is
  // world-readable via /proc/<pid>/cmdline while bendsql runs.
  const run = () =>
    execFileSync(BENDSQL, [`--query=SET ROLE omega_plane; USE ${DB}; ${q}`], {
      encoding: 'utf8', timeout: 30000,
      env: { ...process.env, DATABEND_DSN: DSN, BENDSQL_DSN: DSN, BENDSQL_PASSWORD: PW, DATABEND_PASSWORD: PW },
    });
  try {
    return run();
  } catch (err) {
    if (!ENDPOINT_EXPLICIT && !legacyProbed && probeLegacy()) return run();
    throw err;
  }
}
function sqlRows(q) {
  const out = sql(q).trim();
  return out ? out.split('\n').map((l) => l.split('\t')) : [];
}
function publish(subject, obj) {
  const dir = mkdtempSync(join(tmpdir(), 'core-continuum-pub-'));
  const f = join(dir, 'pub.json');
  try {
    writeFileSync(f, JSON.stringify(obj), { flag: 'wx', mode: 0o600 });
    return execFileSync(PY, [PUBLISH, subject, f], { encoding: 'utf8', timeout: 30000, env: { ...process.env } }).trim();
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}
// Databend string literals use backslash escapes: escape backslashes
// FIRST, then quotes, so a trailing \' cannot terminate the literal
// and backslash sequences (e.g. in snapshot JSON) round-trip intact.
const esc = (s) => String(s ?? '').replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/\n/g, '\\n').replace(/\r/g, '\\r').replace(/\t/g, '\\t');
const now = () => new Date().toISOString();
const graphOf = (nodeId) => nodeId.split('/')[0];

function validateNodeId(nodeId) {
  if (!nodeId || !/^[A-Za-z0-9_-]+\/[A-Za-z0-9_-]+$/.test(nodeId)) {
    throw new Error(`invalid node_id '${nodeId}': must be '<graph>/<node>' slugs ([A-Za-z0-9_-] segments, exactly one '/')`);
  }
}

// ---- mirror machinery (SPEC §6, as the reference driver) ----
function mirrorTransition(actor, nodeId, ev) {
  const before = actor.getSnapshot().context.history.length;
  actor.send(ev);
  const h = actor.getSnapshot().context.history;
  if (h.length === before) return null;
  const rec = h[h.length - 1];
  const origin = rec.origin ?? '';
  const evidenceRef = rec.event === 'LAND' ? (ev.evidenceRef ?? '') : '';
  // No DB write here: commitTransitionSql() + persistSnapshot() run
  // transition INSERT and snapshot replace in ONE bendsql batch, and
  // publish happens only after that batch succeeds (step mode).
  return rec;
}
function commitTransitionSql(nodeId, seq, rec, ev) {
  const origin = rec.origin ?? '';
  const evidenceRef = rec.event === 'LAND' ? (ev.evidenceRef ?? '') : '';
  // DELETE-by-(node_id, seq) first makes replay idempotent: a retry of
  // the same event rewrites the same row instead of duplicating it.
  return `DELETE FROM continuum_transitions WHERE node_id = '${esc(nodeId)}' AND seq = ${seq}; `
    + `INSERT INTO continuum_transitions (node_id, graph_id, seq, from_state, to_state, event, origin_state, evidence_ref, at, note) VALUES ('${esc(nodeId)}', '${esc(graphOf(nodeId))}', ${seq}, '${esc(rec.from)}', '${esc(rec.to)}', '${esc(rec.event)}', ${origin ? `'${esc(origin)}'` : 'NULL'}, ${evidenceRef ? `'${esc(evidenceRef)}'` : 'NULL'}, '${esc(rec.at)}', '${esc(rec.note ?? '')}'); `;
}
function persistSnapshot(actor, nodeId, priorSql = '') {
  const snap = actor.getSnapshot();
  const ctx = snap.context;
  // DELETE + INSERT in the same bendsql execution as priorSql (when
  // given): no cross-process window loses the snapshot between them.
  sql(`${priorSql}DELETE FROM continuum_snapshots WHERE node_id = '${esc(nodeId)}'; `
    + `INSERT INTO continuum_snapshots (node_id, graph_id, state, gate_question, hold_reason, hold_origin, snapshot, kernel_version, saved_at) VALUES ('${esc(nodeId)}', '${esc(graphOf(nodeId))}', '${esc(String(snap.value))}', '${esc(ctx.gateQuestion ?? '')}', '${esc(ctx.holdReason ?? '')}', '${esc(ctx.holdOrigin ?? '')}', '${esc(JSON.stringify(actor.getPersistedSnapshot()))}', '${esc(`${KERNEL_VERSION}/${PHASE_MACHINE_VERSION}`)}', '${esc(now())}')`);
}
function snapshotRow(nodeId) {
  const rows = sqlRows(`SELECT snapshot FROM continuum_snapshots WHERE node_id = '${esc(nodeId)}'`);
  return rows.length ? rows[0] : null;
}
function snapshotRaw(nodeId) {
  const row = snapshotRow(nodeId);
  if (!row) return null;
  let raw = row.join('\t');
  if (raw.startsWith('"')) raw = raw.slice(1, -1).replaceAll('""', '"'); // bendsql CSV-quoting (DF-064)
  return raw;
}
function restoreActor(nodeId) {
  const raw = snapshotRaw(nodeId);
  if (raw === null) return null;
  return createActor(phaseStateMachine, { snapshot: JSON.parse(raw) }).start();
}
// Guard §4.1: a LAND ref must resolve to a real continuum_receipts row.
function resolveEvidence(ref) {
  if (!ref) return null;
  const m = /^ledger:\/\/receipts\/(.+)$/.exec(ref);
  if (!m) return null;
  const rows = sqlRows(`SELECT receipt_id, outcome FROM continuum_receipts WHERE receipt_id = '${esc(m[1])}'`);
  if (!rows.length) return null;
  const outcome = String(rows[0][1] ?? '').toLowerCase();
  return (outcome === 'pass' || outcome === 'ok') ? rows[0][0] : null;
}
function seedReceipt(receiptId, tool, outcome, detail, correlation = '') {
  // Never silently overwrite: identical re-seed is a no-op, different
  // contents under one id are an error.
  const existing = sqlRows(`SELECT tool, outcome, detail, correlation_id FROM continuum_receipts WHERE receipt_id = '${esc(receiptId)}'`);
  if (existing.length) {
    const [et, eo, ed, ec] = existing[0];
    if (et === String(tool) && eo === String(outcome) && ed === String(detail) && ec === String(correlation)) return;
    throw new Error(`receipt_id '${receiptId}' already exists with different contents; refusing to overwrite`);
  }
  sql(`INSERT INTO continuum_receipts (receipt_id, ts, correlation_id, caller, tool, outcome, detail) VALUES ('${esc(receiptId)}', '${esc(now())}', '${esc(correlation)}', 'core-continuum-adapter', '${esc(tool)}', '${esc(outcome)}', '${esc(detail)}')`);
}
function ensureGraph(graphId, title, owner) {
  const existing = sqlRows(`SELECT graph_id FROM continuum_graphs WHERE graph_id = '${esc(graphId)}'`);
  if (!existing.length) {
    sql(`INSERT INTO continuum_graphs (graph_id, title, owner, kernel_version, machine_version, created_at) VALUES ('${esc(graphId)}', '${esc(title ?? '')}', '${esc(owner ?? '')}', '${KERNEL_VERSION}', '${PHASE_MACHINE_VERSION}', '${now()}')`);
  }
}

const mode = process.argv[2];
const out = { mode, kernel: KERNEL_VERSION, phase_machine: PHASE_MACHINE_VERSION, results: [] };

if (mode === 'ensure-schema') {
  const raw = readFileSync(`${HERE}/continuum_schema.sql`, 'utf8');
  const stmts = raw.split('\n').filter((l) => !l.trim().startsWith('--')).join('\n').split(/;\s*\n/).map((s) => s.trim()).filter((s) => s.startsWith('CREATE TABLE'));
  for (const s of stmts) sql(s);
  const tables = sqlRows(`SHOW TABLES`).map((r) => r[0]).filter((t) => t.startsWith('continuum_'));
  out.results.push({ applied: stmts.length, continuum_tables: tables });
  console.log(JSON.stringify(out, null, 1));
} else if (mode === 'seed-receipt') {
  const [, , , id, tool, outcome, detail, correlation] = process.argv;
  seedReceipt(id, tool, outcome, detail, correlation ?? '');
  out.results.push({ receipt: id, resolves: Boolean(resolveEvidence(`ledger://receipts/${id}`)) });
  console.log(JSON.stringify(out, null, 1));
} else if (mode === 'create') {
  const [, , , nodeId, title, owner] = process.argv;
  validateNodeId(nodeId);
  ensureGraph(graphOf(nodeId), title ?? nodeId, owner ?? '');
  const existing = restoreActor(nodeId);
  if (existing) {
    console.log(JSON.stringify({ node_id: nodeId, state: String(existing.getSnapshot().value), history: existing.getSnapshot().context.history.length, created: false }));
  } else {
    const actor = createActor(phaseStateMachine, { input: { nodeId, title: title ?? nodeId, owner: owner ?? '' } }).start();
    persistSnapshot(actor, nodeId);
    console.log(JSON.stringify({ node_id: nodeId, state: String(actor.getSnapshot().value), history: 0, created: true }));
  }
} else if (mode === 'step') {
  const [, , , nodeId, title, owner, eventFile] = process.argv;
  validateNodeId(nodeId);
  ensureGraph(graphOf(nodeId), title ?? nodeId, owner ?? '');
  const ev = { ...JSON.parse(readFileSync(eventFile, 'utf8')) };
  ev.at = ev.at ?? now();
  // Guard §4.1 / discipline step (3): LAND resolves evidence BEFORE the actor.
  if (ev.type === 'LAND' && !resolveEvidence(ev.evidenceRef)) {
    console.log(JSON.stringify({ refused: true, why: `evidence ref does not resolve: ${ev.evidenceRef ?? '(empty)'}` }));
    process.exit(3);
  }
  const actor = restoreActor(nodeId)
    ?? createActor(phaseStateMachine, { input: { nodeId, title: title ?? nodeId, owner: owner ?? '' } }).start();
  // Optimistic concurrency: remember the exact snapshot this actor was
  // restored from; a stale writer must not overwrite a snapshot another
  // step has since landed (terminal-node resurrection).
  const expectedRaw = snapshotRaw(nodeId);
  const seqBefore = actor.getSnapshot().context.history.length;
  const stateBefore = String(actor.getSnapshot().value);
  const rec = mirrorTransition(actor, nodeId, ev);
  if (!rec) {
    console.log(JSON.stringify({ refused: true, why: `machine refused ${ev.type} in state ${stateBefore} (illegal transition or empty-evidence guard)` }));
    process.exit(3);
  }
  const seq = actor.getSnapshot().context.history.length;
  if (seq !== seqBefore + 1) throw new Error(`concurrency conflict on ${nodeId}: expected seq ${seqBefore + 1}, actor at ${seq}`);
  const rawNow = snapshotRaw(nodeId);
  if (rawNow !== expectedRaw) throw new Error(`concurrency conflict on ${nodeId}: snapshot changed since restore (expected seq ${seqBefore}); refusing stale write`);
  // Transition INSERT + snapshot replace in ONE bendsql batch, then
  // publish only after that batch succeeds.
  persistSnapshot(actor, nodeId, commitTransitionSql(nodeId, seq, rec, ev));
  const rawAfter = snapshotRaw(nodeId);
  const histAfter = rawAfter ? JSON.parse(rawAfter)?.context?.history?.length : null;
  if (histAfter !== seq) throw new Error(`concurrency conflict on ${nodeId}: snapshot at seq ${histAfter} after commit, expected ${seq}`);
  publish(`continuum.machine.${nodeId}`, { node_id: nodeId, seq, ...rec });
  console.log(JSON.stringify({ state: String(actor.getSnapshot().value), history: seq, record: rec }));
} else if (mode === 'state') {
  const nodeId = process.argv[3];
  validateNodeId(nodeId);
  const rows = sqlRows(`SELECT state, gate_question, hold_reason, hold_origin, kernel_version, saved_at FROM continuum_snapshots WHERE node_id = '${esc(nodeId)}'`);
  if (!rows.length) {
    console.log(JSON.stringify({ exists: false, node_id: nodeId }));
  } else {
    const [state, gate_question, hold_reason, hold_origin, kernel_version, saved_at] = rows[0];
    const count = Number(sqlRows(`SELECT count() FROM continuum_transitions WHERE node_id = '${esc(nodeId)}'`)[0][0]);
    console.log(JSON.stringify({ exists: true, node_id: nodeId, state, gate_question, hold_reason, hold_origin, kernel_version, saved_at, transitions: count }));
  }
} else if (mode === 'board') {
  const prefix = process.argv[3] ?? '';
  if (!/^[A-Za-z0-9_-]*$/.test(prefix)) throw new Error(`invalid board prefix '${prefix}'`);
  const board = sqlRows(`SELECT node_id, state, gate_question, hold_reason, hold_origin FROM continuum_snapshots WHERE node_id LIKE '${esc(prefix)}%' AND state IN ('held', 'gated') ORDER BY node_id`);
  out.results = board.map(([node_id, state, gate_question, hold_reason, hold_origin]) => ({ node_id, state, gate_question, hold_reason, hold_origin }));
  console.log(JSON.stringify(out, null, 1));
} else {
  throw new Error(`unknown mode ${mode}`);
}
