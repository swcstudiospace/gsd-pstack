// Muse provider PRE-FREEZE skeleton (phase 25 spec; protocol UNKNOWN
// pending phase-26 capture/freeze — see PROTOCOL.md). The events handled
// here are synthetic interface events defined by ./transport.ts, NOT
// observed Muse wire shapes: no endpoint, frame, or event kind below is
// claimed to match muse.ai. CHAT-ONLY: this mapper has no app-action or
// app-tool concept at all. Pure module — zero network imports.

import type { ChatMessage, TransportEvent } from "./transport.ts";

/** Plain stream events yielded to the omp host by the provider's stream(). */
export type MappedStreamEvent =
	| { type: "text_delta"; text: string }
	| { type: "done" }
	| { type: "error"; error: { code: string; message: string } };

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === "object" && value !== null;
}

/**
 * Extract text from one message's content: a plain string, or an array of
 * content parts where only text parts contribute (non-text parts are
 * ignored). Returns "" when no text is present.
 */
function textFromContent(content: unknown): string {
	if (typeof content === "string") return content;
	if (!Array.isArray(content)) return "";
	let text = "";
	for (const part of content) {
		if (typeof part === "string") {
			text += part;
			continue;
		}
		if (!isRecord(part)) continue;
		// A part that declares a non-text type is ignored, whatever fields
		// it carries; a text part (or typeless part) contributes its text.
		if ("type" in part && part.type !== "text") continue;
		if (typeof part.text === "string") text += part.text;
	}
	return text;
}

/**
 * Map an omp stream context to plain chat messages ({role, text}).
 * Tolerates a missing or garbage context: anything unusable yields [].
 * Messages without a string role, or with no text content, are skipped.
 */
export function contextToMessages(context: any): ChatMessage[] {
	if (!isRecord(context)) return [];
	const { messages } = context;
	if (!Array.isArray(messages)) return [];
	const result: ChatMessage[] = [];
	for (const message of messages) {
		if (!isRecord(message)) continue;
		if (typeof message.role !== "string" || message.role === "") continue;
		const text =
			textFromContent(message.content) ||
			(typeof message.text === "string" ? message.text : "");
		if (text === "") continue;
		result.push({ role: message.role, text });
	}
	return result;
}

/**
 * Map synthetic transport events to plain stream events, preserving order.
 * An error event's code and message are carried verbatim; a done event
 * yields {type:"done"} and terminates the stream (later events, if any,
 * are not consumed).
 */
export async function* transportEventsToStream(
	events: AsyncIterable<TransportEvent> | Iterable<TransportEvent>,
): AsyncIterable<MappedStreamEvent> {
	for await (const event of events) {
		if (!isRecord(event)) continue;
		switch (event.type) {
			case "text-delta":
				yield {
					type: "text_delta",
					text: typeof event.text === "string" ? event.text : "",
				};
				break;
			case "error":
				yield {
					type: "error",
					error: {
						code: typeof event.code === "string" ? event.code : "",
						message: typeof event.message === "string" ? event.message : "",
					},
				};
				break;
			case "done":
				yield { type: "done" };
				return;
			default:
				break;
		}
	}
}
