# Phase 14: Plugin crossovers — CONTEXT

Milestone: v4 GSD-Core/Cursor crossover expansion (phases 12-15).

Seven enhancements crossing over first-party Cursor plugins absent or
partial in the registry (`.planning/audit/v4-candidates-plugins.md`):
`cursor-sdk-scan` (`cursor_sdk_scan.py`, E-P1), `harness-drift`
(`harness_drift.py`, E-P2), `cli-agent-lint` (E-P3),
`teamkit-gate-check` (E-P4, cursor-team-kit), `pstack-recall-packet`
(`memory_bridge.py --capsule`, E-P5), `advisor-consult`
(`advisor_packet.py`, E-P6), and the `plugin-schema-check` leg on
`plugin-review` (`plugin_schema_check.py`, E-P11). Plugins are
read-only input surfaces — never edited or copied. Python stdlib-only;
one unittest file per new script; registry rows by the integrator lane.
