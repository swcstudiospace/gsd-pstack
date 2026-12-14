// Pre-freeze skeleton tests for the Muse APP provider.
//
// The muse.ai chat protocol is UNKNOWN (no capture yet — see
// .planning/phases/25-muse-provider/PROTOCOL.md). These tests are
// deterministic and make zero network calls: they only exercise the
// UnavailableTransport, the synthetic MockTransport (constructor-
// injected events, NOT claimed wire shapes), pure validators/mappers,
// and provider registration against a fake `pi`.
//
// Run: node --test omp-plugin/providers/muse-app/muse-app.test.ts

import assert from "node:assert/strict";
import test from "node:test";

import { LOGIN_REMEDY, sessionFromStorage } from "./auth.ts";
import registerMuse from "./index.ts";
import { MockTransport } from "./mock-transport.ts";
import { contextToMessages, transportEventsToStream } from "./stream-map.ts";
import { UnavailableTransport } from "./transport.ts";
import type { TransportEvent } from "./transport.ts";

async function collect<T>(events: AsyncIterable<T>): Promise<T[]> {
  const out: T[] = [];
  for await (const event of events) out.push(event);
  return out;
}

// --- UnavailableTransport -------------------------------------------------

test("UnavailableTransport yields exactly one unavailable error and does not throw", async () => {
  const transport = new UnavailableTransport();
  const events = await collect(
    transport.sendChat([{ role: "user", text: "hello" }]),
  );
  assert.equal(events.length, 1);
  const [event] = events;
  assert.equal(event.type, "error");
  if (event.type !== "error") assert.fail("expected an error event");
  assert.equal(event.code, "unavailable");
  assert.match(event.message, /\/login/);
  assert.match(event.message, /phase-26|freeze/i);
});

test("UnavailableTransport on empty input still reports unavailable, never a reply", async () => {
  const events = await collect(new UnavailableTransport().sendChat([]));
  assert.equal(events.length, 1);
  assert.equal(events[0].type, "error");
});

// --- auth -----------------------------------------------------------------

test("sessionFromStorage accepts a stored {label, obtainedAt} session", () => {
  const session = sessionFromStorage({ label: "personal", obtainedAt: 1700000000000 });
  assert.ok(session);
  assert.equal(session.label, "personal");
  assert.equal(session.obtainedAt, 1700000000000);
});

test("sessionFromStorage rejects garbage", () => {
  const garbage: unknown[] = [
    null,
    undefined,
    "personal",
    42,
    true,
    [],
    {},
    { label: "personal" }, // missing obtainedAt
    { obtainedAt: 1700000000000 }, // missing label
    { label: 42, obtainedAt: 1700000000000 },
    { label: "personal", obtainedAt: "now" },
    { label: null, obtainedAt: null },
  ];
  for (const raw of garbage) {
    assert.equal(sessionFromStorage(raw), null, `expected null for ${JSON.stringify(raw)}`);
  }
});

test("LOGIN_REMEDY names the /login remedy for muse", () => {
  assert.match(LOGIN_REMEDY, /\/login/);
  assert.match(LOGIN_REMEDY, /muse/i);
});

// --- contextToMessages ----------------------------------------------------

test("contextToMessages extracts text parts only, preserving role and order", () => {
  const messages = contextToMessages({
    messages: [
      {
        role: "user",
        content: [
          { type: "text", text: "hello " },
          { type: "image", data: "NOT_TEXT_IMAGE" },
          { type: "text", text: "world" },
        ],
      },
      { role: "assistant", content: [{ type: "text", text: "hi there" }] },
      { role: "user", content: [{ type: "image", data: "NOT_TEXT_ONLY_IMAGE" }] },
      { role: "user", content: "plain string content" },
    ],
  });
  // Non-text parts must never leak into chat text (chat-only, text-only).
  for (const message of messages) {
    assert.ok(!message.text.includes("NOT_TEXT"), `non-text part leaked: ${message.text}`);
  }
  assert.deepEqual(
    messages.filter((m) => m.text !== ""),
    [
      { role: "user", text: "hello world" },
      { role: "assistant", text: "hi there" },
      { role: "user", text: "plain string content" },
    ],
  );
});

test("contextToMessages tolerates a context with no messages", () => {
  assert.deepEqual(contextToMessages({}), []);
  assert.deepEqual(contextToMessages({ messages: [] }), []);
});

// --- MockTransport + stream mapper ---------------------------------------

test("MockTransport replays injected synthetic events in order", async () => {
  const injected: TransportEvent[] = [
    { type: "text-delta", text: "synthetic-a" },
    { type: "text-delta", text: "synthetic-b" },
    { type: "done" },
  ];
  const events = await collect(
    new MockTransport(injected).sendChat([{ role: "user", text: "x" }]),
  );
  assert.deepEqual(events, injected);
});

test("mapper maps mocked text-deltas and done in order", async () => {
  const mock = new MockTransport([
    { type: "text-delta", text: "first" },
    { type: "text-delta", text: "second" },
    { type: "done" },
  ]);
  const streamed = await collect(
    transportEventsToStream(mock.sendChat([{ role: "user", text: "x" }])),
  );
  assert.deepEqual(streamed, [
    { type: "text_delta", text: "first" },
    { type: "text_delta", text: "second" },
    { type: "done" },
  ]);
});

test("mapper passes an error code and message through verbatim", async () => {
  const mock = new MockTransport([
    { type: "text-delta", text: "partial" },
    { type: "error", code: "synthetic-boom", message: "synthetic failure text" },
  ]);
  const streamed = await collect(
    transportEventsToStream(mock.sendChat([{ role: "user", text: "x" }])),
  );
  assert.deepEqual(streamed, [
    { type: "text_delta", text: "partial" },
    {
      type: "error",
      error: { code: "synthetic-boom", message: "synthetic failure text" },
    },
  ]);
});

// --- provider registration ------------------------------------------------

// Structural shapes for what the fake pi captures; the provider's own
// registration surface is intentionally type-light (see index.ts).
type CapturedStreamEvent = {
  type: string;
  text?: string;
  error?: { code: string; message: string };
};
type CapturedModel = {
  id: string;
  name: string;
  api: string;
  reasoning: boolean;
  input: string[];
  cost: Record<string, unknown>;
  contextWindow: number;
  maxTokens: number;
};
type CapturedConfig = {
  models: CapturedModel[];
  stream: (
    model: CapturedModel,
    context: unknown,
    options: unknown,
  ) => AsyncIterable<CapturedStreamEvent>;
};

test("index registers exactly one muse model and stream() reports unavailable", async () => {
  const calls: Array<{ id: string; config: CapturedConfig }> = [];
  const fakePi = {
    registerProvider(id: string, config: CapturedConfig) {
      calls.push({ id, config });
    },
  };

  registerMuse(fakePi);

  assert.equal(calls.length, 1);
  assert.equal(calls[0].id, "muse");
  const config = calls[0].config;
  assert.equal(config.models.length, 1);
  const [model] = config.models;
  assert.equal(model.id, "muse-wonder-full");
  assert.equal(model.name, "Muse Wonder Full");
  // Placeholder api kind for registration validity only; the real wire
  // id/api are UNKNOWN pending the phase-26 protocol freeze.
  assert.equal(model.api, "openai-completions");
  assert.equal(model.reasoning, true);
  assert.deepEqual(model.input, ["text"]);
  assert.equal(model.contextWindow, 1048576);
  assert.equal(model.maxTokens, 131072);
  assert.ok(model.cost && typeof model.cost === "object", "model row must carry a cost object");
  for (const value of Object.values(model.cost)) assert.equal(value, 0);

  assert.equal(typeof config.stream, "function");
  const streamed = await collect(
    await config.stream(
      model,
      { messages: [{ role: "user", content: [{ type: "text", text: "hello" }] }] },
      {},
    ),
  );
  // No live connection exists pre-freeze: the only stream event is the
  // unavailable error — never fabricated reply text.
  assert.equal(streamed.length, 1);
  assert.equal(streamed[0].type, "error");
  assert.equal(streamed[0].error?.code, "unavailable");
  assert.match(streamed[0].error?.message ?? "", /\/login/);
});

test("index registration is guarded: a missing pi/registerProvider does not throw", () => {
  assert.doesNotThrow(() => registerMuse(undefined));
  assert.doesNotThrow(() => registerMuse(null));
  assert.doesNotThrow(() => registerMuse({}));
  assert.doesNotThrow(() => registerMuse({ registerProvider: "not-a-function" }));
});
