/**
 * substrate-live: show this omp session to Duet as a Substrate live session, and hand the agent any
 * steering queued for it. Installed by omp-plugin/scripts/agent_live_install.py, which fills in the
 * script path. The work is done by agent_live.py; this file only maps omp's events to it.
 *
 * Fail-open: a missing script, token or server leaves the session as it was; a failure agent_live.py
 * reports is shown once per session.
 */
import { spawn } from "node:child_process";

// Kept structural so the file type-checks and loads without omp's own packages.
interface LiveContext {
	cwd?: string;
	sessionManager?: { getSessionId?(): unknown };
	ui?: { notify?(message: string, type?: "warning"): void };
}
type Content = { type: "text"; text: string };
interface LiveApi {
	on(event: string, handler: (event: any, ctx: LiveContext) => unknown): void;
}

const SCRIPT = "__AGENT_LIVE_SCRIPT__";
const TOOL_INTERVAL_MS = 60_000;
const TIMEOUT_MS = 20_000;
const REASON_LIMIT = 200;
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

function run(event: "start" | "turn" | "tool" | "end", ctx: LiveContext): Promise<string> {
	let sessionId: unknown;
	try {
		sessionId = ctx.sessionManager?.getSessionId?.();
	} catch {
		return Promise.resolve("");
	}
	if (typeof sessionId !== "string" || sessionId === "") return Promise.resolve("");
	// The callbacks below lose the narrowing of a `let`.
	const session = sessionId;
	return new Promise((resolve) => {
		let out = "";
		let err = "";
		const child = spawn("python3", [SCRIPT, "omp", event, "--format", "text"], {
			stdio: ["pipe", "pipe", "pipe"],
			timeout: TIMEOUT_MS,
		});
		child.on("error", () => resolve(""));
		// Decoded as streams, so a character split across chunks stays whole.
		child.stdout.setEncoding("utf8");
		child.stderr.setEncoding("utf8");
		child.stdout.on("data", (chunk) => {
			out += String(chunk);
		});
		child.stderr.on("data", (chunk) => {
			if (err.length < 4_000) err += String(chunk);
		});
		child.on("close", () => {
			warnOnce(session, err, ctx);
			resolve(out.trim());
		});
		child.stdin.on("error", () => {});
		child.stdin.end(JSON.stringify({ session_id: session, cwd: ctx.cwd ?? process.cwd() }));
	});
}

export default function substrateLive(pi: LiveApi): void {
	let lastTool = 0;
	pi.on("session_start", (_event, ctx) => {
		void run("start", ctx);
	});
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
		await run("end", ctx);
		// A closed session warns no further; its id need not be kept.
		const id = ctx.sessionManager?.getSessionId?.();
		if (typeof id === "string") warned.delete(id);
	});
}
