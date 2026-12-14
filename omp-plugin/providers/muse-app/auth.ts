// Muse provider — PRE-FREEZE skeleton (phase 25 spec, phase 26 pending).
//
// StoredSession is an opaque, non-secret record of a stored login: it
// carries only a human-readable label and when it was obtained. Session
// material itself never appears in repository code or tests; it lives
// only in Omp auth storage. How a stored session is presented on the
// wire is UNKNOWN until the phase-26 capture freezes the protocol.

export type StoredSession = { label: string; obtainedAt: number };

export const LOGIN_REMEDY: string =
  "Run /login muse to store a Muse session, then retry.";

// Pure validator: returns a fresh StoredSession holding only the
// label and obtainedAt fields, or null for anything else. Extra
// fields on the input are dropped, never carried through.
export function sessionFromStorage(raw: unknown): StoredSession | null {
  if (raw === null || typeof raw !== "object") return null;
  const candidate = raw as Record<string, unknown>;
  const label = candidate.label;
  const obtainedAt = candidate.obtainedAt;
  if (typeof label !== "string" || label.length === 0) return null;
  if (typeof obtainedAt !== "number" || !Number.isFinite(obtainedAt)) {
    return null;
  }
  if (obtainedAt < 0) return null;
  return { label, obtainedAt };
}
