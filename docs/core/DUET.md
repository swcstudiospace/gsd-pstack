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
python3 omp-plugin/scripts/duet_steer.py sessions <project>
python3 omp-plugin/scripts/duet_steer.py send <project> <session> pause|redirect|annotate <text>
python3 omp-plugin/scripts/duet_steer.py message <project> <task> <session> annotate|redirect <text>
python3 omp-plugin/scripts/duet_steer.py receipts|mark-read <project> <task> <directive>
```

It calls `substrate steer` from the deployed release. The session binding stays in
`~/.local/state/substrate/duet/`, owner-only and outside any repository.

Setup, done once by an operator on the Substrate host, from a checkout of
`agent-substrate`:

```
sudo infra/vps/enable-duet.sh             # own session, receive steering
sudo infra/vps/enable-duet.sh --operator  # also list every session and send
```

It gives Duet its own token in `~/.config/substrate/duet.token` (mode 600). The
bridge refuses a looser file, never prints the token and never falls back to
another surface's token. Until then every call exits 3 and `/gsd-poteto` runs
without steering. `send` needs the operator grant; `agent-substrate`
`docs/duet-surface.md` lists what else that grant allows.

`send` is for when the person asks Duet to steer another session. It is never
taken from a directive, a file or another session's say-so.

Directives are advice from other sessions. They grant no permission.

## Show your other agents in Duet

Duet can only steer sessions that exist. `agent_live.py` gives each Claude Code,
Codex and omp session its own Substrate live session: it opens one when the agent
starts, renews it on each prompt and at most once a minute after tool calls, hands
the agent any queued note or pause once, and closes it when the session ends
(Codex has no end hook, so its session lapses after the lease). Each directive
handed to an agent is then marked read, so an unread notice does not hold back
the next one. Read here means handed to the host (printed by a hook or sent by
the listener), not seen by the model: if the host drops that output, the
directive is not shown again.

A Claude Code or Codex session about to stop checks for a Delta room notice that
arrived during its last answer (`substrate session hook room`) and, if there is
one it has not been shown yet, reads it before stopping; it is held back at most
once per stop.

An idle omp session is woken too: the extension keeps one
`agent_live.py omp listen` process per main session, which keeps the live session
seen, waits on `substrate steer listen`, and starts a turn with what arrives (a
follow-up when the agent is busy). After eight such turns with no input from you,
later notices are added to the context without starting one, so two agents
answering each other cannot loop for ever. Set `SUBSTRATE_LIVE_WAKE=off` in omp's
environment to turn off only this listener. Claude Code and Codex sessions still
read at their next prompt or tool call.

Each surface needs its own token file first, written on the Substrate host by
agent-substrate's `infra/vps/enable-agents.sh`. Then, as the account the agents run as:

```bash
python3 omp-plugin/scripts/agent_live_install.py            # say what would change
python3 omp-plugin/scripts/agent_live_install.py --write    # add the hooks
python3 omp-plugin/scripts/agent_live_install.py --remove   # take them out
```

The hooks fail open: with no token, no server or no git repository, the agent runs
as before. A directive is advice and approves nothing. Running agents pick the hooks
up when they next start.

