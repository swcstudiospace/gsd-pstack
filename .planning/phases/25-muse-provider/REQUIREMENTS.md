# Phase 25: Muse provider spec — REQUIREMENTS

Machine-checkable acceptance criteria for the Muse provider
(phases 25–28), commissioned on branch `feat/muse-provider-spec`
off `main` @ `46e176b`. Tracking: Linear parent `SPE-48909`,
sub-issues `SPE-48910`–`SPE-48913`; Notion page (v6 style) exists.
Target (HITL-locked): the **Muse APP** (`muse.ai` consumer
assistant) — NOT the Meta Model API and NOT the Muse plan.
Locked HITL decisions: `auth=stored_login` (session credentials
held only in Omp auth storage, never committed), `models=one`
(exactly ONE model row; display name `Muse Wonder Full`; wire id
UNKNOWN until capture), `scope=chat_only` (never invoke Muse app
tools/actions), `tests=mocked_plus_optin_live` (mocked tests in
CI; live smoke opt-in only), `landing=per_phase_prs` (25 spec →
26 capture/freeze → 27 extension/tests → 28 install/docs/smoke/
closeout; Muse 5/5 + green `foundation` per PR). `gsd-core/`
and `plugins/` are read-only submodules.

Observed evidence only (cite, never invent endpoints):

- `muse.ai` is a Next.js app with Meta-account login (mobile /
  email); its CSP `connect-src` includes `wss://gateway.meta.ai`,
  `wss://edge-chat-latest.meta.ai`, `wss://edge-chat.meta.ai`,
  `wss://shortwave.meta.ai` (observed 2026-12-14). These hosts are
  CSP observations, NOT a frozen chat endpoint: no criterion below
  names any of them as the transport.
- Public landing bundles expose NO chat protocol (scanned
  2026-12-14): no endpoint path, frame shape, or wire model id is
  known today.
- Capture is currently BLOCKED on the commissioning host: browser
  relay not connected (no native host) and managed Chrome fails
  with a missing X server / `$DISPLAY`. Phase 26 (capture +
  protocol freeze) therefore stays BLOCKED until a user-performed
  capture lands; phases 27–28 must not guess around it.
- Omp extension surface (`omp://extensions.md`):
  `pi.registerProvider(name, {baseUrl?, apiKey?, oauth?, models[],
  stream(model, context, options), fetchDynamicModels, usage})`
  plus `registerOAuthProvider`; model rows accept `api`/`kind`
  pairs as in `models.yml`. The `stream()` takeover is the seam
  this provider implements.

Conventions (house format, as
`.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`):

- Every criterion is Given/When/Then and names its verification:
  `unittest` (`python3 -m unittest discover -s tests`), a
  `node --test` run over the provider's mocked-transport tests, a
  file/grep assertion over named paths, or a CI/PR record. A
  criterion passes only on the observed result named in its Then
  clause. An unrun leg is reported `unavailable`/`BLOCKED`, never
  passed.
- "Observed" means present in a redacted user capture artifact
  (phase 26) or in the evidence block above. Anything else —
  endpoint, frame field, event kind, wire model id, token/usage
  field — is UNKNOWN and must be written as UNKNOWN, never filled
  in by analogy with other providers.
- Phase tags show where each criterion is proven: 26 = capture +
  protocol freeze, 27 = extension + mocked tests, 28 = install /
  docs / smoke / closeout.

## Architecture (phase 25; frozen here, implemented 26–28)

C4 containers (fan-out budget 3): `omp-host`, `muse-extension`,
`muse-transport`, `omp-auth-storage`, `muse-app-service`
(external, `muse.ai`), `mocked-transport` (test-only). Relations:
`omp-host → muse-extension`, `muse-extension → muse-transport`,
`muse-extension → omp-auth-storage`,
`muse-transport → muse-app-service`,
`mocked-transport → muse-extension`. Fitness (A03 registry
checks, phase 25): `arch_c4_fanout` container_count 6,
relation_count 5, max_fan_out 2 ≤ 3, over_budget [], isolated [];
`arch_layer_violations` over layer order
`host → extension → transport → external` (assignments
`omp-host`/host, `provider-registration` + `stream-mapper`/
extension, `session-transport` + `mocked-transport`/transport,
`muse-app-service`/external): violation_count 0, checked_edges 5;
`arch_cycle_check`: has_cycle false, cyclic_node_count 0. The
transport is the ONLY module that may depend on the external
service; the stream mapper depends on a transport interface so the
mocked transport substitutes it in tests without code paths
diverging. No container depends on the Meta Model API or Muse
plan surfaces — they are out of scope and absent from the model.

### Frozen file layout (phases 26–28; paths stable, never renamed)

| Path | Phase | Role |
|---|---|---|
| `.planning/phases/25-muse-provider/REQUIREMENTS.md` | 25 | This spec (AC-* stable IDs) |
| `.planning/phases/25-muse-provider/PLAN.md` | 25 | DAG 25→26→27→28, lanes, gates |
| `omp-plugin/providers/muse-app/PROTOCOL.md` | 26 | Protocol freeze: ONLY observed endpoints/frames/wire model id, each cited to a redacted capture artifact; UNKNOWN where unobserved |
| `omp-plugin/providers/muse-app/fixtures/` | 26 | Redacted capture shapes (frame skeletons; no cookies/tokens/PII) consumed by phase-27 tests |
| `omp-plugin/providers/muse-app/index.ts` | 27 | Extension entry: `pi.registerProvider` id `muse`, one model row, `stream()` takeover wiring |
| `omp-plugin/providers/muse-app/stream-map.ts` | 27 | Pure mapping: Omp context → Muse request frames; Muse frames → Omp stream events (per `PROTOCOL.md` only) |
| `omp-plugin/providers/muse-app/transport.ts` | 27 | Live session transport; exists only over the phase-26 freeze; before freeze it reports unavailable and opens no connection |
| `omp-plugin/providers/muse-app/mock-transport.ts` | 27 | Test transport replaying `fixtures/` shapes; zero network |
| `omp-plugin/providers/muse-app/auth.ts` | 27 | `/login` oauth/session import into Omp AuthStorage; logged-out detection |
| `omp-plugin/providers/muse-app/*.test.ts` | 27 | `node --test` mocked-transport tests (AC-TEST-1) |
| `tests/test_muse_provider_conformance.py` | 27 | Python conformance: layout, one-model pin, no-secrets, no-live-calls-in-CI (AC-TEST-2) |
| `omp-plugin/providers/muse-app/smoke.ts` | 28 | Opt-in live smoke entry behind explicit env flag (AC-SMOKE-1) |
| `omp-plugin/docs/` muse row/pages | 28 | Install + `/login` + smoke docs (A15 lane) |

### Frozen error mapping (phase 27 implements; wording stable)

Conditions name transport-observable facts only; which concrete
signal (HTTP status vs in-band frame) carries each condition is
fixed in phase 26's `PROTOCOL.md` from capture — until then the
mapping is keyed to the condition, never to an invented signal.

| Observed condition | Omp-visible result | Fallback |
|---|---|---|
| No stored login (logged out) at `stream()` entry | Explicit unavailable error naming provider `muse` and `/login` as the remedy; no connection opened | NONE — never `muse-code`, never Meta Model API |
| Session rejected/expired (HTTP 401/403 if observed, or the captured session-expired signal) | Auth error `session-expired`; stored credential treated as stale; stream terminates with error event | NONE; user re-runs `/login` |
| Rate limited (HTTP 429 if observed, or the captured rate-limit signal) | Rate-limit error; a retry hint is surfaced ONLY if the capture shows one, else no hint field | NONE; no silent retry loop |
| Transport (e.g. WebSocket, if that is the frozen transport) closes mid-stream | `transport-closed` error; already-emitted deltas stand; stream terminates with error event | NONE; no reconnect-into different provider |
| Frame kind/field with no `PROTOCOL.md` mapping | `protocol-error`, fail closed; frame kind recorded redacted; frame is never guessed into a text/tool delta | NONE |
| `PROTOCOL.md` freeze absent (phase 26 incomplete) | Live transport reports unavailable; only the mocked transport runs | NONE |
| Wire model id still UNKNOWN (no freeze) | Model row present for display, live `stream()` reports unavailable before any connection | NONE |

## A. Capture & protocol freeze (phase 26; BLOCKED until user capture)

- **AC-CAPTURE-1** Given a user-performed capture of an
  authenticated `muse.ai` chat session, when
  `omp-plugin/providers/muse-app/PROTOCOL.md` is written, then
  every endpoint, frame shape, event kind, and the wire model id
  it freezes is cited to a redacted artifact under
  `omp-plugin/providers/muse-app/fixtures/` (cookies, tokens,
  account identifiers, and message PII removed; frame skeletons
  only), and anything the capture does not show is written
  UNKNOWN. Given NO capture artifact exists, when any phase-27/28
  work is attempted, then the live transport stays mocked /
  unavailable (per the error table) and phase 26 is reported
  BLOCKED — never unblocked by analogy, bundle scraping of
  authenticated routes, or guessed endpoints. Verification:
  per-claim citation grep (every frozen fact in `PROTOCOL.md`
  carries a `fixtures/` reference); secrets scan over `fixtures/`
  finds no cookie/token-shaped values; with `fixtures/` absent,
  `node --test` mocked suite still passes and the live transport
  probe reports unavailable without opening a connection.

## B. Provider extension (phase 27)

- **AC-PROTO-1** Given the extension at
  `omp-plugin/providers/muse-app/`, when it is loaded by Omp,
  then it calls `pi.registerProvider` exactly once with id
  `muse` and a `models` list of exactly ONE row whose display
  name is `Muse Wonder Full` and whose wire id is the phase-26
  frozen value (absent a freeze: live streaming unavailable, per
  the error table), and `stream(model, context, options)` maps
  the Omp context to Muse request frames and Muse response
  frames back to Omp stream events — text deltas and tool-call
  deltas emitted ONLY for frame kinds the freeze observed mapping
  to them, every other frame kind failing closed per the error
  table. Verification: `node --test` registration test asserts
  one registration, id `muse`, exactly one model row, display
  name `Muse Wonder Full`; stream-mapping tests drive each
  `fixtures/` shape through the mocked transport and assert the
  exact emitted Omp event sequence, including a seeded unmapped
  frame yielding `protocol-error` and no delta.
- **AC-PROTO-2** (chat-only guard) Given any Omp context —
  including contexts carrying tool definitions or history that
  could elicit app actions — when `stream()` runs, then no frame
  that invokes a Muse app tool/action is ever sent: outbound
  frames are chat frames only, and inbound app-action frames (if
  the freeze observes any) are never executed and never mapped
  to Omp tool calls unless the freeze observed them as ordinary
  assistant tool-call deltas. Verification: `node --test` guard
  test records every outbound frame over the mocked transport
  for tool-bearing contexts and asserts each matches a chat-frame
  shape from `fixtures/`; grep over the extension finds no
  app-action invocation site.

## C. Auth / stored login (phase 27)

- **AC-AUTH-1** Given `/login` for provider `muse`, when the
  user completes the oauth/session import flow, then the session
  credential is stored via Omp AuthStorage (the
  `registerOAuthProvider`/`oauth` seam) and nowhere else: no
  credential value appears in the repo, in logs, in fixtures, or
  in test output. Verification: `node --test` auth test with a
  fake session asserts AuthStorage is the only write target;
  Python conformance (AC-TEST-2) secrets-scans the provider tree
  and `git status` shows no credential-bearing file.
- **AC-AUTH-2** Given no stored login (or a session rejected as
  expired), when `stream()` is invoked for `Muse Wonder Full`,
  then it fails with the explicit unavailable / `session-expired`
  error of the frozen error table, naming `/login` as the remedy,
  and never silently falls back to `muse-code/…`, to the Meta
  Model API, or to any other provider. Verification:
  `node --test` logged-out test asserts the error kind/message
  and asserts zero connections opened and zero other-provider
  registrations or calls.

## D. Tests (phase 27; CI makes zero live calls)

- **AC-TEST-1** Given the provider tree, when
  `node --test` runs over
  `omp-plugin/providers/muse-app/*.test.ts`, then the suite
  passes using ONLY `mock-transport.ts` replaying redacted
  `fixtures/` shapes, covering: registration one-model pin
  (AC-PROTO-1), context→frame and frame→event mapping for every
  frozen frame kind, the chat-only guard (AC-PROTO-2), logged-out
  and session-expired errors (AC-AUTH-2), rate-limit and
  transport-closed errors, and the unmapped-frame fail-closed
  leg. Verification: recorded `node --test` exit 0 with network
  disabled/absent; a fixture-shape mutation (rename a frozen
  frame field) makes the mapping test fail, proving the tests pin
  observed shapes, not echoes.
- **AC-TEST-2** Given `tests/test_muse_provider_conformance.py`,
  when `python3 -m unittest discover -s tests` runs, then it
  passes and pins: every frozen-layout path exists; exactly one
  model row with display `Muse Wonder Full`; no secret-shaped
  strings anywhere under `omp-plugin/providers/muse-app/`; no
  live-call site reachable from CI (the live transport is invoked
  only behind the AC-SMOKE-1 flag, and every endpoint string in
  the tree — if any — is cited in `PROTOCOL.md`, so with no
  freeze there are zero endpoint strings). Verification: per-file
  unittest run exits 0; seeding a fake token string or an
  uncited endpoint string into a temp copy makes it fail.

## E. Opt-in live smoke (phase 28)

- **AC-SMOKE-1** Given the smoke entry
  (`omp-plugin/providers/muse-app/smoke.ts`), when it is run
  WITHOUT its explicit opt-in env flag set, or without a stored
  login, or before the phase-26 freeze exists, then it prints
  `unavailable` with the missing precondition named and exits
  with honest non-pass wording (never "pass"/"ok"/green), opening
  no connection. Given the flag set AND a stored login AND the
  freeze present, when it runs, then it performs exactly one live
  chat round-trip through the frozen transport and reports the
  observed result (stream completed, or the frozen error-table
  kind it hit). Verification: flag-absent and logged-out runs
  recorded with `unavailable` output and non-pass exit wording;
  the live leg is recorded only when actually run by a user with
  a stored login — CI never sets the flag (AC-TEST-2).

## F. Gates & landing (phases 25–28)

- **AC-GATE-1** Given any phase PR (25, 26, 27, 28), when CI
  runs, then `python3 -m unittest discover -s tests` is fully
  green (`.github/workflows/ci.yml` `foundation` job) with zero
  live Muse calls made. Verification: CI record on the PR.
- **AC-GATE-2** Given a `node --test` self-test step is added to
  CI for `omp-plugin/providers/muse-app/` (phase 27), when CI
  runs on that and every later PR, then the step stays green and
  runs only against the mocked transport. Verification: CI
  record; step definition shows no smoke/flag/live invocation.
- **AC-GATE-3** Given the per-phase landing
  (25 spec → 26 capture/freeze → 27 extension/tests → 28
  install/docs/smoke/closeout), when each phase PR is reviewed,
  then it merges only at Muse 5/5 with green `foundation`,
  and no phase starts before its predecessor merged — in
  particular phase 27's transport mapping consumes only the
  merged phase-26 `PROTOCOL.md` freeze. Verification: PR records
  (Muse verdict + `foundation` status) per phase, in order.

## Non-negotiable honesty rules (all phases)

- NEVER invent an endpoint: no URL, path, frame field, event
  kind, or wire model id appears in any artifact unless observed
  in a redacted capture (AC-CAPTURE-1) or in the observed-evidence
  block above (CSP hosts are observations, never the frozen
  transport).
- NEVER fake a pass: no test, gate, smoke, or review is recorded
  as passed/live/5/5 unless it actually ran and was observed in
  that phase's evidence. Phase 26 is BLOCKED until a user capture
  lands; blocked is reported as BLOCKED, `unavailable` as
  `unavailable`.
- NEVER commit a credential: session material lives only in Omp
  AuthStorage (AC-AUTH-1); captures are redacted before they
  touch the repo.
- Chat-only forever: widening scope beyond chat (invoking Muse
  app tools/actions) or adding a second model row requires a new
  HITL decision amending this file under the same AC IDs — IDs
  are never renumbered.
- Read-only upstreams: no artifact edits anything under
  `gsd-core/` or `plugins/`; writes stay in
  `omp-plugin/providers/muse-app/`, `tests/`, docs, and
  `.planning/phases/25–28…/`.
