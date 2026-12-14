// Muse provider PRE-FREEZE skeleton (phase 25 spec; protocol UNKNOWN
// pending phase-26 capture/freeze — see PROTOCOL.md). Test-only transport:
// the TransportEvent values replayed here are synthetic interface events
// injected by tests, NOT observed Muse wire shapes — nothing in this file
// claims an endpoint, frame, or event kind matches muse.ai. Pure module —
// zero network imports; sendChat opens no connection.

import type { ChatMessage, MuseTransport, TransportEvent } from "./transport.ts";

/**
 * In-memory MuseTransport for mocked tests. Replays the constructor-injected
 * events in order on every sendChat call, and records the messages of the
 * most recent call in `lastMessages` for assertions.
 */
export class MockTransport implements MuseTransport {
	readonly events: TransportEvent[];
	lastMessages: ChatMessage[] | null = null;

	constructor(events: TransportEvent[] = []) {
		this.events = Array.isArray(events) ? [...events] : [];
	}

	sendChat(messages: ChatMessage[]): AsyncIterable<TransportEvent> {
		this.lastMessages = Array.isArray(messages) ? [...messages] : messages;
		const events = this.events;
		return (async function* (): AsyncIterable<TransportEvent> {
			for (const event of events) {
				yield event;
			}
		})();
	}
}
