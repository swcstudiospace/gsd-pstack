# Phase 25: Muse provider — CONTEXT (commissioning record)

Phase: 25-muse-provider. This file is the commissioning record for the
Muse provider spec: the locked HITL decisions, the evidence it starts
from, and the capture blocker that gates all live work. The protocol
ledger lives in `PROTOCOL.md` (same directory). This file commissions
spec work only; it does not claim a working provider, a captured
protocol, or any live `muse.ai` behaviour beyond the dated observations
in the evidence table below.

Status at commissioning: **live work is BLOCKED-on-capture** (see
"Capture blocker" below). Spec, mocked-test design, and Omp-surface
mapping may proceed; nothing that requires the chat wire protocol may
proceed until a capture lands and `PROTOCOL.md` is amended.

## Target

- Target product: the **Muse APP** — the `muse.ai` consumer assistant.
- Explicitly **NOT** the target:
  - NOT the Meta Model API (no API-key / developer-platform integration
    is commissioned here);
  - NOT the "Muse plan" / Muse subscription-plan surface
    as a billing or plan-management integration;
  - NOT this session's existing `muse-code` / `cursor` providers (see
    "Different backends" in the evidence table): those are different
    backends and are not evidence for the Muse APP wire protocol.
- Repository: `/root/src/repos/gsd-pstack`; commissioning branch
  `feat/muse-provider-spec` off `main` @ `46e176b` (as briefed at
  commissioning; not re-derived by this file).
- Trackers (as briefed at commissioning; tracker contents were not
  re-read by this file):
  - Linear **SPE-48909** — parent issue for this spec;
  - Linear **SPE-48910..SPE-48913** — sub-issues;
  - a Notion page in the v6 style carries the milestone record.

## HITL decisions (locked; do not relitigate)

Recorded verbatim from the commissioning brief, in two rounds. Decision
tokens in backticks are the brief's own wording. Every downstream
deliverable in this phase traces to one or more of these lines; a change
to any of them is a new HITL round, not an implementer choice.

### Round 1 — corrections to the initial framing

1. `not API` — the target is not the Meta Model API.
2. `not Muse plan` — the target is not the Muse plan surface.
3. `app itself` — the target is the Muse APP (`muse.ai` consumer
   assistant) itself.
4. `stored login` — session credentials via Omp auth storage, never
   committed. No cookie, token, or session material may be written to
   this repository, to fixtures, or to this planning tree.
5. `one model` — exactly ONE model is in scope. Display name:
   "Muse Wonder Full". The wire id is **UNKNOWN until capture**
   (`UNKNOWN` is the locked value at commissioning, not a placeholder
   to be guessed; see `PROTOCOL.md`).
6. `mocked+opt-in` — tests are mocked by default, plus an opt-in live
   smoke. The live smoke never runs in the default suite and never
   runs without an explicit opt-in (exact opt-in mechanism is a later
   phase's decision, constrained by item 4).
7. Landing (carried in the same brief): per-phase PRs, each landing
   only at Muse 5/5 review plus a green `foundation` (the repo's
   existing gate/test baseline). No 5/5 is claimed by this file.

### Round 2 — login and scope

1. `browser_relay_login` — login is performed by the user in their own
   browser via the browser relay; the provider consumes the resulting
   stored login (round 1, item 4). No credential entry, credential
   storage outside Omp auth storage, or login automation that handles
   the user's password is commissioned.
2. `chat_only` — chat-only scope: the provider sends chat and receives
   chat replies. It must **never invoke Muse app tools/actions**. Any
   Muse APP capability beyond plain chat (whatever it may be; none is
   observed yet — see `PROTOCOL.md`) is out of scope until a new HITL
   round says otherwise.

## Evidence table

Every row is labelled. `observed` = directly seen and citable as
stated; `inferred` = derived from an observation by the reasoning in
the row; `unknown` = not observed, recorded so nobody fills it in from
memory. Rows marked "as briefed" carry the commissioning brief's
observation, not a re-observation by this file's authoring task; they
must be re-cited against a primary artifact before any later phase
treats them as verified.

| # | Claim | Label | Source / date |
|---|-------|-------|---------------|
| E-1 | `muse.ai` is a Next.js app (shell/framework fingerprint in the public landing page). | observed (as briefed) | Public landing scan, 2026-12-14 (commissioning brief). |
| E-2 | Login is a Meta-account login offering mobile/email entry (login page shape; no flow, field names, or request shape recorded). | observed (as briefed) | Commissioning brief, 2026-12-14. Field-level detail: unknown (see `PROTOCOL.md` U-3). |
| E-3 | The Content-Security-Policy `connect-src` of the public site includes `wss://gateway.meta.ai`, `wss://edge-chat-latest.meta.ai`, `wss://edge-chat.meta.ai`, and `wss://shortwave.meta.ai`. These are CSP allow-list entries only; none of them is thereby a chat endpoint, and no path, port, or subprotocol is recorded. | observed (as briefed) | CSP header on the public site (commissioning brief), 2026-12-14. |
| E-4 | Public landing bundles expose NO chat protocol: no chat send endpoint, frame schema, or model wire id was found in them. | observed (as briefed) | Bundle scan (commissioning brief): "scanned 2026-12-14". |
| E-5 | Because the public bundles carry no chat protocol (E-4), the chat protocol, if it is reachable from a logged-in session at all, is only observable behind login; an authenticated capture is therefore required before any wire-level spec can be written. | inferred | Inference from E-4; the "behind login" step is an inference, not an observation. |
| E-6 | Omp extension surface for providers: `pi.registerProvider(name, { baseUrl?, apiKey?, oauth?, models[], stream(model, context, options) takeover, fetchDynamicModels, usage })` plus `registerOAuthProvider`; models accept `api`/`kind` pairs as in `models.yml`. | observed (as briefed) | `omp://extensions.md` per commissioning brief. This describes where a provider would plug in; it says nothing about the Muse APP wire (no Muse `baseUrl`, `api`, or model id follows from it). |
| E-7 | This authoring session itself runs on a provider identified as `muse-code/muse-wonder-full-1.0-contributor`. | observed | Session header of this task, 2026-12-14. |
| E-8 | The session's existing `muse-code` / `cursor` providers are DIFFERENT backends from the Muse APP: their model ids, endpoints, and auth (whatever they are — not recorded here) are not the Muse APP's, and the display-name resemblance ("Muse Wonder Full", round 1 item 5) must not be used to guess the Muse APP wire id. In particular, `muse-wonder-full-1.0-contributor` is a `muse-code` backend id, NOT a Muse APP wire id. | observed (as briefed) + inferred naming caution | Commissioning brief ("this session's existing muse-code/cursor providers are DIFFERENT backends"), 2026-12-14; the caution is inferred from E-7 plus round 1 item 5. |
| E-9 | The Muse APP model wire id for display name "Muse Wonder Full". | unknown | Round 1 item 5: "wire id UNKNOWN until capture". Resolved only by the capture in `PROTOCOL.md`. |
| E-10 | Chat send endpoint, frame schema, auth cookie names, and rate/quota surface of the Muse APP. | unknown | Not present in E-1..E-4; full ledger in `PROTOCOL.md` (U-1..U-5). |

Rules for using this table:

- No endpoint, path, header name, cookie name, field name, or model id
  may be cited from this file unless it appears above labelled
  `observed`. The four CSP hosts in E-3 may be cited only as CSP
  `connect-src` entries.
- An `inferred` row may justify *what to do next* (e.g. "capture behind
  login"); it may never justify a wire-level statement in a spec, test
  fixture, or mock. Mocks built before capture must be labelled
  "synthetic — not observed" wherever they appear (see `PROTOCOL.md`).
- If a re-observation contradicts an "as briefed" row, the row is
  corrected by amendment to this file with the new date; the old text
  is struck through, not silently replaced.

## Capture blocker (verbatim; live work BLOCKED-on-capture)

A logged-in capture was attempted on this host at commissioning and
could not be performed. As briefed at commissioning (2026-12-14):

> Capture BLOCKED on this host: browser relay not connected (no native
> host), managed Chrome fails Missing X server/$DISPLAY.

The two failure strings, exactly as briefed, are:

- Browser relay: `browser relay not connected (no native host)`.
- Managed Chrome: `Missing X server/$DISPLAY` (briefed elsewhere in
  the same commissioning context as "Missing $DISPLAY"; both spellings
  are recorded here because this task did not re-run either failure to
  capture a canonical string).

Consequence, recorded honestly: **all live Muse APP work is
BLOCKED-on-capture.** Until one of the unblock options below is carried
out *by the user on a machine/session they control* and a redacted
capture is frozen into `PROTOCOL.md`, the following are prohibited in
this phase and any downstream phase:

- writing a provider implementation against guessed endpoints or
  frames;
- writing fixtures or mocks that imitate an unobserved wire and
  presenting them as protocol-derived (labelled synthetic mocks for
  Omp-surface plumbing remain allowed; see `PROTOCOL.md`);
- running or claiming a live smoke;
- stating a model wire id anywhere except as `UNKNOWN`.

### Exact unblock steps (any ONE option is sufficient)

#### Option A — browser relay on the user's Chrome machine (preferred; matches locked `browser_relay_login`)

1. On the machine running the user's Chrome (not this host), install
   the Omp browser relay: run the Omp browser-relay install step
   (`omp browser-relay install`) so the native host the relay was
   missing ("no native host", above) is registered for that Chrome.
2. Reload the browser-relay extension in that Chrome (extensions page
   → reload), so the extension reconnects to the newly installed
   native host.
3. Confirm the relay reports connected (the "not connected" state
   above must be gone) *before* opening `muse.ai`.
4. In that Chrome, log in to `muse.ai` as the user themselves
   (`browser_relay_login`); do not hand any credential to an agent or
   script.
5. Follow the capture procedure in `PROTOCOL.md` § "Capture procedure"
   for exactly ONE user-sent test chat.

#### Option B — HAR export from the user's own browser (no relay needed)

1. In the user's own Chrome, log in to `muse.ai` and open the chat UI.
2. Open DevTools → Network tab. Enable "Preserve log". Clear the
   network log so only the test chat is recorded.
3. Send exactly ONE short, non-sensitive test message and wait for the
   reply to finish. Do not use any Muse app tools/actions
   (`chat_only`). Do not send anything the user would not paste into a
   bug report.
4. In the Network tab, export the session as HAR ("Export HAR…"),
   including WebSocket frames if the DevTools build offers them
   (whether the chat uses WebSocket at all is unknown — `PROTOCOL.md`
   U-1/U-2; the export must not presume it).
5. Deliver the HAR to the capture location named in `PROTOCOL.md`
   § "Redaction rules" and treat it as secret-bearing until the
   redaction pass there is complete: it will contain session material
   and must never be committed in raw form.
6. Note with the HAR: browser + version, date/time, and the exact test
   message text (so request/response correlation does not depend on
   guessing).

#### Option C — X session on this host (fixes only the managed-Chrome failure)

1. Start an X session on this host (or attach to an existing display)
   so that `$DISPLAY` is set for the managed Chrome launch — this
   addresses the verbatim `Missing X server/$DISPLAY` failure only.
2. Relaunch the managed Chrome and confirm it starts. Note: this does
   NOT by itself provide a login — the user must still log in to
   `muse.ai` interactively in that browser (`browser_relay_login`
   remains the locked login story; a locally started browser is only
   a substitute capture surface, not a substitute credential path).
3. Then follow `PROTOCOL.md` § "Capture procedure" for exactly ONE
   user-sent test chat.

Whichever option is used, the unblock is only complete when the
redacted field table from the capture is frozen into `PROTOCOL.md` by
amendment and this section is updated to name the option, date, and
the amending commit. Until then the BLOCKED-on-capture status above
stands.

## Locked scope for downstream phases

Derived only from the HITL rounds and evidence above; solution design
(how a provider maps Omp's `stream(...)` takeover onto the captured
wire) belongs to the architecture phase that follows capture, not to
this file.

- Provider identity: one provider, for the Muse APP only, exposing
  exactly one model with display name "Muse Wonder Full"
  (wire id `UNKNOWN` until capture). No dynamic model list may be
  presented as observed; if a later phase uses `fetchDynamicModels`,
  what it fetches from must itself be an observed capture fact.
- Auth: stored login via Omp auth storage only; login performed by the
  user via browser relay. Session material is never committed, never
  placed in fixtures, and never logged by the provider. What the
  stored login physically consists of (cookie names, token shapes) is
  unknown until capture (`PROTOCOL.md` U-3) and must not be named
  before then.
- Behaviour: `chat_only` — send chat, receive chat replies (streaming
  shape unknown until capture). Muse app tools/actions are never
  invoked, including in tests and in the live smoke.
- Tests: mocked by default; any mock of the wire before capture is
  labelled "synthetic — not observed"; after capture, mocks are
  rebuilt from the frozen field table in `PROTOCOL.md` and the
  synthetic ones are removed in the same change. Live smoke is opt-in
  only, is excluded from the default suite, and cannot exist before
  capture.
- Landing: per-phase PRs at Muse 5/5 + green `foundation` (round 1,
  item 7). This file claims neither gate.

## Out of scope

- Meta Model API integration of any kind.
- Muse plan / subscription management.
- Reusing, wrapping, or renaming this session's `muse-code` /
  `cursor` backends as the Muse APP provider (E-8).
- Any Muse APP capability beyond chat (`chat_only`).
- Any endpoint, frame, cookie, or model-id statement not labelled
  `observed` in this file or frozen by amendment in `PROTOCOL.md`.
