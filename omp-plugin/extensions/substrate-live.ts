/**
 * substrate-live: show this omp session to Duet as a Substrate live session, and hand the agent any
 * steering queued for it. Installed by omp-plugin/scripts/agent_live_install.py, which fills in the
 * script path. The work is done by agent_live.py; this file only maps omp's events to it.
 *
 * While the main session is alive one `agent_live.py omp listen` child waits for steering, so a
 * directive queued for an idle session starts a turn. SUBSTRATE_LIVE_WAKE=off turns only that off.
 * After MAX_UNATTENDED_WAKES such turns with no input from the user, further steering is added to the
 * context without starting one, so two listening agents answering each other cannot loop for ever.
 *
 * Fail-open: a missing script, token or server leaves the session as it was; a failure agent_live.py
 * reports is shown once per session.
 */
import { type ChildProcess, spawn } from "node:child_process";

// Kept structural so the file type-checks and loads without omp's own packages.
interface LiveContext {
	cwd?: string;
	sessionManager?: { getSessionId?(): unknown };
	ui?: { notify?(message: string, type?: "warning"): void };
	mode?: string;
	agent?: { kind?: string };
}
type Content = { type: "text"; text: string };
interface LiveApi {
	on(event: string, handler: (event: any, ctx: LiveContext) => unknown): void;
	sendMessage(
		message: { customType: string; content: string; display: boolean },
		options: { triggerTurn: boolean; deliverAs: "followUp" | "nextTurn" },
	): void;
}

const SCRIPT = "__AGENT_LIVE_SCRIPT__";
const TOOL_INTERVAL_MS = 60_000;
const TIMEOUT_MS = 20_000;
const REASON_LIMIT = 200;
const RELISTEN_MS = 1_000;
const BACKOFF_BASE_MS = 5_000;
const BACKOFF_MAX_MS = 300_000;
// A listener that lasted this long was working: its end does not add to the backoff.
const HEALTHY_MS = 60_000;
const MAX_UNATTENDED_WAKES = 8;
const warned = new Set<string>();

function warnOnce(sessionId: string, stderr: string, ctx: LiveContext): void {
	const reason = /^agent_live: (.+)$/m.exec(stderr)?.[1];
	if (!reason || warned.has(sessionId)) return;
	warned.add(sessionId);
	try {
		ctx.ui?.notify?.(`live steering off: ${reason.slice(0, REASON_LIMIT)}`, "warning");
	} catch {
		// A warning must never break the turn.
	}
}

function sessionOf(ctx: LiveContext): string | undefined {
	try {
		const id = ctx.sessionManager?.getSessionId?.();
		return typeof id === "string" && id !== "" ? id : undefined;
	} catch {
		return undefined;
	}
}

/** Start agent_live.py for one event; `done` gets its trimmed stdout and its stderr, once. */
function start(
	event: "start" | "turn" | "tool" | "listen" | "end",
	session: string,
	cwd: string,
	done: (out: string, err: string) => void,
): ChildProcess {
	let out = "";
	let err = "";
	let finished = false;
	const finish = (): void => {
		if (finished) return;
		finished = true;
		done(out.trim(), err);
	};
	const child = spawn("python3", [SCRIPT, "omp", event, "--format", "text"], {
		stdio: ["pipe", "pipe", "pipe"],
		// The listener runs until it has something to say or the session ends.
		timeout: event === "listen" ? undefined : TIMEOUT_MS,
	});
	child.on("error", finish);
	child.on("close", finish);
	// Decoded as streams, so a character split across chunks stays whole.
	child.stdout?.setEncoding("utf8");
	child.stderr?.setEncoding("utf8");
	child.stdout?.on("data", (chunk) => {
		out += String(chunk);
	});
	child.stderr?.on("data", (chunk) => {
		if (err.length < 4_000) err += String(chunk);
	});
	child.stdin?.on("error", () => {});
	child.stdin?.end(JSON.stringify({ session_id: session, cwd }));
	return child;
}

function run(event: "start" | "turn" | "tool" | "end", ctx: LiveContext): Promise<string> {
	const session = sessionOf(ctx);
	if (!session) return Promise.resolve("");
	return new Promise((resolve) => {
		start(event, session, ctx.cwd ?? process.cwd(), (out, err) => {
			warnOnce(session, err, ctx);
			resolve(out);
		});
	});
}

/** Keep one listener on the context's session until the returned function is called. */
function listen(pi: LiveApi, ctx: LiveContext, wake: () => boolean): (() => void) | undefined {
	// Subagents and one-shot runs have nobody idle to wake.
	if (process.env.SUBSTRATE_LIVE_WAKE === "off" || ctx.agent?.kind === "sub") return undefined;
	if (ctx.mode === "print" || ctx.mode === "json") return undefined;
	const session = sessionOf(ctx);
	if (!session) return undefined;
	const cwd = ctx.cwd ?? process.cwd();
	let child: ChildProcess | undefined;
	let timer: ReturnType<typeof setTimeout> | undefined;
	let stopped = false;
	let failures = 0;
	const next = (): void => {
		const began = Date.now();
		child = start("listen", session, cwd, (out, err) => {
			if (stopped) return;
			let delay = RELISTEN_MS;
			// This runs outside omp's handler dispatch, where a throw ends the whole session.
			try {
				warnOnce(session, err, ctx);
				if (out) {
					const triggerTurn = wake();
					pi.sendMessage(
						{ customType: "substrate-steering", content: out, display: true },
						{ triggerTurn, deliverAs: triggerTurn ? "followUp" : "nextTurn" },
					);
				}
			} catch {
				// Fail-open: the session goes on, and so does listening.
			}
			if (out || Date.now() - began >= HEALTHY_MS) failures = 0;
			if (!out) delay = Math.min(BACKOFF_BASE_MS * 2 ** failures++, BACKOFF_MAX_MS);
			timer = setTimeout(next, delay);
			timer.unref?.();
		});
		// Waiting must never be what keeps omp from exiting.
		child.unref?.();
		for (const stream of [child.stdout, child.stderr]) (stream as { unref?(): void } | null)?.unref?.();
	};
	next();
	return () => {
		stopped = true;
		clearTimeout(timer);
		child?.kill();
	};
}

export default function substrateLive(pi: LiveApi): void {
	let lastTool = 0;
	let unattendedWakes = 0;
	let stopListening: (() => void) | undefined;
	const relisten = (ctx: LiveContext): void => {
		stopListening?.();
		stopListening = listen(pi, ctx, () => unattendedWakes++ < MAX_UNATTENDED_WAKES);
	};
	// Only a person's own submissions emit `input`, never a sendMessage wake.
	pi.on("input", () => {
		unattendedWakes = 0;
	});
	pi.on("session_start", (_event, ctx) => {
		void run("start", ctx);
		relisten(ctx);
	});
	// The process moved to another session: listen for that one.
	pi.on("session_switch", (_event, ctx) => relisten(ctx));
	pi.on("session_branch", (_event, ctx) => relisten(ctx));
	pi.on("before_agent_start", async (_event, ctx) => {
		const text = await run("turn", ctx);
		if (!text) return undefined;
		return { message: { customType: "substrate-steering", content: text, display: true } };
	});
	pi.on("tool_result", async (event: { content?: Content[] }, ctx) => {
		if (Date.now() - lastTool < TOOL_INTERVAL_MS) return undefined;
		lastTool = Date.now();
		const text = await run("tool", ctx);
		if (!text) return undefined;
		return { content: [...(event.content ?? []), { type: "text", text }] };
	});
	pi.on("session_shutdown", async (_event, ctx) => {
		// Stopped first, so it cannot reopen the session being closed.
		stopListening?.();
		stopListening = undefined;
		await run("end", ctx);
		// A closed session warns no further; its id need not be kept.
		const id = ctx.sessionManager?.getSessionId?.();
		if (typeof id === "string") warned.delete(id);
	});
}
