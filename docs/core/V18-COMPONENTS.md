# v18 components: the not-done v17 pieces

These four stdlib-only modules close the gaps recorded in
`.planning/phases/73-closeout/AUDIT.md` row 11 and section C: the Agentic
Verification gate state machine, the Linear -> Notion sync engine, HITL queue
persistence, and the PR/merge module, plus populated `chain` entries in
`omp-plugin/registry/skill-chains.json`.

All four follow the Core conventions: stdlib only, no network code, state under
`.gsd/` (Core-owned), injected clients/guards, strict validation with findings
naming the offending entry, structured JSON on stdout, and a `--self-test`.

## 1. Agentic Verification gate state machine (`agentic_verify.py`)

A phase reaches `complete` only when every fatal claim has a pass evidence
record whose `phase_digest` equals the current digest. The executing worker's
self-assertion is refused (`verifier_identity` must differ from
`executor_identity`).

- Claims: `claim_id`, `kind` (`checks_pass` | `artifacts_exist_and_match` |
  `acceptance_criteria_hold`), `statement`, `verifier_ref`, `verifier_kind`
  (`command` | `artifact_inspection` | `skill` | `workbook` | `human`), `fatal`,
  `expected`; optional `depends_on`, `timeout_seconds`, `independent` (must be
  true). Unknown keys are rejected.
- Evidence (append-only): `VE-<phase>-<claim>-a<attempt>` with `phase_digest`,
  `attempt`, verifier identity/kind/ref, `classification` (`pass`,
  `fail_transient`, `fail_deterministic`, `unverifiable`, `blocked_on_human`),
  `output_digest`, `artifact_refs`, `logical_ref`, `executed_at`, `supersedes`.
  Re-recording an identical pass record is an idempotent no-op.
- `phase_digest` = sha256 over `schema`, `phase_key`, `CONTEXT.md` digest (or
  `missing`), sorted `PLAN*` digests, and sorted claimed changed-file digests.
  A changed plan/context invalidates earlier pass evidence.
- State machine: `not_started -> in_progress -> verifying -> complete`, side
  states `blocked_hitl` and `verification_failed`. `resume` returns to
  `verifying` (clears the pending HITL question, optional extra attempts).
- Retries: `fail_transient` retries while `attempt < budget` (default 3).
  `fail_deterministic`, `unverifiable`, `blocked_on_human` and budget
  exhaustion set `blocked_hitl` and record ONE batched HITL question per phase
  carrying the failing `evidence_ids` and `logical_refs`.
- Non-fatal claims without a passing record mark the gate result `partial` and
  do not block completion.
- Exit codes: 0 ok/complete, 1 findings, 2 usage, 3 blocked on HITL, 5
  verification failed.
- CLI: `init`, `begin`, `verify`, `record`, `gate`, `resume`, `state`,
  `digest`, `--self-test`.
- Storage: `<repo>/.gsd/_verify/<phase_key>.json`.

Example:

```
python3 omp-plugin/scripts/agentic_verify.py init --phase 74-demo --milestone v18 \
  --executor-id worker-1 --claims claims.json --changed-file omp-plugin/scripts/agentic_verify.py
python3 omp-plugin/scripts/agentic_verify.py begin --phase 74-demo
python3 omp-plugin/scripts/agentic_verify.py verify --phase 74-demo
python3 omp-plugin/scripts/agentic_verify.py record --phase 74-demo --claim V-01 \
  --classification pass --verifier-id verifier-1 --verifier-kind command --output-digest <sha256>
python3 omp-plugin/scripts/agentic_verify.py gate --phase 74-demo
```

## 2. Linear -> Notion issue sync engine (`issue_sync.py`)

Projects a milestone as a Linear parent issue and each phase as a Linear
sub-issue, then mirrors the managed fields to Notion. Injected clients only;
no transport import or network call exists.

- Client protocol: `lookup(key) -> id | None`, `create(key, payload) -> id`,
  `update(remote_id, payload)`, `read(remote_id) -> dict`. Clients raise
  `RateLimited` or `Unavailable` for retryable failures.
- Correlation tokens: `gsd-poteto:<milestone>` (parent) and
  `gsd-poteto:<milestone>:<phase>` (sub-issue). Adopt-before-create: state id,
  else `lookup(token)`; an orphaned remote record is adopted, never duplicated.
  Notion lookup key is the Linear identifier.
- Managed-field allowlists are deny-by-default (`LINEAR_MANAGED_FIELDS`,
  `NOTION_MANAGED_FIELDS`); a payload key outside the allowlist raises
  `SyncError` before any client call. Human-authored fields are never sent.
- Status mapping: `not_started -> not-started`, `in_progress` / `verifying ->
  in-progress`, `blocked_hitl -> blocked`, `verification_failed ->
  verification-failed`, `complete -> complete`. `blocked` and
  `verification-failed` require and carry `blocked_reason`.
- Linear is the source of truth: a Notion `Status` divergence is logged in
  `divergences` and overwritten with the Linear value.
- Degradation: `RateLimited`/`Unavailable` retry with bounded backoff
  (`max_tries`, injected `sleep`, 0.5s doubling capped at 8s), then append a
  `pending` record and continue; Notion outage logs a pending mirror + a
  divergence. Exit 3 when pending records remain.
- Exit codes: 0 ok, 1 findings, 2 usage, 3 degraded.
- CLI: `sync --items FILE --root R [--client FILE.py] [--dry-run] [--now TS]`,
  `status --root R`, `--self-test`.
- Storage: `<root>/.gsd/_issuesync/state.json`.

## 3. HITL queue persistence (`hitl_queue.py`)

Append-only JSONL under `<root>/.gsd/_hitl/queue.jsonl`, flock-guarded. Record
kinds: `question`, `answer`, `pause`.

- Question: `key` (16 hex = sha256 of scope + normalized statement + sorted
  option keys), `scope` (`phase:<k>` / `milestone:<k>`), `statement`, `context`,
  `options` (`[{key,label,consequence}]`, 2..8), `recommended`, `blocking`,
  `created_at`.
- `enqueue` dedupes by key. `enqueue_batch` validates the whole batch first and
  appends nothing if any item is invalid (atomic); it dedupes within the batch
  and against existing questions.
- Answers are human-only (`source` must be `human`; autonomous sources are
  refused), immutable (same option is idempotent; a different option is
  `already_answered_conflict`).
- `pause` records the exact blocking point and the sorted open question keys
  for the scope (requires at least one open question). `resume` returns the
  latest pause point plus answers once every pending key is answered; exit 3
  while questions remain open.
- Exit codes: 0 ok/resumable, 1 findings/refused, 2 usage or corrupt store
  (malformed line fails closed), 3 blocked.
- CLI: `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, `state`,
  `--self-test`.

## 4. PR/merge module (`pr_merge.py`)

Pure merge evaluation bound to the exact head SHA plus the PR lifecycle around
injected `client` and `guard` objects. No network code; no direct push to Main.

- `branch_name(milestone, phase) -> feat/<milestone>-<phase>` (validated keys).
- `evaluate(pr, required_checks, check_runs, muse, bypass, hitl_open)` refuses
  with named blockers: `merge_conflict`, `hitl_open`, `bypass_invalid`,
  `required_check_missing:<ctx>`, `required_check_red:<ctx>:<state>`,
  `muse_unverified`, `muse_stale_head`, `muse_below_5`, `muse_open_comments`,
  `muse_not_armed`. Checks must be green on the exact head SHA.
- Muse bypass: a `required-check-exclusion` record
  (`type`, `check` = `Ultrathink Muse Review`, `scope` =
  `branch:<head_ref>`, `authorised_by`, `recorded_at`, `reason`). Only the Muse
  required check may be excluded; scope must match the branch exactly; an
  invalid bypass never weakens the gate.
- `ensure_pr` adopts an existing PR for the deterministic head branch before
  creating one (idempotent resume).
- `merge_pr` passes the evaluated head SHA to `client.merge`; when a bypass
  applies it calls `guard.relax(check, scope)` and always `guard.restore(saved)`
  in `finally`, recording `restore_ok` (snapshot identical) and the bypass in
  the audit record. Refusals are audited (`merge_refused`) and never merge.
- `render_pr_body(spec)` renders a deterministic body: Summary, Linked issues
  (`Fixes <Linear>` + sub-issues), Verification evidence ids, HITL answers,
  Review (Muse 5/5 on the head SHA or the recorded bypass), Known gaps; token
  looking strings are redacted with `[REDACTED]`.
- Exit codes: 0 ok/eligible, 1 refused, 2 usage/IO.
- CLI: `branch --milestone M --phase P`, `evaluate --input FILE`,
  `body --input FILE`, `--self-test`.
- State: `<root>/.gsd/_pr/<phase_key>.json`. Audit:
  `<root>/.gsd/_pr/audit.jsonl`.

## 5. Manifest chains

`omp-plugin/registry/skill-chains.json` now populates three `chain` entries:

- `execute-wave -> plan-forge` (plan-forge skills/workbook then the build wave)
- `review-fix -> code-review-deep`
- `ci-ship -> review-fix` (nested: `code-review-deep -> review-fix -> ci-ship`,
  depth 2 <= `max_depth` 3)

`tests/test_skill_chains.py::RealManifestTests::test_shipped_chain_expands_dependencies_before_the_entry`
asserts the expansion order on the shipped manifest.

## 6. Composition

One `/gsd-poteto` phase flow can use all four together:

1. `agentic_verify.py init/begin/verify` declares the phase's claims as the
   worker starts.
2. Verification producers record evidence with `agentic_verify.py record`; a
   failure escalates to `blocked_hitl` with one batched question. That question
   is queued with `hitl_queue.py enqueue` (or `enqueue_batch`), the run pauses
   with `hitl_queue.py pause`, and resumes via `hitl_queue.py resume` once a
   human answers.
3. `issue_sync.py sync` updates the Linear phase sub-issue and mirrors the
   managed fields to Notion (status `blocked` / `verification-failed` carries
   the reason).
4. `agentic_verify.py gate` reaches `complete` only on current-digest pass
   evidence; then `pr_merge.py ensure_pr` / `merge_pr` opens or adopts the
   phase PR and merges only an eligible head (green required checks, Muse 5/5
   or a recorded scoped bypass, no open HITL, mergeable).

Each module is independently usable; none imports another at runtime, so
failing one never takes the others down.

## 7. Verification

- `tests/test_agentic_verify.py` (18 tests): validation, state machine, digest
  sensitivity, self-assertion refusal, retry budget and escalation, resume,
  idempotent record, non-fatal partial, CLI and `--self-test`.
- `tests/test_issue_sync.py` (24 tests): validation, status mapping, create +
  rerun zero creates, orphan adoption, 429 retry/pending, Notion outage,
  human-field preservation, conflict resolution, blocked reasons, PR refs, CLI.
- `tests/test_hitl_queue.py` (12 tests): validation, key determinism, dedupe,
  atomic batch, answer semantics, pause/resume, persistence/corruption, CLI.
- `tests/test_pr_merge.py` (20 tests): branch, every evaluate blocker, bypass
  validation, body + redaction, `ensure_pr` idempotency, merge happy/refused/
  bypass/restore-on-exception, CLI.
- CI (`.github/workflows/ci.yml`) compiles the four scripts and runs their
  `--self-test`s; `code_quality.py` scans them.

## 8. v19 additions

- **Preflight gate** (`omp-plugin/scripts/preflight.py`, `docs/core/PREFLIGHT.md`):
  fail-closed read-only checks before a run mutates anything — roadmap
  parseable, STATE heading, registry valid (`tools.json` + `skill_chains.check`
  covering skill/workbook resolution), required environment variable NAMES
  present (values never printed), GitHub CLI path available, optional
  `--require-clean` worktree check. Exit 0 ok / 1 findings / 2 usage.
- **Bridge read-only views** (`core_app/bridge_pool.py`): `verify-state`,
  `hitl-queue`, `issue-sync`, `pr-state` expose the four v18 state stores over
  `POST /dispatch` with the bearer token, no writes (see
  `docs/core/HTTP-BRIDGE.md`).
- **One batched HITL question per phase**: `agentic_verify.py` now records a
  single question carrying every failing claim's evidence ids and logical refs
  (`claims` list included), matching its documented contract.
- **Planning health**: the eight missing phase directories (v7 phases 30-33,
  v15 phases 63-66) now carry CONTEXT/PLAN artifacts, so
  `planning_health.py` reports zero issues.
- **Composition test**: `tests/test_v18_composition.py` walks preflight ->
  agentic_verify escalation -> hitl queue pause/answer/resume -> issue_sync
  -> pr_merge (evaluate, ensure_pr, bypass merge with guard restore) end to
  end.
- **Review-driven hardening**: `pr_merge.py` refuses a non-40-hex head SHA,
  a bypass without a head ref, a Muse record with a malformed `comments_open`
  or missing `armed: true`, a second merge of an already-merged state, and
  returns `EXIT_REFUSED` (`restore_failed`) if branch protection was not
  restored; `redact` is word-boundary aware and covers `gh[oprus]_`; keys use
  `fullmatch` (trailing newlines rejected); `agentic_verify.py` rejects
  escaping phase keys and rechecks the digest for an already-complete phase;
  `issue_sync.py` saves state per entity and skips the Notion mirror when the
  Linear step failed.
