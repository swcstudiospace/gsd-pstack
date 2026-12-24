/**
 * substrate-live: show this omp session to Duet as a Substrate live session, and hand the agent any
 * steering queued for it. Installed by omp-plugin/scripts/agent_live_install.py, which fills in the
 * script path. The work is done by agent_live.py; this file only maps omp's events to it.
 *
 * Fail-open: a missing script, token or server leaves the session exactly as it was.
 */
import { spawn } from "node:child_process";

// Kept structural so the file type-checks and loads without omp's own packages.
interface LiveContext {
	cwd?: string;
	sessionManager?: { getSessionId?(): unknown };
}
type Content = { type: "text"; text: string };
interface LiveApi {
	on(event: string, handler: (event: any, ctx: LiveContext) => unknown): void;
}

const SCRIPT = "__AGENT_LIVE_SCRIPT__";
const TOOL_INTERVAL_MS = 60_000;
const TIMEOUT_MS = 20_000;

function run(event: "start" | "turn" | "tool" | "end", ctx: LiveContext): Promise<string> {
	let sessionId: unknown;
	try {
		sessionId = ctx.sessionManager?.getSessionId?.();
	} catch {
		return Promise.resolve("");
	}
	if (typeof sessionId !== "string" || sessionId === "") return Promise.resolve("");
	return new Promise((resolve) => {
		let out = "";
		const child = spawn("python3", [SCRIPT, "omp", event, "--format", "text"], {
			stdio: ["pipe", "pipe", "ignore"],
			timeout: TIMEOUT_MS,
		});
		child.on("error", () => resolve(""));
		child.stdout.on("data", (chunk) => {
			out += String(chunk);
		});
		child.on("close", () => resolve(out.trim()));
		child.stdin.on("error", () => {});
		child.stdin.end(JSON.stringify({ session_id: sessionId, cwd: ctx.cwd ?? process.cwd() }));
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
	});
}
