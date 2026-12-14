# Muse APP provider (`muse`) — pre-freeze skeleton

An Omp provider skeleton for the **Muse APP** (`muse.ai` consumer
assistant) — not the Meta Model API and not the Muse plan.

**Status: pre-freeze skeleton. Live chat does not work.**

The `muse.ai` chat protocol has not been captured yet, so no
endpoint, frame shape, cookie/token name, or wire model id is known.
This directory therefore ships registration, pure mapping logic, and
mocked tests only. It invents no wire detail: endpoint and model
wire id stay UNKNOWN until the phase-26 capture freezes them.

## What works

- **Registration**: `index.ts` registers provider id `muse` with
  exactly one model row, `muse-wonder-full` ("Muse Wonder Full").
  The row's `api: 'openai-completions'` is a placeholder api kind for
  registration validity only — the `stream()` takeover overrides
  transport, and the real wire id/api are UNKNOWN pending the
  phase-26 freeze. `contextWindow` / `maxTokens` are provisional
  display metadata only, not observed limits.
- **Unavailable, honestly**: `stream()` runs through
  `UnavailableTransport`, which opens no connection and yields a
  single `unavailable` error naming the `/login` remedy and the
  pending phase-26 freeze. Selecting the model never fabricates a
  reply.
- **Pure pieces**: `sessionFromStorage` (`auth.ts`) validates an
  opaque stored session `{label, obtainedAt}` (no credential fields
  exist in this codebase yet), and `stream-map.ts` maps an Omp
  context to text-only chat messages and transport events to stream
  events. Chat-only: the mapper has no concept of Muse app
  tools/actions and never invokes any.
- **Mocked tests**: `muse-app.test.ts` (node:test) exercises the
  unavailable transport, the synthetic `MockTransport` (injected
  test events — explicitly not claimed wire shapes), the validators
  and mappers, and registration against a fake `pi`.
  `tests/test_muse_provider_conformance.py` checks the layout, the
  single model row, and that no invented endpoint/credential
  literals or live network calls slipped into the shipped TS.
  All tests are deterministic and make zero network calls.

## What does NOT work

- **Live chat does not work.** There is no live transport: no
  endpoint is known, no connection is opened, and no message can be
  sent to or received from `muse.ai` through this provider.
- `/login muse` does not yet capture a usable session — which auth
  material a stored login must persist is unknown until capture.
- No quota/usage reporting, and no second model: exactly one model
  row is in scope by locked decision.

## How this gets unblocked (phase 26)

A user-performed capture of exactly one test chat, redacted before
anything is committed, then a dated protocol freeze. Capture
options, in preference order (full procedure, redaction rules, and
the knowns/unknowns ledger U-1..U-7):

- **A**: browser relay + interactive login in the user's own
  browser (preferred);
- **B**: HAR export of one logged-in test chat from the user's
  browser devtools;
- **C**: a local X (display) session with the user logging in
  interactively.

Raw captures stay in the gitignored `.swarm/muse-captures/` and are
never committed; only redacted field *names* enter the repo.

Spec, protocol ledger, and capture procedure:
`.planning/phases/25-muse-provider/` (`REQUIREMENTS.md`,
`PROTOCOL.md`, `CONTEXT.md`). Only after that freeze lands may a
live transport replace `UnavailableTransport` — consuming the frozen
table, never guessing around it.

## Install preview

Preview only — this installs the skeleton, and live chat stays
unavailable:

```sh
mkdir -p ~/.omp/agent/extensions
ln -s "$PWD/omp-plugin/providers/muse-app" ~/.omp/agent/extensions/muse-app
```

(or copy this directory to `~/.omp/agent/extensions/muse-app/`
instead of symlinking). The `muse` provider and its one model then
appear for selection; choosing the model reports `unavailable`
until phase 26–27 land.

## Quota and terms note

This provider is for use with your own personal Muse subscription,
chat-only, through your own stored login (session material will
live only in Omp auth storage, never in this repo). Automated or
programmatic use of a consumer subscription may be limited by the
service's terms and by whatever rate/quota surface the app enforces
— both are unobserved today and are recorded as unknown, not
assumed. If in doubt, check the current `muse.ai` terms before
using a stored login this way; nothing here works around login,
quota, or access controls.
