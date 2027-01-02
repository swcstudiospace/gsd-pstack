//! `gsd <subcommand> [arguments]`: picks the ported subcommand and exits with its code.

use std::ffi::OsString;
use std::os::unix::ffi::OsStrExt;
use std::process::ExitCode;

use gsd::ai_spec_check;
use gsd::args;
use gsd::bench_claim_check;
use gsd::blast_radius_scan;
use gsd::capture_queue;
use gsd::cli_agent_lint;
use gsd::codebase_inventory;
use gsd::cursor_brief;
use gsd::cursor_sdk_scan;
use gsd::dispatch_events;
use gsd::docs_ingest_inventory;
use gsd::fanout_dispatch;
use gsd::graphify_lite;
use gsd::handoff_packet;
use gsd::harness_drift;
use gsd::lifecycle_next;
use gsd::marketplace_inventory;
use gsd::merge_conflict_scan;
use gsd::milestone_close_check;
use gsd::new_plugin_pr_check;
use gsd::nyquist_gap_audit;
use gsd::orchestrate_plan_check;
use gsd::plan_import_check;
use gsd::planning_health;
use gsd::planning_stats;
use gsd::poteto_explain;
use gsd::pr_tidy_check;
use gsd::progress_report;
use gsd::pstack_docs_check;
use gsd::ralph_milestone;
use gsd::review_gate;
use gsd::runner;
use gsd::skill_chains;
use gsd::sync_ledger;
use gsd::thread_store;
use gsd::verification_map_check;
use gsd::work_digest;
use gsd::workbook_select;
use gsd::workbook_sync;
use gsd::workflow_forensics;
use gsd::workflow_stack;

const HELP: &str = "usage: gsd <subcommand> [arguments]

subcommands:
  ai-spec-check           which sections and claims of an AI-SPEC.md hold up
  bench-claim-check       benchmark claims that name no evidence
  blast-radius-scan       what transitively references the changed paths
  capture-queue           an append-only queue of notes, backlog items and seeds
  cli-agent-lint          what a CLI's help text is missing for an agent
  codebase-inventory      files, sizes and links below a directory
  cursor-brief            a hand-off brief for Cursor from one phase PLAN
  cursor-sdk-scan         known @cursor/sdk mistakes in TypeScript and JavaScript
  dispatch-events         the versioned event log of a fan-out dispatch run
  fanout-dispatch         fan one assignment out to recorded subcommand runs
  docs-ingest-inventory   documents, their headings and broken links
  graphify-lite           a deterministic import graph over a Python tree
  handoff-packet          goal, work done and left, decisions and blockers of .planning/
  harness-drift           inventory drift between plugins/pstack and its harness mirror
  lifecycle-next          which lifecycle step of .planning/ comes next
  marketplace-inventory   a plugins tree checked against its marketplace manifest
  merge-conflict-scan     unmerged paths and conflict markers in a working tree
  review-gate             the review-evidence checklist of a pull request, scored out of 5
  runner                  resolve a tool, record its run, and gate its lifecycle
  skill-chains            declarative skill cross-reference chains for subcommands
  work-digest             commits by day and by file, from a file or git log
  workflow-stack          workflow stacks: check, plan and breaker state
  milestone-close-check   whether every phase of the milestone has a summary
  new-plugin-pr-check     whether a pull request adds one new third-party plugin
  nyquist-gap-audit       the requirement ids of a phase and the evidence for each
  orchestrate-plan-check  the stdin, stdout and exit codes each adapter advertises
  plan-import-check       how an imported plan differs from the locked decisions
  planning-health         where the parts of .planning/ disagree
  planning-stats          counts of the phases, plans and requirements of .planning/
  poteto-explain          what /gsd-poteto would select for a prompt, and why
  pr-tidy-check           what would make one pull request hard to review
  progress-report         done, under way, next and blocked phases of .planning/
  ralph-milestone         the next work unit of a bounded milestone loop
  pstack-docs-check       whether the pstack docs agree with the pstack tree
  sync-ledger             what the tracker-sync ledger holds and what applying items would do
  thread-store            which thread records are sound, and what is wrong with the rest
  verification-map-check  the trigger, evidence rule and done check of each skill
  workbook-select         the suite entry that a task text routes to
  workbook-sync           record a phase's workbook in its CONTEXT.md
  workflow-forensics      anomalies in .planning/ and in an events file";

fn main() -> ExitCode {
    let given: Vec<OsString> = std::env::args_os().skip(1).collect();
    let arguments: Vec<&[u8]> = given.iter().map(|argument| argument.as_bytes()).collect();
    match arguments.split_first() {
        Some((&b"bench-claim-check", rest)) => bench_claim_check::run(rest),
        Some((&b"blast-radius-scan", rest)) => blast_radius_scan::run(rest),
        Some((&b"capture-queue", rest)) => capture_queue::run(rest),
        Some((&b"cli-agent-lint", rest)) => cli_agent_lint::run(rest),
        Some((&b"codebase-inventory", rest)) => codebase_inventory::run(rest),
        Some((&b"cursor-sdk-scan", rest)) => cursor_sdk_scan::run(rest),
        Some((&b"dispatch-events", rest)) => dispatch_events::run(rest),
        Some((&b"fanout-dispatch", rest)) => fanout_dispatch::run(rest),
        Some((&b"docs-ingest-inventory", rest)) => docs_ingest_inventory::run(rest),
        Some((&b"graphify-lite", rest)) => graphify_lite::run(rest),
        Some((&b"handoff-packet", rest)) => handoff_packet::run(rest),
        Some((&b"harness-drift", rest)) => harness_drift::run(rest),
        Some((&b"marketplace-inventory", rest)) => marketplace_inventory::run(rest),
        Some((&b"merge-conflict-scan", rest)) => merge_conflict_scan::run(rest),
        Some((&b"work-digest", rest)) => work_digest::run(rest),
        Some((&b"workflow-stack", rest)) => workflow_stack::run(rest),
        Some((&b"milestone-close-check", rest)) => milestone_close_check::run(rest),
        Some((&b"new-plugin-pr-check", rest)) => new_plugin_pr_check::run(rest),
        Some((&b"nyquist-gap-audit", rest)) => nyquist_gap_audit::run(rest),
        Some((&b"orchestrate-plan-check", rest)) => orchestrate_plan_check::run(rest),
        Some((&b"planning-stats", rest)) => planning_stats::run(rest),
        Some((&b"poteto-explain", rest)) => poteto_explain::run(rest),
        Some((&b"ai-spec-check", rest)) => ai_spec_check::run(rest),
        Some((&b"plan-import-check", rest)) => plan_import_check::run(rest),
        Some((&b"planning-health", rest)) => planning_health::run(rest),
        Some((&b"pr-tidy-check", rest)) => pr_tidy_check::run(rest),
        Some((&b"lifecycle-next", rest)) => lifecycle_next::run(rest),
        Some((&b"cursor-brief", rest)) => cursor_brief::run(rest),
        Some((&b"progress-report", rest)) => progress_report::run(rest),
        Some((&b"review-gate", rest)) => review_gate::run(rest),
        Some((&b"runner", rest)) => runner::run(rest),
        Some((&b"skill-chains", rest)) => skill_chains::run(rest),
        Some((&b"ralph-milestone", rest)) => ralph_milestone::run(rest),
        Some((&b"pstack-docs-check", rest)) => pstack_docs_check::run(rest),
        Some((&b"sync-ledger", rest)) => sync_ledger::run(rest),
        Some((&b"thread-store", rest)) => thread_store::run(rest),
        Some((&b"verification-map-check", rest)) => verification_map_check::run(rest),
        Some((&b"workbook-select", rest)) => workbook_select::run(rest),
        Some((&b"workbook-sync", rest)) => workbook_sync::run(rest),
        Some((&b"workflow-forensics", rest)) => workflow_forensics::run(rest),
        Some((&b"-h" | &b"--help", _)) => args::help(HELP),
        Some((&other, _)) => args::usage_error("gsd", "unknown subcommand", other),
        None => {
            args::warn(HELP);
            ExitCode::from(args::USAGE)
        }
    }
}
