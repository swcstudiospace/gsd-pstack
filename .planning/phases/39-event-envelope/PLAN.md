# Phase 39 — PLAN

Branch `feat/dispatch-v9-p39`. All scripts are stdlib-only Python, follow the
`dispatch_trace.py` idiom (module docstring with data shape, `--self-test`,
exit codes 0/1/2, errors as JSON on stderr, sibling modules loaded by path).

## Contract C0 (single source of truth for all lanes)

### Envelope v1 (one JSON object per line)

```
{"schema_version": 1,
 "event_id":  "<run_id>:<seq>",
 "run_id":    str   # ^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$ (fan-out id)
 "seq":       int   # >= 1, per run, strictly increasing
 "type":      "run.started" | "unit.bound" | "unit.parked" | "unit.started"
              | "unit.succeeded" | "unit.failed" | "run.finished",
 "ts":        "YYYY-MM-DDTHH:MM:SSZ"   # display only, never used for ordering
 "unit_id":   str | null              # ^[a-z0-9][a-z0-9_-]{0,40}$
 "subcommand":str | null              # registry tool name, ^[a-z0-9][a-z0-9_-]{0,40}$
 "workbook":  str | null              # repo-relative path, <= 200 chars
 "record_id": str | null              # runner run id for the unit
 "duration_ms": int | null            # >= 0
 "error":     {"code": str, "summary": str} | null   # summary <= 200 chars
 "detail":    {"units": int} | {"succeeded": int, "failed": int, "parked": int, "pending": int} | null}
```

Allowlist rule: `emit` builds the envelope from named parameters only. Any
other field is dropped. `error.summary` is control-char neutralised
(`[\x00-\x1f\x7f-\x9f]` -> `?`), secret-scrubbed (see below), clipped to 200.
Secret scrub replaces with `[REDACTED]`: `sk-[A-Za-z0-9_-]{16,}`, `gh[pousr]_[A-Za-z0-9]{20,}`,
`xox[abprs]-[A-Za-z0-9-]{10,}`, `AKIA[0-9A-Z]{16}`, `Bearer\s+\S+`, `-----BEGIN [A-Z ]*PRIVATE KEY-----`,
and `(?i)(token|secret|password|passwd|api[_-]?key|authorization)\s*[=:]\s*\S+`.
Absolute paths under the repo root are made repo-relative in `error.summary`.

Type -> unit status: `unit.bound` pending, `unit.started` running,
`unit.succeeded` succeeded, `unit.failed` failed, `unit.parked` parked.
`run.started` and `run.finished` carry no unit_id.

### Log
`.gsd/_events/<run_id>.jsonl` under the repo root. Append-only. Max line 4096
bytes (an event that would exceed is dropped and counted, never truncated
mid-JSON). Reader refuses non-regular files and symlinks, reads at most 4 MiB,
tolerates a truncated final line (counted in `invalid_lines`).

### Python API: `omp-plugin/scripts/dispatch_events.py`

```
SCHEMA_VERSION = 1
EVENT_TYPES = (...)             # as above
UNIT_STATUS = {"unit.bound": "pending", ...}
class Emitter:                  # per (repo, run_id)
    def __init__(self, repo, run_id, *, clock=None)   # clock() -> aware datetime
    def emit(self, type, **fields) -> bool            # NEVER raises; False on any failure
def emit(repo, run_id, type, **fields) -> bool        # one-shot convenience, same guarantees
def log_path(repo, run_id) -> Path | None             # None when run_id invalid
def read_log(repo, run_id) -> dict                    # {"events": [dict], "invalid_lines": int, "error": str|None, "exists": bool}
def reduce_events(run_id, events, *, invalid_lines=0, read_error=None) -> dict   # pure model, below
def load_model(repo, run_id) -> dict                  # read_log + reduce_events
def latest_run_id(repo) -> str | None                 # newest log by mtime (name tie-break)
```
`emit` assigns `seq` = (last seq in log) + 1 while holding `fcntl.flock(LOCK_EX)`
on the log file (best effort where fcntl is missing), writes ONE `os.write` to
an `O_APPEND|O_CREAT|O_NOFOLLOW` fd, mode 0o644. Fields not in the allowlist
raise nothing: they are ignored. Invalid `type`, invalid ids, or any OSError ->
return False (no logging, no exception).

### Reducer model (what every renderer consumes)

```
{"schema_version": 1,
 "run_id": str,
 "state": "empty" | "live" | "complete" | "partial" | "error",
 "problems": [str],                  # deterministic order, human readable
 "unsupported_version": bool,        # an event had schema_version > 1 (ignored, flagged)
 "gaps": [[from_seq, to_seq]],       # missing seq ranges inclusive
 "events_seen": int, "duplicates": int, "invalid_lines": int, "last_seq": int,
 "started": bool, "finished": bool,
 "counts": {"pending": int, "running": int, "succeeded": int, "failed": int, "parked": int},
 "units": [{"unit_id", "status", "subcommand", "workbook", "record_id",
            "error": {"code","summary"} | None,
            "started_at": ts|None, "ended_at": ts|None, "duration_ms": int|None,
            "last_seq": int, "orphan": bool}]}   # sorted by unit_id
```
Reducer rules (all pure, no clock, no IO):
1. Drop events that are not dicts, lack required fields, have a bad type, or a
   bad id/seq; each is described in `problems` ("event N ignored: reason"),
   capped at 20 entries then "... and K more".
2. `schema_version` > 1: ignore the event, set `unsupported_version`, add a problem.
   `schema_version` missing/<1: invalid.
3. Dedupe by `event_id` (first wins), count `duplicates`. Sort the rest by
   `(seq, event_id)`. Unknown extra fields are ignored.
4. Per unit, the highest-`seq` event decides `status`; subcommand/workbook/
   record_id come from the latest event that carries them. `unit.*` events whose
   unit has no `unit.bound`/`unit.parked` are kept but `orphan: true` (+problem).
5. `gaps` from the accepted seq set (1..last_seq).
6. `state`: read_error -> "error"; unsupported_version and no accepted events ->
   "error"; no accepted events -> "empty"; integrity problems (gaps, invalid
   lines, orphans, unsupported_version) -> "partial"; `finished` and no
   pending/running units -> "complete"; `finished` with pending/running units
   -> "partial"; otherwise "live".
7. Idempotence/commutativity: the model is identical for any permutation and any
   duplication of the same event set.

### Renderer API: `omp-plugin/scripts/dispatch_runtree.py`

Consumes the reducer model above. Hierarchy rendered:
run -> unit (subagent) -> subcommand -> workbook.
```
UI_STATES = ("loading", "empty", "live", "complete", "partial", "error")   # "large" is a layout flag
LARGE_THRESHOLD = 50           # units; above it units are collapsed by default
def view_state(model, *, loading=False) -> str
def build_tree(model) -> list[dict]       # nodes: {"id","kind":"run|unit|subcommand|workbook","label","status","depth","children"}
def render_tui(model, *, color, width=100, expanded=None, cursor=None, loading=False) -> str
def render_html(model, *, loading=False) -> str     # one self-contained file, no script
def handle_key(ui, key) -> dict           # pure: ui = {"cursor": node_id, "expanded": [ids], "filter": None|status, "quit": bool}
def initial_ui(model) -> dict
```
CLI: `dispatch_runtree.py [--repo ROOT] [--run-id ID|latest] [--watch] [--interval S]
[--max-polls N] [--interactive] [--no-color] [--out FILE] {tui,html,json}`.

## Lanes

| Lane | Owner files | Depends on |
|---|---|---|
| A events | `omp-plugin/scripts/dispatch_events.py`, `tests/test_dispatch_events.py` | C0 |
| B runtree | `omp-plugin/scripts/dispatch_runtree.py`, `tests/test_dispatch_runtree.py` | C0 (hand-built model fixtures) |
| C wiring | `omp-plugin/scripts/fanout_dispatch.py`, `tests/test_fanout_dispatch.py` | lane A in the tree |
| D glue | `.github/workflows/ci.yml`, `CHANGELOG.md`, `omp-plugin/docs/command-suite.md` | A, B, C names |

Wave A = lanes A+B in parallel. Wave B = lane C (subagent) + lane D (inline,
mechanical). Orchestrator verifies after each wave.

## Verification (phase exit)
- `python3 -m unittest tests.test_dispatch_events tests.test_dispatch_runtree tests.test_dispatch_trace tests.test_fanout_dispatch`
- `python3 -m unittest discover -s tests`
- `--self-test` of `dispatch_events.py`, `dispatch_runtree.py`, `fanout_dispatch.py`
- `python3 omp-plugin/scripts/catalog_lint.py --repo .` exit 0; `run_record.py scan` exit 0
- Real-artifact drill: real `fanout_dispatch dispatch` + `join` in a temp repo, then `dispatch_runtree.py tui/html/json` over the produced log.
- PTY drive of `--interactive` (cursor, expand/collapse, quit).
- PR: Muse 5/5 + green `foundation`.

## Success criteria (maps to v9 Phase 39 goal)
1. Envelope is versioned; emission never raises or changes caller results.
2. Reducer is commutative/idempotent; gaps, duplicates, truncated lines, unknown fields, newer versions handled.
3. Run-tree shows loading, empty, live, error, partial, large states; keyboard navigation; no-color/plain output; HTML needs no script and escapes every value.
4. Secrets and control characters never reach the log or any renderer.
5. fanout_dispatch dispatch/join emit events; a real drill reads back N units -> N subcommands -> N workbooks.
