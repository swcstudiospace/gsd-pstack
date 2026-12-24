<!-- openwiki:v1 {"module":"omp-plugin","sourcesHash":"61b8a0dc5aaa36866d426b4ba404db493070e7e04152376295e3d420db775fe5","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/extensions/substrate-live.ts","omp-plugin/providers/muse-app/auth.ts","omp-plugin/providers/muse-app/index.ts","omp-plugin/providers/muse-app/mock-transport.ts","omp-plugin/providers/muse-app/stream-map.ts","omp-plugin/providers/muse-app/transport.ts"]} -->
# omp-plugin

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module bridges omp sessions to an external Python helper for live-session steering and registers a `muse` provider whose chat stream currently always reports unavailable through a fixed internal transport seam.

## Interface

- `omp-plugin/extensions/substrate-live.ts` default-exports `substrateLive(pi)`, which registers handlers on `pi.on` for `session_start`, `before_agent_start`, `tool_result`, and `session_shutdown`.
- `omp-plugin/providers/muse-app/auth.ts` exports the `StoredSession` type, the `LOGIN_REMEDY` string constant, and `sessionFromStorage(raw)`, which returns a `StoredSession` or `null`.
- `omp-plugin/providers/muse-app/index.ts` default-exports a function taking `pi` and calling `pi.registerProvider("muse", ...)` with one model row and the internal `museStream` function as `stream`.
- `omp-plugin/providers/muse-app/transport.ts` exports `ChatMessage`, `TransportEvent`, the `MuseTransport` interface, `PROTOCOL_FROZEN`, `unavailableMessage()`, and `UnavailableTransport`.
- `omp-plugin/providers/muse-app/stream-map.ts` exports `MappedStreamEvent`, `contextToMessages(context)`, and `transportEventsToStream(events)`; `omp-plugin/providers/muse-app/index.ts` calls all three of these plus `sessionFromStorage`.
- `omp-plugin/providers/muse-app/mock-transport.ts` exports `MockTransport`, implementing `MuseTransport`, with a constructor taking an events array, a `lastMessages` field, and `sendChat(messages)`.

## Contracts

- In `omp-plugin/extensions/substrate-live.ts`, `run()` resolves to `""` if `getSessionId()` throws or the session id is not a non-empty string, and resolves to `""` on child-process `error`; otherwise it resolves to the trimmed accumulated stdout on `close`. It spawns `python3` with the `SCRIPT` constant, the literal `"omp"`, an event name, `--format text`, a 20,000 ms timeout, and writes JSON `{session_id, cwd}` to stdin, using `ctx.cwd ?? process.cwd()`.
- `before_agent_start` returns `undefined` for empty output, else a message with `customType: "substrate-steering"` and `display: true`. `tool_result` returns `undefined` within 60,000 ms of the previous tool call (tracked by `lastTool`, set before awaiting), otherwise appends the helper output as an extra text content item. `session_start` fires `run("start", ctx)` without awaiting; `session_shutdown` awaits `run("end", ctx)`.
- `sessionFromStorage` returns `null` unless `label` is a non-empty string and `obtainedAt` is a finite number `>= 0`, and returns a new object containing only those two fields.
- `PROTOCOL_FROZEN` is the literal `false` in `omp-plugin/providers/muse-app/transport.ts`. `museStream` in `omp-plugin/providers/muse-app/index.ts` uses `UnavailableTransport` both when the session is `null` or `PROTOCOL_FROZEN` is false and in the branch after that check; `UnavailableTransport.sendChat` ignores its argument and yields one `{type: "error", code: "unavailable"}` event. A thrown error from `contextToMessages` inside `museStream` is caught and replaced with `[]`.
- `contextToMessages` returns `[]` for a non-record context or non-array `messages`, skips messages without a non-empty string `role` or with no text, and extracts text from string content, string parts, or parts whose `type` is absent or `"text"` with a string `text`, falling back to a string `message.text`.
- `transportEventsToStream` skips non-record events and unknown types, coerces non-string `text`/`code`/`message` fields to `""`, preserves order, and returns immediately after yielding `{type: "done"}` for a `done` event.
- Provider registration in `omp-plugin/providers/muse-app/index.ts` returns silently if `pi` is falsy or `registerProvider` is not a function, and catches any thrown error, logging it via `console.warn`.
- `MockTransport` copies the constructor events array when given an array (otherwise stores `[]`), records a copy of array messages in `lastMessages` (or the value as-is otherwise), and replays the same stored events on every `sendChat` call.

## Connections

- `omp-plugin/extensions/substrate-live.ts` depends only on `spawn` from `node:child_process`, the host-supplied `pi.on`, and spawning `python3` with the `SCRIPT` constant, whose value in the shown source is the literal `"__AGENT_LIVE_SCRIPT__"`.
- `omp-plugin/providers/muse-app/index.ts` imports from `omp-plugin/providers/muse-app/transport.ts`, `omp-plugin/providers/muse-app/auth.ts`, and `omp-plugin/providers/muse-app/stream-map.ts`, and calls the host's `pi.registerProvider`.
- `omp-plugin/providers/muse-app/stream-map.ts` and `omp-plugin/providers/muse-app/mock-transport.ts` import only types from `omp-plugin/providers/muse-app/transport.ts`.
- `omp-plugin/providers/muse-app/auth.ts` and `omp-plugin/providers/muse-app/transport.ts` have no imports in the shown source.

## Review notes

- Check any change to the `SCRIPT` constant, the spawned argument order, `TIMEOUT_MS`, or `TOOL_INTERVAL_MS` in `omp-plugin/extensions/substrate-live.ts`, and to the event names passed to `pi.on` versus the event names passed to `run`.
- Check that `lastTool` is assigned before the `await` in the `tool_result` handler, since moving it changes the throttling behaviour under concurrent calls.
- Check changes to `sessionFromStorage` validation bounds (empty label, negative or non-finite `obtainedAt`) and that the returned object still contains only `label` and `obtainedAt`.
- If `PROTOCOL_FROZEN` is changed in `omp-plugin/providers/muse-app/transport.ts`, verify what transport `museStream` actually constructs in each branch of `omp-plugin/providers/muse-app/index.ts`.
- Check the `done`-terminates-stream and non-string coercion behaviour in `transportEventsToStream` and the message-skipping rules in `contextToMessages` against any new `TransportEvent` variants added to `omp-plugin/providers/muse-app/transport.ts`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/extensions/substrate-live.ts`
- `omp-plugin/providers/muse-app/auth.ts`
- `omp-plugin/providers/muse-app/index.ts`
- `omp-plugin/providers/muse-app/mock-transport.ts`
- `omp-plugin/providers/muse-app/stream-map.ts`
- `omp-plugin/providers/muse-app/transport.ts`
