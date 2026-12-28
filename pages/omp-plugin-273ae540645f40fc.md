<!-- openwiki:v1 {"module":"omp-plugin","sourcesHash":"c168b7418e6828d3c94d3f037e3b80c00a3b077e8849552e0a5ef2ec705227f9","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/extensions/substrate-live.ts","omp-plugin/providers/muse-app/auth.ts","omp-plugin/providers/muse-app/index.ts","omp-plugin/providers/muse-app/mock-transport.ts","omp-plugin/providers/muse-app/stream-map.ts","omp-plugin/providers/muse-app/transport.ts"]} -->
# omp-plugin

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module exposes an omp extension that forwards session lifecycle events to an external Python helper and delivers its output as steering messages, and a Muse provider that currently returns an unavailable error for every chat request.

## Interface

- `omp-plugin/extensions/substrate-live.ts` default-exports `substrateLive(pi)`, which registers handlers via `pi.on` for `input`, `session_start`, `session_switch`, `session_branch`, `before_agent_start`, `tool_result`, and `session_shutdown`, and delivers steering via `pi.sendMessage` with `customType: "substrate-steering"`.
- `omp-plugin/providers/muse-app/auth.ts` exports `StoredSession`, `LOGIN_REMEDY`, and `sessionFromStorage(raw)`.
- `omp-plugin/providers/muse-app/transport.ts` exports `ChatMessage`, `TransportEvent`, `MuseTransport`, `PROTOCOL_FROZEN`, `unavailableMessage()`, and `UnavailableTransport`.
- `omp-plugin/providers/muse-app/stream-map.ts` exports `MappedStreamEvent`, `contextToMessages(context)`, and `transportEventsToStream(events)`.
- `omp-plugin/providers/muse-app/mock-transport.ts` exports `MockTransport`, implementing `MuseTransport`, with `events`, `lastMessages`, and `sendChat(messages)`.
- `omp-plugin/providers/muse-app/index.ts` default-exports a function that calls `pi.registerProvider("muse", ...)` with one model row `muse-wonder-full` and `stream: museStream`; `museStream` is not exported.

## Contracts

- In `omp-plugin/extensions/substrate-live.ts`, `sessionOf` returns the session id only when `getSessionId()` returns a non-empty string, swallowing exceptions; `run` resolves `""` without spawning when there is no session. `start` spawns `python3 [SCRIPT, "omp", event, "--format", "text"]`, sends `{session_id, cwd}` as JSON on stdin, applies a 20,000 ms timeout except for `listen`, caps collected stderr at 4,000 characters, and invokes its callback once via a `finished` flag on `error` or `close`.
- `warnOnce` in `omp-plugin/extensions/substrate-live.ts` extracts a reason with `/^agent_live: (.+)$/m`, notifies at most once per session id held in the module-level `warned` set, truncates to 200 characters, and swallows `notify` exceptions.
- `listen` in `omp-plugin/extensions/substrate-live.ts` returns `undefined` when `SUBSTRATE_LIVE_WAKE === "off"`, `ctx.agent?.kind === "sub"`, `ctx.mode` is `"print"` or `"json"`, or there is no session. Otherwise it keeps one child, rescheduling after 1,000 ms when output arrived, or with backoff `min(5000 * 2 ** failures, 300000)` when it did not; `failures` resets when output arrives or the child lived at least 60,000 ms. It calls `unref` on the timer, child, and child streams where present, and the returned stop function sets `stopped`, clears the timer, and kills the child.
- Steering from the listener in `omp-plugin/extensions/substrate-live.ts` triggers a turn only while `unattendedWakes++ <​ 8`, delivered as `followUp`; beyond that it uses `triggerTurn: false` and `deliverAs: "nextTurn"`. An `input` event resets `unattendedWakes` to 0. `tool_result` is throttled to one `run("tool", ...)` per 60,000 ms, updating `lastTool` before awaiting.
- `sessionFromStorage` in `omp-plugin/providers/muse-app/auth.ts` returns `null` unless `label` is a non-empty string and `obtainedAt` is a finite number `>= 0`; on success it returns a fresh `{label, obtainedAt}` object, dropping other fields.
- `PROTOCOL_FROZEN` in `omp-plugin/providers/muse-app/transport.ts` is `false`. `UnavailableTransport.sendChat` yields exactly one `{type: "error", code: "unavailable", message: unavailableMessage()}` event.
- `museStream` in `omp-plugin/providers/muse-app/index.ts` catches errors from `contextToMessages` and substitutes `[]`; when the session is `null` or `PROTOCOL_FROZEN` is false it yields the unavailable transport's events, and the branch after that check also constructs `UnavailableTransport`. Registration returns silently when `pi.registerProvider` is not a function and logs to `console.warn` on a thrown error.
- `contextToMessages` in `omp-plugin/providers/muse-app/stream-map.ts` returns `[]` for a non-record context or non-array `messages`, skips messages without a non-empty string `role` or with no text, and takes text from string content, from string or text/typeless parts of array content, or from a string `message.text` fallback.
- `transportEventsToStream` in `omp-plugin/providers/muse-app/stream-map.ts` skips non-record events and unknown types, maps `text-delta` to `text_delta` and `error` verbatim-coerced to strings, and on `done` yields `{type: "done"}` and returns without consuming later events.
- `MockTransport` in `omp-plugin/providers/muse-app/mock-transport.ts` copies the constructor's events array, records a copy of the latest `messages` in `lastMessages`, and replays the same events in order on every `sendChat` call.

## Connections

- `omp-plugin/extensions/substrate-live.ts` depends only on `node:child_process` (`spawn`) and on the literal `SCRIPT` value `"__AGENT_LIVE_SCRIPT__"` as the spawned program path; it reads `process.env.SUBSTRATE_LIVE_WAKE` and falls back to `process.cwd()`.
- `omp-plugin/providers/muse-app/index.ts` imports from `omp-plugin/providers/muse-app/transport.ts`, `omp-plugin/providers/muse-app/auth.ts`, and `omp-plugin/providers/muse-app/stream-map.ts`. `stream-map.ts` and `mock-transport.ts` import only types from `transport.ts`; `auth.ts` and `transport.ts` have no imports in the shown code.

## Review notes

- Check any change to `SCRIPT`, event names, or the stdin payload in `omp-plugin/extensions/substrate-live.ts` against the spawned program's expected arguments, since no validation of the child’s output shape occurs before it is sent as steering content.
- Check listener lifecycle changes in `omp-plugin/extensions/substrate-live.ts`: `session_switch` and `session_branch` call `relisten`, which stops the previous listener; `session_shutdown` stops listening before `run("end", ...)`, then deletes the id from `warned` using a direct `getSessionId()` call that is not wrapped in `try/catch`, unlike `sessionOf`.
- Check changes to the wake counter, throttling, or backoff constants in `omp-plugin/extensions/substrate-live.ts`, because `lastTool` and `failures` mutate before or independently of child success, so error paths still consume throttle and backoff state.
- Check changes to `PROTOCOL_FROZEN` or the branch after it in `omp-plugin/providers/muse-app/index.ts`: as shown, both paths construct `UnavailableTransport`, so flipping the flag alone produces no live behaviour.
- Check changes to validation in `omp-plugin/providers/muse-app/auth.ts` and mapping in `omp-plugin/providers/muse-app/stream-map.ts` for the dropped-field and skipped-message rules above, and check that `done` still terminates `transportEventsToStream`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/extensions/substrate-live.ts`
- `omp-plugin/providers/muse-app/auth.ts`
- `omp-plugin/providers/muse-app/index.ts`
- `omp-plugin/providers/muse-app/mock-transport.ts`
- `omp-plugin/providers/muse-app/stream-map.ts`
- `omp-plugin/providers/muse-app/transport.ts`
