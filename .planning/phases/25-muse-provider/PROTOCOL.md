# Phase 25: Muse APP protocol — knowns / unknowns ledger

This is the protocol ledger for the Muse APP (`muse.ai` consumer
assistant; see `CONTEXT.md` for the commissioning record and locked
HITL decisions). It records only what has been observed, what has been
inferred from an observation, and what is still unknown. It invents
nothing: there is no endpoint path, header name, cookie name, frame
field, or model id anywhere in this file that is not carried in from
an `observed` row in `CONTEXT.md`'s evidence table.

Labelling rule (binding on every protocol statement in this file):
each statement carries exactly one of

- `observed` — directly seen, with source and date;
- `inferred` — derived from an `observed` statement, with the
  derivation stated;
- `unknown` — not observed; recorded as an open question for capture.

Procedure sections (capture, redaction, amendment) are instructions,
not protocol claims, and are marked as such; any protocol statement
inside them still carries a label.

Status: **no chat protocol has been captured yet.** Live work is
BLOCKED-on-capture (`CONTEXT.md` § "Capture blocker"). The freeze
section at the end of this file is empty until the capture procedure
below has run.

## KNOWN

### K-1 — Login page shape — `observed` (as briefed)

The Muse APP login is a Meta-account login offering mobile/email
entry. That is the whole of the observation: no form field names, no
request method or path, no redirect chain, and no post-login landing
state have been recorded. Anything more specific is `unknown`
(U-3, U-6). Source: commissioning brief, 2026-12-14 (`CONTEXT.md` E-2).

### K-2 — CSP `connect-src` WebSocket hosts — `observed` (as briefed)

The public site's Content-Security-Policy `connect-src` includes:

- `wss://gateway.meta.ai`
- `wss://edge-chat-latest.meta.ai`
- `wss://edge-chat.meta.ai`
- `wss://shortwave.meta.ai`

Source: CSP header on the public site (commissioning brief),
2026-12-14 (`CONTEXT.md` E-3). Binding cautions:

- `observed`: these four entries appear in a CSP allow-list. A CSP
  entry permits a connection; it does not state that a connection is
  made, to which path, with which subprotocol, or for what purpose.
- `inferred`: at most, the allow-list is consistent with the app
  being permitted to open WebSocket connections to Meta-operated
  hosts. It is not evidence that chat uses WebSocket, nor that chat
  uses any one of these four hosts. Host-name substrings (e.g.
  "chat" in two of them) are names, not observations of behaviour.
- No path, port, query parameter, or subprotocol for any of the four
  hosts is recorded; all such detail is `unknown` (U-1).

### K-3 — Next.js shell — `observed` (as briefed)

`muse.ai` presents a Next.js shell on its public landing page.
Source: public landing scan (commissioning brief), 2026-12-14
(`CONTEXT.md` E-1). Consequences that may be relied on: none at wire
level. In particular:

- `observed`: framework fingerprint of the public shell only.
- `unknown`: how the logged-in app is routed, rendered, or bundled;
  whether chat ships in lazily loaded chunks; every request the
  logged-in app makes.

### K-4 — Public landing bundles carry no chat protocol — `observed` (as briefed)

Scanning the public landing bundles on 2026-12-14 exposed no chat
protocol — no chat send endpoint, frame schema, or model wire id
was found in them (`CONTEXT.md` E-4). Negative observations bound
where evidence is absent; they are not evidence about the logged-in
app either way (`inferred` — absence in public bundles does not show
presence, shape, or absence behind login).

## UNKNOWN

Each item below is `unknown` as of 2026-12-14 and may only be resolved
by the capture procedure in this file (or by a new dated observation
recorded by amendment). Guessing any of them — from host names, from
the `muse-code` / `cursor` backends (`CONTEXT.md` E-8), from other
Meta products, or from other chat products — is prohibited.

- **U-1 — Transport and chat send endpoint — `unknown`.** Whether
  sending a chat message uses WebSocket, HTTP, or another transport;
  and, for whichever it is: host, path, method (if HTTP), WebSocket
  subprotocol (if WS), and connection lifecycle (per-message vs
  long-lived). K-2 does not resolve any part of this.
- **U-2 — Frame / message schema — `unknown`.** The shape of a send
  request and of a reply: field names, nesting, conversation/thread
  identifiers (their existence as well as their names), streaming vs
  single-response delivery, chunk/delta format if streaming, typing
  or presence frames if any, error frame shape, and how end-of-reply
  is signalled.
- **U-3 — Auth material — `unknown`.** Which cookies, headers, or
  tokens authenticate a logged-in session: their names, scopes,
  lifetimes/expiry behaviour, and what a stored login (locked HITL:
  "session credentials via Omp auth storage, never committed") must
  therefore persist. No cookie or token name may be written anywhere
  in this repo before capture, and after capture only names — never
  values — may be recorded here (see "Redaction rules").
- **U-4 — Rate / quota surface — `unknown`.** Whether the Muse APP
  rate-limits or quotas chat; what signal a limit produces (status,
  frame, UI state); any per-message length limit; any usage surface
  an Omp `usage` hook could honestly report. Until observed, a
  provider must report no quota/usage facts rather than invented
  ones.
- **U-5 — Model wire id — `unknown`.** The wire id for the single
  in-scope model, display name "Muse Wonder Full" (HITL round 1:
  "wire id UNKNOWN until capture"). Also `unknown`: whether a model
  is selected per message, per conversation, or not at all on the
  wire; and whether any model list is exposed to the client. If the
  capture shows no model field anywhere, that negative result is
  itself the frozen finding and the wire id remains "not present on
  the wire (observed 1 session)" — it is still never invented.
- **U-6 — Login/session lifecycle — `unknown`.** Beyond K-1's page
  shape: post-login redirects, session-expiry and re-auth behaviour,
  logout invalidation, and multi-device interaction. Needed to spec
  what happens when a stored login goes stale; not observable from
  the public site.
- **U-7 — Conversation semantics — `unknown`.** Whether the app keeps
  server-side conversation history, how history is referenced on the
  wire, whether the client resends context, and message/context size
  limits. This decides how an Omp `stream(model, context, options)`
  context would map onto the wire; the mapping may not be designed
  until U-2 and U-7 are resolved.

## Capture procedure (instructions, not protocol claims)

Purpose: resolve U-1..U-7 from exactly ONE user-sent test chat, with
secrets redacted before anything is committed. Precondition: one of
the unblock options in `CONTEXT.md` § "Exact unblock steps" has been
carried out (A: relay + `browser_relay_login`, preferred; B: HAR
export; C: local X session + interactive login).

1. **Prepare (before login).** Confirm the capture destination exists
   and is gitignored (see "Redaction rules": `.swarm/muse-captures/`,
   already covered by the repo's `.swarm/` ignore line). Decide the
   exact test message in advance: short, non-sensitive, and unique
   enough to grep for (it will appear in the capture; choose text the
   user is comfortable having in a redacted field table). Record
   browser name/version and start date/time.
2. **Log in as the user.** The user logs in to `muse.ai` themselves
   via the browser relay (HITL `browser_relay_login`). No agent,
   script, or fixture handles the password or any login form.
3. **Arm network capture.** Start CDP network capture through the
   relay (option A/C) or DevTools Network recording (option B)
   *before* sending the message, with response bodies and WebSocket
   frames included where the tool supports them. Whether the chat
   uses WebSocket is U-1 (`unknown`); the capture must record both
   HTTP traffic and WS frames so the answer is observed, not assumed.
4. **Send exactly ONE test chat.** The user sends the pre-decided test
   message once and waits for the reply to finish. `chat_only`: no
   Muse app tools/actions are touched. No second message, no
   regeneration, no settings changes during the capture — extra
   actions would create unlabelled protocol surface.
5. **Stop and store raw.** Stop the capture immediately after the
   reply completes. Save the raw artifact only into
   `.swarm/muse-captures/` (option B: move the exported HAR there).
   Raw captures are secret-bearing: they contain whatever U-3 turns
   out to be. They are never committed and never copied into the
   planning tree.
6. **Redact before analysis is shared.** Apply "Redaction rules"
   below to produce a redacted working copy. The raw artifact stays
   in the gitignored directory; only redacted material may be quoted
   in issues, PRs, or this file.
7. **Derive the field table.** From the redacted capture, record for
   the single exchange: every request/response pair and WS frame
   direction in order; for each, the field names present (values only
   where non-secret and necessary, e.g. the known test message);
   which fields correlate request to reply; and the evidence each
   U-item is resolved (or narrowed) by. Field *semantics* that are
   guessed from names are labelled `inferred`, never `observed`.
8. **Freeze by amendment.** Append the field table to § "Frozen
   capture findings" below by amending this file in its own PR:
   date, unblock option used, browser/version, test message, and the
   table. Update each U-item: resolved items move to the frozen
   section with a pointer; unresolved items stay `unknown` with a
   note of what the capture did not show. Update `CONTEXT.md`'s
   capture-blocker section in the same PR. One capture of one chat
   supports `observed (1 session, <date>)` only — statements about
   variability (retries, limits, other message kinds) remain
   `unknown` until separately observed.
9. **Mocks after freeze.** Only after step 8 may mocks/fixtures be
   called protocol-derived, and they must cite the frozen table.
   Anything built earlier keeps its "synthetic — not observed" label
   and is removed or rebuilt in the same change that introduces
   protocol-derived mocks.

## Redaction rules (instructions, not protocol claims)

- **Never committed, in any form:** cookie values, token values,
  `Authorization`-style header values, session identifiers wherever
  they appear (headers, URLs, frames, bodies), the user's mobile
  number or email, and the raw capture artifact itself. (Which of
  these exist on the Muse APP wire is U-3, `unknown`; the rule binds
  whatever the capture contains.)
- **Gitignored capture location (named):** `.swarm/muse-captures/`
  — covered by the existing `.swarm/` line in this repo's
  `.gitignore` ("Local engagement evidence (never commit)"). Raw and
  redacted working copies live there and nowhere else.
  `.planning/phases/25-muse-provider/captures/` is **not** gitignored
  at commissioning and must not be used unless a later change first
  adds it to `.gitignore` and records that in `CONTEXT.md`; prefer
  `.swarm/muse-captures/` regardless.
- **Redaction method:** replace each secret value with a stable
  placeholder that keeps correlations visible without the value:
  `<redacted:cookie:1>`, `<redacted:token:1>`, … (same value → same
  placeholder within one capture), and record the secret's *name*
  and *location* (header/cookie/field, request vs frame) since names
  are exactly what U-3 needs. Truncated-but-real prefixes are not
  redaction and are prohibited.
- **Check before any quote:** before any excerpt leaves the gitignored
  directory, grep the excerpt for the raw secret values (each must be
  absent) and for the test message (present exactly where expected).
  The frozen field table in this file carries field names and
  non-secret values only.
- **Lifetime:** the user owns the account; if the user rotates or
  revokes the session, raw captures under `.swarm/muse-captures/`
  are deleted on their say-so and any stored login must be treated
  as stale until refreshed (behaviour on staleness is U-6, `unknown`).

## Amendment rules (instructions, not protocol claims)

- This ledger changes only by dated amendment in a reviewed PR; the
  BLOCKED-on-capture status in `CONTEXT.md` changes in the same PR.
- A U-item may move to resolved only with `observed` evidence from
  the capture procedure above (source + date + one-session scope
  stated). `inferred` resolutions must keep their inference chain.
- Disproven rows (K- or frozen) are struck through with the
  correcting observation dated, never silently rewritten.
- No amendment may add an endpoint, field, cookie name, or model id
  sourced from the `muse-code` / `cursor` backends, from other Meta
  products, or from other chat products (`CONTEXT.md` E-8).

## Frozen capture findings

*(Empty at commissioning, 2026-12-14. The first entry is added by the
amendment described in "Capture procedure" step 8 and must contain:
date, unblock option used, browser/version, test message text,
ordered request/response + WS-frame field table with secrets replaced
per "Redaction rules", and the disposition of each of U-1..U-7.)*
