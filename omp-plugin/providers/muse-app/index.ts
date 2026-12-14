// Muse provider — PRE-FREEZE skeleton (phase 25 spec, phase 26 pending).
//
// The Muse wire protocol is UNKNOWN: no capture has landed yet. The
// model row below is display/registration metadata only; its api kind
// is a PLACEHOLDER chosen for registration validity and its id is a
// local row id — both the wire id and the wire api are UNKNOWN pending
// the phase-26 freeze. The stream() takeover overrides transport
// entirely and, until the freeze, reports unavailable through
// UnavailableTransport, opening no connection of any kind.

import {
  PROTOCOL_FROZEN,
  UnavailableTransport,
  type ChatMessage,
} from "./transport.ts";
import { sessionFromStorage } from "./auth.ts";
import {
  contextToMessages,
  transportEventsToStream,
} from "./stream-map.ts";

// Provisional display metadata only (contextWindow / maxTokens / cost
// are not observed wire values; see this directory's README).
const MUSE_MODEL = {
  id: "muse-wonder-full",
  name: "Muse Wonder Full",
  api: "openai-completions",
  reasoning: true,
  input: ["text"],
  cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
  contextWindow: 1048576,
  maxTokens: 131072,
};

async function* museStream(
  _model: any,
  context: any,
  options: any,
): AsyncIterable<any> {
  const session = sessionFromStorage(options?.session ?? null);
  let messages: ChatMessage[];
  try {
    messages = contextToMessages(context);
  } catch {
    messages = [];
  }
  if (session === null || !PROTOCOL_FROZEN) {
    const transport = new UnavailableTransport();
    yield* transportEventsToStream(transport.sendChat(messages));
    return;
  }
  // Unreachable until PROTOCOL_FROZEN flips in phase 26: a live
  // transport is wired here only over the frozen protocol. Until
  // then the pre-freeze skeleton still reports unavailable.
  const transport = new UnavailableTransport();
  yield* transportEventsToStream(transport.sendChat(messages));
}

export default function (pi: any): void {
  try {
    if (!pi || typeof pi.registerProvider !== "function") return;
    pi.registerProvider("muse", {
      api: "openai-completions",
      models: [MUSE_MODEL],
      stream: museStream,
    });
  } catch (err: unknown) {
    console.warn(
      "muse provider: registration failed, provider unavailable:",
      err instanceof Error ? err.message : String(err),
    );
  }
}
