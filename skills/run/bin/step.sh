. "$(dirname "$0")/preview.sh" || exit 2
# sh step.sh <run dir> <worktree> <role> <round> <run budget> <limit> <who> [--resume <id>] [--reasoning <effort>]
# Runs one role session from <run dir>/brief-<role>-<round>.md behind header.md (`cpipe.py brief`) under the time limit,
# its output in logs/<role>-<round>.txt, then prints the reply without tool panes and the session id, whether
# that session compacted (`cpipe.py compacted`) and the run's round counts (`cpipe.py rounds`). A launch past a round
# cap (`cpipe.py cap`) exits 3 with the reason and starts no session.
# <who>: hermes -p <profile> chat, or the output of `cpipe.py chat`.
# --resume last resumes this run's newest <role> session of that profile; a given id is checked first
# (`cpipe.py session`), so a mistyped one is refused before it costs a round.
# A refused launch writes its reason to logs/.refused-<role>-<round>, so wait.sh reports it instead of waiting for a
# log that never comes.
mark=
note_refusal() { [ -n "$mark" ] && mkdir -p "${mark%/*}" 2>/dev/null && printf '%s\n' "$1" >"$mark"; }
refuse() {  # <exit code> <reason>: no session starts and no round is recorded
  echo "step.sh: $2" >&2; note_refusal "$2"; exit "$1"
}
usage() {  # a malformed launch fails here, before any session starts or log is written, and costs no model turn
  echo "step.sh: $1" >&2
  echo "usage: step.sh <run dir> <worktree> <role> <round> <run budget> <limit> <who> [--resume <id>|last] [--reasoning <effort>]" >&2
  note_refusal "$1"
  exit 2
}
[ $# -ge 7 ] || usage "needs at least 7 arguments, got $#"
r=$1 w=$2 role=$3 n=$4 budget=$5 limit=$6; shift 6
[ -d "$r" ] || usage "run dir not found: $r"
[ -d "$w" ] || usage "worktree not found: $w"
case $role in ''|*[!a-zA-Z0-9_-]*) usage "role must be a file-safe name: $role" ;; esac
for number in "$n" "$budget" "$limit"; do
  case $number in ''|*[!0-9]*) usage "round, run budget and limit are positive whole numbers, got: $number" ;; esac
  case $number in *[1-9]*) ;; *) usage "round, run budget and limit must be greater than zero" ;; esac
done
case $n in 0*) usage "round must not have a leading zero: $n" ;; esac
profile=default
home=${HERMES_HOME%/}
case "$home" in */profiles/*) profile=${home##*/} ;; esac
prof= own=$profile tier=
[ "$1" = hermes ] && shift
case $1 in
  -p|--profile)
    [ $# -ge 2 ] || usage "$1 needs a value"
    case $2 in ''|-*) usage "$1 needs a profile name" ;; esac
    prof=$2 profile=$2; shift 2 ;;
esac
[ "$1" = chat ] && shift
resume=new again= run="--run-budget $budget"
validate_options() {
  while [ $# -gt 0 ]; do
    case $1 in -m|--model|--provider|--resume|--reasoning|--service-tier) ;; *) usage "unexpected option: $1" ;; esac
    [ $# -ge 2 ] || usage "$1 needs a value"
    case $2 in ''|-*) usage "$1 needs a value" ;; esac
    if [ "$1" = --resume ]; then
      [ -z "$again" ] && [ "$2" != new ] || usage 'expected one existing session id or last'
      resume=$2 again=--resume run=
    fi
    shift 2
  done
}
validate_options "$@"
mark="$r/logs/.refused-$role-$n"  # a malformed call writes nothing; wait.sh's grace period catches it
# --service-tier (this chat's speed, `cpipe.py chat <profile>`) goes to Hermes as HERMES_SERVICE_TIER, which a Hermes
# without the option ignores, so the step still runs there at its profile's own speed
for arg in "$@"; do
  shift
  if [ "$arg" = --service-tier ]; then tier=next; elif [ "$tier" = next ]; then tier=$arg; else set -- "$@" "$arg"; fi
done
if [ -n "$prof" ]; then set -- -p "$prof" chat "$@"; else set -- chat "$@"; fi
# A resumed session keeps the run budget it started with and refuses the flag, so only a new one gets it
if [ -n "$again" ]; then  # resolve `last` and check a given id before anything is recorded
  found=$(python3 "$(dirname "$0")/cpipe.py" session "$r" "$role" "$profile" "$resume" 2>&1) ||
    refuse 2 "resume refused before a session started: $found"
  resume=$found
fi
if [ -n "$again" ] || [ -e "$r/inherit.json" ]; then
  previous=
  for arg in "$@"; do
    shift
    # Gateway resumes inherit model/provider. Creation overrides can reject the
    # launch before the reviewer receives its query, even on the same profile.
    case $previous in
      --resume) set -- "$@" "$found" ;;
      -m|--model|--provider) ;;
      *) case $arg in -m|--model|--provider) ;; *) set -- "$@" "$arg" ;; esac ;;
    esac
    previous=$arg
  done
fi
# Enforce the run binding even when a role was passed as a bare profile.
# Resumes keep their creation policy, so verify it rather than adding launch flags.
if [ -e "$r/inherit.json" ]; then
  binding=$(python3 "$(dirname "$0")/cpipe.py" inherit "$r" "$profile" "$resume" 2>&1) || refuse 2 "$binding"
  model=${binding%% *} rest=${binding#* }
  provider=${rest%% *} tier=${rest#* }
  [ "$tier" != - ] || tier=
  if [ -z "$again" ]; then
    set -- "$@" -m "$model" --provider "$provider"
  fi
fi
case $role in build) turns=150 ;; plan) turns=120 ;; *) turns=60 ;; esac
log="$r/logs/$role-$n.txt" q="$r/logs/query-$role-$n.md"; mkdir -p "$r/logs" || exit 2
# Serialize admission, not the sessions. The shell retains the locked descriptor until
# both the scope and the query are visible; a crash releases it without a stale lock.
pending=
case $role in review|security)
  exec 9>>"$r/logs/.$role.lock"
  python3 -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX)' || exit 2
  pending="$r/logs/.pending-$role-$n"
  [ ! -e "$q" ] && [ ! -e "$log" ] || mark=
  ;;
esac
# The round caps hold over the whole run (`cpipe.py cap`): past one, the launch is refused before a session starts
why=$(python3 "$(dirname "$0")/cpipe.py" cap "$r" "$role" "$w"); capped=$?
[ "$capped" -eq 0 ] || refuse "$capped" "$why"
mark_this=$mark mark=  # a round already launched is not refused: its own launch still writes its log
[ ! -e "$log" ] && [ ! -e "$q" ] || usage "round already recorded: $role-$n; reconcile the existing launch"
mark=$mark_this
candidate=$(mktemp "$r/logs/.query-$role-$n.XXXXXX") || exit 2
trap 'rm -f "$candidate" "$candidate.why"' 0
CPIPE_BRIEF_PROFILE="$profile" CPIPE_BRIEF_RESUME="$resume" python3 "$(dirname "$0")/cpipe.py" brief "$r" "$w" "$role" "$n" ${again} >"$candidate" 2>"$candidate.why" ||
  refuse 2 "brief refused: $(cat "$candidate.why")"
gap=${CPIPE_REVIEW_GAP:-} delta=${CPIPE_REVIEW_DELTA:-}; unset CPIPE_REVIEW_GAP CPIPE_REVIEW_DELTA
[ -z "$delta" ] || { [ -n "$pending" ] && [ -z "$gap" ]; } || refuse 2 'delta requires review or security without a gap'
head=$(git -C "$w" rev-parse HEAD 2>/dev/null)
snapshot() {
  python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); from cpipe import review_digest; print(review_digest(*sys.argv[2:]))' "$(dirname "$0")" "$w" "$head"
}
digest=
if [ -n "$pending" ]; then
  python3 "$(dirname "$0")/review_convergence.py" "$r" "$w" "$role" "$gap" "$candidate" >>"$candidate" 2>"$candidate.why" ||
    refuse 2 "review guidance: $(cat "$candidate.why")"
  if [ -n "$delta" ]; then
    python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); from cpipe import delta_prompt; print(delta_prompt(*sys.argv[2:]))' \
      "$(dirname "$0")" "$r" "$w" "$role" "$delta" "$head" >>"$candidate" 2>"$candidate.why" ||
      refuse 2 "review delta: $(cat "$candidate.why")"
  elif [ -n "$head" ] && [ -z "$gap" ]; then
    digest=$(snapshot) || exit 2
    if [ -n "$digest" ]; then
      printf '\nInclude the full tracked worktree patch against %s in this review.\ncpipe_review_patch: %s\n' "$head" "$digest" >>"$candidate" || exit 2
    fi
  fi
  printf '%s\n%s\n' "$head" "$gap" >"$pending" || exit 2
fi
mark=
ln "$candidate" "$q" || usage "round already recorded or unavailable: $role-$n; reconcile the existing launch"
mark=$mark_this
rm -f "$candidate" "$candidate.why" "$mark"
if [ -n "$pending" ]; then exec 9>&-; fi
HERMES_SERVICE_TIER=${tier:-$HERMES_SERVICE_TIER} CPIPE_RUN="$r" CPIPE_STEP="$role" perl "$(dirname "$0")/limit.pl" "$limit" hermes "$@" -Q \
  --query-file "$q" --in "$w" $run --max-turns "$turns" >"$log" 2>&1
status=$?
if [ -n "$digest" ] && [ "$digest" = "$(snapshot)" ]; then
  printf '\ncpipe_review_patch: %s\n' "$digest" >>"$log" || exit 2
fi
printf 'cpipe_profile: %s\n' "$profile" >>"$log"
printf 'cpipe_resume: %s\n' "$resume" >>"$log"
[ -n "$delta" ] && printf 'cpipe_delta: %s\n' "$delta" >>"$log"
[ -n "$gap" ] && printf 'cpipe_gap: %s\n' "$gap" >>"$log"
[ -n "$head" ] && printf 'cpipe_head: %s\n' "$head" >>"$log"
echo "exit $status" >>"$log" || exit 2
[ -z "$pending" ] || rm -f "$pending"
preview "$log"
if [ -n "$pending" ] && [ "$status" -eq 0 ]; then
  python3 "$(dirname "$0")/review_convergence.py" --ids "$log"
fi
python3 "$(dirname "$0")/cpipe.py" compacted "$profile" "$log"
python3 "$(dirname "$0")/cpipe.py" rounds "$r"
diagnostic=$?
[ "$status" -ne 0 ] && exit "$status"
exit "$diagnostic"
