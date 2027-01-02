# Phase 103: W6 divergence verification + W7 close-out — SUMMARY

Date: 2027-01-03 (AEDT). Programme: Core Continuum / Rust / Rattle
(Plane GSDPSTACK-42; waves W6 = GSDPSTACK-48, W7 = GSDPSTACK-49).
Seat: USSR Toolkit continuation, on the owner's PR #352 ruling
(2027-01-03 08:05 AEDT).

## W6 — deployed-path divergence matrix (landed)

Done-when: where the deployed path's (record, kernel output, artefact,
forged transition) diverges from what the kernel/runner produced, the
divergence is detected and named in the deployed verification path.
The deployed path is the Python runner + `run_replay.py` in the
canonical Texas checkout (REGISTER-A F-6: no `gsd` binary or service is
deployed). The kernel limb was discharged pre-existing (`rattle/kernel/`
+ `tests/test_kernel_parity.py`).

| Divergence class | Detection point | Verified |
| --- | --- | --- |
| Record tamper (verdict flipped after the fact) | `run_replay.replay` re-derives the run from its seal; divergence named at the terminal seam | self-test ✓ |
| Forged transition (entry edited/forged) | same seam comparison; divergence named at its own seam | self-test ✓ |
| Artefact / manifest (seal missing or malformed) | missing seal is "unanchored, not identical"; malformed manifest refused, not discarded | self-test ✓ |
| Kernel output (Rust/Rattle kernel vs deployed Python machine) | `tests/test_kernel_parity.py` differential, CI "Rattle kernel proofs" | CI green on PR #352 head ✓ |
| Non-terminal run presented as sealed | `seal` refuses (ReplayError) | self-test ✓ |
| Control (no divergence) | untouched sealed run replays identical at every seam; replay deterministic | self-test ✓ |

Evidence: `run_replay.py --self-test` **11/11 checks ok, exit 0** in
the canonical checkout at 7cd739a (W5 continuation seat, 2027-01-03)
and re-run at the post-switch-over head 72bd5bb0 by this seat (log:
`/data/administrator/scratch/rattle-w6-selftest-w6landing-2027-01-03.log`).
No code change was needed: the deployed path already detects and names
every class. Full matrix: programme record `w6/DIVERGENCE-MATRIX.md`.
Registry: #w6 LANDED (ev:ev-88522-7221c2, ev:ev-88523-061462).

## W7 — re-inventory: everything empty or classified

| Item | Classification |
| --- | --- |
| `omp-plugin/scripts/issue_sync.py` (W1 census consumer 31) | **Legacy, no action.** Read-only reader for the retired Linear→Notion mirror; Linear and Notion are retired as trackers of record (Plane is). Its test module is green; it carries no registry binding and no port is owed. |
| Phase 100 PRD: "`fanout-dispatch` stays in Python" (checkbox unchecked) | **Superseded in fact.** The port landed in programme W3 (PR #350, parity-tested incl. `--self-test`), and phase 101 switched it: `gsd-switch.json` records fanout-dispatch `switched: true` (gsd 4.4 ms vs Python 421.4 ms). The PRD text stands as the historical requirement; no code action is owed. |
| Estate finding: `continuum_publish.py` NATS token readability | **Classified for the owning seat (estate decision).** The bridge extracts the token from `/etc/omega-plane-nats/nats-server.conf` (root:omega-nats 640), unreadable by `administrator`; publishes fail after the ledger write lands. Live proofs used a mode-600 operator copy via `CONTINUUM_NATS_TOKEN_FILE`. Durable disposition (group membership or a readable token file) is an estate decision for the main seat — recorded in `w5/CONSUMER-VERIFICATION.md`, not W7 scope. |
| Estate finding: adapter outbox wedge on mirror timeout | **Classified for the owning lane.** The runner's mirror timeout defaults to 10 s; bridge ops that outlive it wedge one outbox entry under `flush_outbox`'s in-order contract (the ledger machine guards every duplicate — no corruption). Recorded fix options for the continuum lane that owns the adapter/runner: raise the runner's default mirror timeout, or partial-flush semantics. See `w5/IDEMPOTENCY.md`. |
| Estate finding: `continuum_bridge.mjs` hard-coded Databend 127.0.0.1:18000 | **Dispositioned.** Repaired inside the W5 PR (env-overridable, default 127.0.0.1:8000). Any other mirror user pinned to the old address is broken the same way — noted for the estate, no open programme item. |
| Twin-tree parity flake `RunnerParity.test_dispatch_claim_refusal_and_release` | **Classified, pre-recorded.** Nondeterministic twin-tree collision recorded on PR #350 and in the phase 102 record; proven OK/FAIL/OK at the same head. It is the recorded basis of the owner's PR #352 merge ruling, not an open defect in any wave's scope. |

No other open items: W1 census gaps G1–G6 were dispositioned inside
W2–W5 (register, conformance, ports, identity gate, switch-over);
REG-18 was dispositioned by the W4 identity gate's pinned test.

## W7 — liveness re-verified in each landed change's deployed home

| Wave | Deployed home | Re-verification (2027-01-03) |
| --- | --- | --- |
| W1 register + census | programme record (`w1/REGISTER-A.md`, `SPIKE-AND-CENSUS-B.md`) | on file; census of 37 consumers consumed by W5's verification |
| W2 cap-5 liveness + conformance | proof record on test PR #340 (closed unmerged by design) | `w2/STEP4-PROOF-2027-01-01.md` on file; registry #w2 landed ev:ev-7125-b440d6 |
| W3 Rust migration | repo `main` (checkout + CI; no deployed binary, F-6) | canonical HEAD == origin/main == 72bd5bb0; 58 modules under `rust/gsd/src/`; parity suites on main |
| W4 identity gate | repo phase 102 record + parity corpus | PR #351 merged 7cd739a; corpus clean on Python 3.12 (267 OK) per the phase 102 record |
| W5 continuum upgrade + switch-over | registry files on `main` + live continuum ledger | PR #352 merged 72bd5bb0 on the owner's recorded-basis ruling (review 2/5 as achieved, findings fixed); `gsd-switch.json` binds all 37 entry points (fanout-dispatch switched, above); idempotency proof PASS against the live ledger (graph `w5-core-idem-20270102T183501Z`); consumer verification 37/37 |
| W6 divergence matrix | deployed Python runner in the canonical checkout | self-test 11/11 at 72bd5bb0 (this record) |

Canonical reconcile at close-out: Texas `~/src/repos/gsd-pstack`
HEAD == origin/main == 72bd5bb0; remaining dirt is the pre-existing
other-lane set (submodule pointers `gsd-core`/`plugins`, untracked
`.planning/config.json`, `.pytest_cache/`, `.qwen/`, `wave*.py`
scratch scripts) — untouched by this programme.

## Landing surfaces

Registry #w7 + parent land on this record and the merged write-back;
Plane GSDPSTACK-49 and parent GSDPSTACK-42 → Done; tracked W7
(goal_b000dc4381e6) and parent (goal_239f7923e84f) close last.
