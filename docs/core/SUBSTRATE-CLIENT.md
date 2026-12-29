# Substrate client

Core runs the loops; the Substrate stores what they produce and serves the read models (loop health, budgets, replay, provenance, precedent, failure patterns, programme graphs). Until Substrate 40 Phase 6 the two met only through the host-routed memory fabric outbox (`memory_fabric.py pending` / `ack` / `ingest`), which cannot answer a question at a decision point. `omp-plugin/scripts/substrate_client.py` is the one place Core speaks to the Substrate directly.

## What it is

A stateless MCP-over-HTTP client: one JSON-RPC `tools/call` POST per call, the same wire the Substrate's own dispatcher uses; replies arrive plain or SSE-framed and both are read. It is `urllib` only (Core's only pinned dependency is Tornado), with an injectable opener so its tests open no socket.

```text
SubstrateClient.call(tool, arguments) -> reply            raises SubstrateError (payload = the tool's own error object when it sent one)
SubstrateClient.degrade(tool, arguments) -> Answer        never raises
Answer(ok, reply, degraded, reason)
```

## The consumer contract

**A Substrate outage never stops a loop.** Consumers call `degrade`. A degraded answer (not configured, unreachable, HTTP error, the tool is off, the caller is refused) means "no opinion": `reason` says why (`substrate-not-configured`, the tool's own code such as `loop-health.disabled`, `t: HTTP 500`, `transport error (URLError)`), and a consumer records that in its evidence instead of inventing an answer. Only `ok` is a real answer.

## Configuration

| Variable | Meaning |
| --- | --- |
| `SUBSTRATE_MCP_URL` | the `/mcp` endpoint (default `http://127.0.0.1:7410/mcp`); must be `https` unless the host is loopback (exactly `localhost` or a loopback IP address in full form; `localhost.` and `127.1` count as remote) |
| `SUBSTRATE_SURFACE` | the surface Core calls as (default `omp`); the token must belong to it |
| `SUBSTRATE_TOKEN_<SURFACE>`, `SUBSTRATE_TOKEN`, `SUBSTRATE_TOKEN_FILE`, `SUBSTRATE_TOKENS_DIR/<surface>` | the bearer, first found wins |

Without a bearer the Substrate refuses anonymous calls, so the client does not try: it is *unconfigured* and every call degrades. A plain `http` URL to any other host (or any other scheme) is unconfigured too, so the bearer is never sent over it. The bearer is never logged, echoed in an error or written anywhere; transport errors name the exception class only.

The bearer goes only to the configured endpoint. Redirects are refused, because following one would carry the bearer to wherever it points: a 3xx reply fails like any other HTTP error (`t: HTTP 302`). A loopback endpoint is reached directly, never through an environment proxy (`HTTP_PROXY`, `HTTPS_PROXY`); other hosts follow the environment's proxy settings.

Core has no surface of its own on the Substrate (owner ruling, 2026-12-20): it uses `omp`. Anything Core must be able to trust from the Substrate (a halt advice, a precedent) is written by the Substrate under a reserved action Core cannot forge.

## CLI

`substrate_client.py call TOOL --args '{"graph_id": "..."}'` prints `{ok, degraded, reason, reply}` (exit 0 answered, 1 degraded, 2 usage). `substrate_client.py --self-test` proves the wire, the failure modes and the degrade contract.

## Run receipts

With `SUBSTRATE_CAPTURE_TOOLS=on` (`1`, `true`, `yes` or `on`; off by default), a run that reaches `done`, `blocked` or `failed` reports one `tool.receipt` through this client (`substrate_receipt.py`, tool `events_emit`): tool `gsd_<subcommand>`, the run id as `call_id`, outcome `ok` / `denied` / `error`, start time and duration (whole seconds), and a digest and the key names of the dispatch inputs (`prompt`, and `tool` when named), never their values. The session is `SUBSTRATE_SESSION_ID` when set, else the run id. Reporting waits at most 1.5 s and a failure only prints a warning on stderr. Runs moved by the Rust `gsd-run` port report nothing.
