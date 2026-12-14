// Muse provider — PRE-FREEZE skeleton (phase 25 spec, phase 26 pending).
//
// The Muse wire protocol is UNKNOWN: no capture has landed yet, so no
// wire shape is claimed by this file. The types below are the frozen
// internal seam between the provider and any future live transport.
// Live transport does not exist here: UnavailableTransport reports
// unavailable and opens no connection of any kind.

export type ChatMessage = { role: string; text: string };

export type TransportEvent =
  | { type: "text-delta"; text: string }
  | { type: "done" }
  | { type: "error"; code: string; message: string };

export interface MuseTransport {
  sendChat(messages: ChatMessage[]): AsyncIterable<TransportEvent>;
}

// False until the phase-26 capture freezes the protocol. While false,
// every chat request must report unavailable and open nothing.
export const PROTOCOL_FROZEN: boolean = false;

export function unavailableMessage(): string {
  return (
    "Muse provider unavailable: no Muse wire protocol has been captured " +
    "yet (phase-26 freeze pending). Run /login muse to store a session " +
    "for use once the protocol is frozen."
  );
}

export class UnavailableTransport implements MuseTransport {
  async *sendChat(_messages: ChatMessage[]): AsyncIterable<TransportEvent> {
    yield {
      type: "error",
      code: "unavailable",
      message: unavailableMessage(),
    };
  }
}
