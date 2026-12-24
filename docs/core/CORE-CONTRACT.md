# Core contract spine (`core_contract.py`)

Shared contract for the `/gsd-poteto` Core modules (v20 phase 83): the frozen
exit-code taxonomy, outcome and failure-class routing, the structured result
envelope, and the secret-scan harness. Stdlib only; it writes no state.

## Exit codes (`MODULE_EXITS`)

| module | 0 | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|---|
| `preflight` | ok | findings | usage | | | | |
| `skill_chains` | ok | findings | usage | skill_failed | workbook_failed | verification_failed | chain_error |
| `agentic_verify` | ok | findings | usage | blocked | | verification_failed | |
| `issue_sync` | ok | findings | usage | degraded | | | |
| `hitl_queue` | ok | findings | usage | blocked | | | |
| `pr_merge` | ok | findings | usage | | | | |
| `phase_loop` | ok | findings | usage | skill_failed | workbook_failed | verification_failed | chain_error |
| `poteto_flow` | ok | findings | usage | blocked | | verification_failed | |

Codes are additive and never reused for a different class inside one module.
`module_outcome(module, exit_code)` and `module_envelope(module, exit_code, **fields)`
read the table; an unknown module or code raises `ContractError`.

## Outcomes and routes

`OUTCOMES` is the shared envelope vocabulary and `ROUTES` the next step:

| outcome | route |
|---|---|
| `ok` | continue |
| `findings` | escalate |
| `usage` | fix_invocation |
| `blocked` | hitl |
| `degraded` | continue_pending |
| `skill_failed` | escalate |
| `workbook_failed` | escalate |
| `verification_failed` | retry_then_hitl |
| `chain_error` | escalate |

## Failure classes (`FAILURE_CLASSES`)

| failure class | route | detail |
|---|---|---|
| `transient` | `retry` | `max_attempts: 3` (bounded) |
| `deterministic` | `escalate` | `evidence_required: true` |
| `blocked_on_human` | `hitl` | route the question to the HITL queue |
| `config` | `preflight_stop` | stop before any mutation |

`route_for_failure(class)` returns a copy; `OUTCOME_CLASS` maps a non-ok
outcome to its failure class.

## Structured result envelope

One deterministic JSON object on stdout; diagnostics stay on stderr:

```
{"schema_version": 1, "command": "preflight", "outcome": "ok",
 "exit_code": 0, "error_class": null, ...extra fields}
```

Rules (`validate_envelope`):

- `schema_version` is `1`, `command` a non-empty string.
- `exit_code == 0` pairs with `outcome == "ok"` and only with it.
- A non-ok outcome requires `error_class` in `FAILURE_CLASSES` **and** equal to
  `OUTCOME_CLASS[outcome]` (`findings` -> deterministic, `usage` -> config,
  `blocked` -> blocked_on_human, `degraded` -> transient, ...); `ok` requires
  `error_class` null.
- When `command` names a module in `MODULE_EXITS`, `exit_code` must map to
  `outcome` in that module's row (`envelope("preflight", 3, "blocked")` is
  refused).
- Extra fields are allowed; the five envelope keys are reserved and refused
  as extra fields (`envelope()` raises `ContractError`).

## Secret-scan harness

`find_secrets(text, canary=None)` returns hits with `kind`, `offset`, `length`
and a 12-hex `digest` — never the matched value. Patterns: GitHub tokens and
PATs, `sk-` API keys, AWS access keys, Slack tokens, private-key headers and
bearer tokens. A literal `canary` value is matched as kind `canary`.

- `scan_paths(paths, canary=None)` returns finding strings per file (no values).
- `redact(text, canary=None)` masks the canary first, then the patterns; the
  private-key pattern covers the whole BEGIN..END block.
- A canary that is given must be a non-empty string (empty raises
  `ContractError`); `None` disables the canary check.
- The flow reads the canary from the `GSD_CANARY` environment variable and
  scrubs every persisted string before writing.

## CLI

```
python3 omp-plugin/scripts/core_contract.py table
python3 omp-plugin/scripts/core_contract.py envelope --command preflight --exit 0 --outcome ok
python3 omp-plugin/scripts/core_contract.py scan FILE [FILE ...] [--canary VALUE]
python3 omp-plugin/scripts/core_contract.py --self-test
```

Exit codes: 0 ok, 1 scan findings, 2 usage. The `envelope` subcommand exits
with the envelope's own `exit_code`.
