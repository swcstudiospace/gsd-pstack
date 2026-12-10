# PROJECT — gsd-poteto

Goal: Give GSD a poteto autonomous-runner mode that plans once, then executes
whole milestones unattended — picking a playbook per phase type, dispatching wave
units to background workers, and integrating Linear + Notion tracking with HITL
checkpoints and quality gates through to landing.

Non-goals: forking or modifying gsd-core or plugins contents; building a second
tracker system alongside Linear/Notion; general-purpose agent orchestration beyond
the poteto playbook scope.
