# Claude Duet bridges

Claude Duet reaches the toolkit through a connector on the dedicated server. It has
no prompt hooks and no long-lived process, so each link below is a command the
`gsd-poteto` skill runs. All of them find the repos root from their own location
(`POTETO_ROOT` overrides it), so a checkout works on any host.

| Bridge | What it does | Exit codes |
| --- | --- | --- |
| `omp-plugin/scripts/duet-poteto.sh` | headless `/gsd-poteto` in Omp, only when Omp is asked for | 0, 1, 2, 3, 5 |
| `omp-plugin/scripts/duet_ultrathink.py` | Ultrathink planning for a Duet `/gsd-poteto` | 0 planned, 1 failed, degraded or not finished in time, 2 usage, 4 skipped |
| `omp-plugin/scripts/duet_steer.py` | one Substrate live session per Duet task | 0 done, 1 failed, 2 usage, 3 not set up or refused |

## Ultrathink

```
# Duet writes the request to <root>/duet-loop/runs/<project>/args.txt, then:
python3 omp-plugin/scripts/duet_ultrathink.py plan <project>
python3 omp-plugin/scripts/duet_ultrathink.py show <project>
```

`plan` starts `claude-ultrathink/bin/ultrathink-duet`, prints `run: <run id>` and
waits for the plan. The runner works in the background and stores every model
answer, so nothing is lost when the bridge or the connector is killed. Give the
same `plan` command again and it picks the run up: it waits for a live run, resumes
a held one (once per call) and collects a plan that finished in the meantime, for up
to a day. A plan that was already printed is not reused.

- After `ULTRATHINK_MAX_TIME` seconds (default 900) the bridge stops waiting with
  exit 1 and says that the run goes on. Nothing is stopped.
- `claude-ultrathink/bin/ultrathink-duet status|cancel|answers <run id>` works on the
  printed id. Runs live in the runner's own folder, `~/.local/state/ultrathink-duet`,
  unless `ULTRATHINK_DUET_STATE` names another one.
- The runner refuses a checkout that is not a clean `main`. The bridge passes the
  refusal on with exit 1. `ULTRATHINK_DUET_ALLOW_OFF_MAIN=1` plans from it anyway.
- Planning runs on the `muse` host by default (`ULTRATHINK_DUET_HOST`), with the
  planner settings saved for that host. The runner never creates tracker rows.

Each plan is kept owner-only as
`duet-loop/runs/<project>/ultrathink/plan-<run id>.md`, so parallel runs do not
overwrite each other. `plan.md` beside it is the latest one, which `show` prints. Old
plans are not removed. A degraded plan is reported as a failure so fallback text is
never mistaken for a plan.

A checkout without the runner is planned through its prompt hook,
`hooks/uplift.ts`, with the payload a hook host sends. That route has its own state
folder (`~/.config/ultrathink-duet`), starts over every time and is stopped after
`ULTRATHINK_MAX_TIME`.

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

