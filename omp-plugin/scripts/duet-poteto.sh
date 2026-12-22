#!/usr/bin/env bash
# Duet bridge for /gsd-poteto. Claude Duet drives it through the Duet connector:
# `run` inside start_job, the other subcommands through run_command.
#
#   duet-poteto.sh run <project>                 run /skill:gsd-poteto headless in omp, with
#                                                the arguments in <runs>/<project>/args.txt
#   duet-poteto.sh status <project>              flow state, open HITL questions, newest log
#   duet-poteto.sh answer <project> <key> <opt>  answer a parked HITL question
#   duet-poteto.sh log <project> [lines]         tail of the newest run log
#
# POTETO_READONLY=1 makes `run` read-only: omp gets only its read, grep and glob tools
# (no edits, shell, git or PRs), loads no MCP or extensions and saves no session. Use it
# for status and plan-only asks.
#
# <project> is a folder directly under POTETO_ROOT (default: the folder that holds this checkout). Free text
# only travels through args.txt, which Duet writes with write_file, so it never passes
# through a shell. Run logs go to POTETO_RUNS_DIR (default <root>/duet-loop/runs).
# POTETO_MAX_TIME caps a run (default 12h).
#
# Exit codes: 2 usage, otherwise omp's own (Core: 0 done, 1 findings, 3 HITL pending,
# 5 verification failed).
set -euo pipefail

CORE=$(cd -- "$(dirname -- "$(readlink -f -- "$0")")" && pwd)
# scripts -> omp-plugin -> gsd-pstack -> repos root, so a checkout works on any host.
ROOT=${POTETO_ROOT:-$(cd -- "$CORE/../../.." && pwd)}
RUNS=${POTETO_RUNS_DIR:-$ROOT/duet-loop/runs}
MAX_TIME=${POTETO_MAX_TIME:-12h}
READONLY_TOOLS=read,grep,glob

usage() {
	sed -n '4,9p' "$0" | sed 's/^# \{0,1\}//' >&2
	exit 2
}

die() {
	echo "duet-poteto: $*" >&2
	exit 2
}

project_dir() {
	local name=${1:-}
	[[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || die "bad project name: ${name:-<empty>}"
	[[ -d $ROOT/$name ]] || die "no folder $ROOT/$name"
	printf '%s\n' "$ROOT/$name"
}

run() {
	local project=$1 dir runs args="" log code label=""
	local -a mode=()
	dir=$(project_dir "$project")
	runs=$RUNS/$project
	mkdir -p "$runs"
	[[ -f $runs/args.txt ]] && args=$(tr '\n' ' ' <"$runs/args.txt")
	if [[ ${POTETO_READONLY:-0} == 1 ]]; then
		mode=(--no-tools "--tools=$READONLY_TOOLS" --no-session)
		label=", read-only"
	fi
	log=$runs/$(date -u +%Y%m%dT%H%M%SZ).log
	ln -sfn "$log" "$runs/latest.log"
	echo "== /gsd-poteto ${args}(project $project, started $(date -u +%FT%TZ), max time $MAX_TIME$label)" >"$log"
	set +e
	omp "${mode[@]}" -p --no-title --cwd "$dir" --max-time "$MAX_TIME" "/skill:gsd-poteto ${args}" 2>&1 | tee -a "$log"
	code=${PIPESTATUS[0]}
	set -e
	echo "== exit $code at $(date -u +%FT%TZ)" | tee -a "$log"
	return "$code"
}

status() {
	local project=$1 dir latest
	dir=$(project_dir "$project")
	latest=$RUNS/$project/latest.log
	echo "== flow"
	python3 "$CORE/poteto_flow.py" status --root "$dir" || true
	echo "== pending HITL questions"
	python3 "$CORE/hitl_queue.py" list --root "$dir" --status open || true
	echo "== running"
	pgrep -af -- "--cwd $dir .*skill:gsd-poteto" || echo "no /gsd-poteto run in progress for $project"
	if [[ -e $latest ]]; then
		echo "== newest log ($(readlink -f "$latest"))"
		tail -n 25 "$latest"
	fi
}

cmd=${1:-}
[[ -n $cmd ]] || usage
shift
case $cmd in
run)
	[[ $# -eq 1 ]] || usage
	run "$1"
	;;
status)
	[[ $# -eq 1 ]] || usage
	status "$1"
	;;
answer)
	[[ $# -eq 3 ]] || usage
	dir=$(project_dir "$1")
	python3 "$CORE/hitl_queue.py" answer --root "$dir" --key "$2" --option "$3"
	;;
log)
	[[ $# -ge 1 && $# -le 2 ]] || usage
	project_dir "$1" >/dev/null
	lines=${2:-80}
	[[ $lines =~ ^[0-9]+$ ]] || die "bad line count: $lines"
	[[ -e $RUNS/$1/latest.log ]] || die "no run log for $1 yet"
	tail -n "$lines" "$RUNS/$1/latest.log"
	;;
*) usage ;;
esac
