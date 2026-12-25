<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"01fa4181d96b2620234b4078d1023cd09cc0893fead7647d300355967d34036d","sourceSha":"6329e345e6720db06d79b17cb9eea5e389f5ff7e","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements the `/gsd-poteto` orchestration, PR-merge policy, and read-only reporting checks under `omp-plugin/scripts/`.

## Interface

`omp-plugin/scripts/poteto_explain.py` exports `explain()`, `validate_name()`, `validate_phase()`, `validate_prompt()`, `workbook_decision()`, `lifecycle_decision()`, `dumps()`, `build_parser()`, `main()`, and `self_test()`; its CLI takes `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, and positional prompt tokens. `omp-plugin/scripts/poteto_flow.py` exports `run()`, `status()`, `report_worker()`, `discover_phases()`, `load_state()`, `save_state()`, `phase_key()`, and `sync_items()`, with CLI subcommands `status`, `run`, and `report`. `omp-plugin/scripts/pr_merge.py` exports `branch_name()`, `evaluate()`, `validate_bypass()`, `bypass_applies()`, `render_pr_body()`, `load_state()`, `save_state()`, `ensure_pr()`, `merge_pr()`, `recover_protection()`, `clear_intent()`, and `open_intents()`, with CLI subcommands `branch`, `evaluate`, and `body`. `omp-plugin/scripts/pr_tidy_check.py` exports `check_pr()`, `validate_pr()`, `is_generated()`, `is_test()`, and `is_source()`. `omp-plugin/scripts/preflight.py` exports `check_root()`, `parse_roadmap_phases()`, and `validate_env_names()`. `omp-plugin/scripts/progress_report.py` exports `compute_report()`, `parse_roadmap()`, `parse_state_phase_headings()`, and `parse_state_blocker_bullets()`.

## Contracts

`poteto_explain.py` always sets `would_write` to `[]` and `would_persist` to `False`, disables bytecode writing, validates tools against `^[a-z0-9][a-z0-9_-]{0,40}$` plus registry membership, validates phases against `^[0-9]{1,3}(\.[0-9]{1,3})?$`, rejects NUL, empty, or over-4000-character prompts, and returns exit 0, 1 for parked or inconsistent results, 2 for usage errors, or 3 for specified lifecycle degradation. `poteto_flow.py` requires schema-version-1 flow state, derives phase status through the phase graph overlay in `_overlay()`, holds `.gsd/_flow/run.lock` non-blockingly during runs, stops after preflight failure, requires verification evidence before completion, and uses exits 0, 1, 2, 3, and 5. `pr_merge.py` blocks merges for invalid head SHAs, conflicts, open HITL items, missing or non-green required checks on the exact head SHA, and invalid Muse records; a bypass must name only `Ultrathink Muse Review` and scope `branch:<​head_ref>`. `pr_tidy_check.py` separates blockers from warnings, rejects malformed fixtures including boolean or negative line counts, and exits 1 only when blockers exist. `preflight.py` returns findings for roadmap, state, registry, credentials, `gh` resolution, and optional clean-worktree checks. `progress_report.py` treats missing planning files, blocker bullets, orphan phase directories, missing completed-phase directories, and stale roadmap entries as blockers.

## Connections

`poteto_explain.py` dynamically loads `runner.py` beside it, then uses `runner.dispatch(..., dry_run=True)`, `runner.tool_registry`, `runner.suite_route`, and optionally `lifecycle_next.py` through its `observe` and `select` functions. `poteto_flow.py` dynamically loads `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, several `substrate_*.py` modules, and imports `fsio` for locking and atomic writes. `preflight.py` dynamically loads `skill_chains.py` and invokes `git status` only for its worktree check. `pr_merge.py` imports `fsio` for its protection lock and receives PR clients and branch-protection guards as injected arguments. `pr_tidy_check.py` and `progress_report.py` operate on supplied JSON or files without invoking the other shown modules.

## Review notes

Check exit-code remapping in `poteto_flow.py::_flow_exit()` and `poteto_explain.py::explain()`, especially parked, degraded, verification, and lock-busy cases. Check that decimal phase conversion in `lifecycle_decision()`, graph-derived status in `_node_status()`, secret scrubbing before truncation in `_pr_question()` and `_block_phase()`, and protection-intent recovery in `pr_merge.py` remain consistent with state writes. Check bypass scope, exact-head check matching, deterministic branch and PR-body generation, sorted JSON output, and case-insensitive path classification in `pr_tidy_check.py`. Check roadmap parsing differences among `poteto_flow.py`, `preflight.py`, and `progress_report.py`, because each uses a different phase pattern.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
