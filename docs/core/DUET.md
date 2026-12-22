# Claude Duet bridges

Claude Duet reaches the toolkit through a connector on the dedicated server. It has
no prompt hooks and no long-lived process, so each link below is a command the
`gsd-poteto` skill runs. All of them find the repos root from their own location
(`POTETO_ROOT` overrides it), so a checkout works on any host.

| Bridge | What it does | Exit codes |
| --- | --- | --- |
| `omp-plugin/scripts/duet-poteto.sh` | headless `/gsd-poteto` in Omp, only when Omp is asked for | 0, 1, 2, 3, 5 |
| `omp-plugin/scripts/duet_ultrathink.py` | Ultrathink planning for a Duet `/gsd-poteto` | 0 planned, 1 failed or degraded, 2 usage, 4 skipped |
| `omp-plugin/scripts/duet_steer.py` | one Substrate live session per Duet task | 0 done, 1 failed, 2 usage, 3 not set up or refused |

## Ultrathink

```
# Duet writes the request to <root>/duet-loop/runs/<project>/args.txt, then:
python3 omp-plugin/scripts/duet_ultrathink.py plan <project>
python3 omp-plugin/scripts/duet_ultrathink.py show <project>
```

The bridge runs `claude-ultrathink/hooks/uplift.ts` with the same hook payload a
hook host sends. Planning runs on the `muse` host by default, with its own state
folder and tracker rows off. The full plan is kept owner-only in
`duet-loop/runs/<project>/ultrathink/plan.md`. A degraded plan is reported as a
failure so fallback text is never mistaken for a plan.

## Live steering

```
python3 omp-plugin/scripts/duet_steer.py open <project> <task>
python3 omp-plugin/scripts/duet_steer.py read <project> <task>    # at each phase boundary
python3 omp-plugin/scripts/duet_steer.py close <project> <task>
python3 omp-plugin/scripts/duet_steer.py status <project>
```

It calls `substrate steer` from the deployed release. The session binding stays in
`~/.local/state/substrate/duet/`, owner-only and outside any repository.

Setup, done once by an operator:

1. The deployed Substrate release must know the `duet` surface and have live
   steering on (`SUBSTRATE_PLANNING_STEERING`).
2. The server issues a token for that surface. Put it in
   `~/.config/substrate/duet.token` with mode 600. The bridge refuses a looser
   file, never prints the token and never falls back to another surface's token.

Until then every call exits 3 and `/gsd-poteto` runs without steering.

Directives are advice from other sessions. They grant no permission.
