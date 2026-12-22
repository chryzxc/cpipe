. "$(dirname "$0")/preview.sh" || exit 2
# sh wait.sh <run dir> <seconds> <log>...
# Waits in the foreground until every role step (`step.sh`) or check (`check.sh`) started in the background has written its exit line to
# its log, then prints each log's end and the run's round counts (`cpipe.py rounds`), as `step.sh` does. After
# <seconds> it returns with `still running: <log>` instead, before Hermes' cap on one tool call cuts it off
# (lane.md): a lane spends one call per <seconds>, where the process tool's wait is cut at the
# terminal timeout of the user's config.
# A step that never started returns at once with `not started: <log>: <reason>` and exit 4: step.sh refused it
# (logs/.refused-<role>-<round>), or after CPIPE_WAIT_GRACE seconds (60) no launch of it is recorded at all.
usage() { echo "wait.sh: $1" >&2; echo "usage: wait.sh <run dir> <seconds> <log>..." >&2; exit 2; }
[ $# -ge 3 ] || usage "needs a run dir, a number of seconds and at least one log, got $# arguments"
[ -d "$1" ] || usage "run dir not found: $1"
case $2 in ''|*[!0-9]*) usage "seconds is a whole number, got: $2" ;; esac
r=$1 begun=$(date +%s); end=$((begun + $2)); shift 2
grace=${CPIPE_WAIT_GRACE:-60}
for log in "$@"; do
  name=$(basename "$log" .txt) dir=$(dirname "$log")
  until tail -n 1 "$log" 2>/dev/null | grep -Eq '^exit [0-9]+'; do
    if [ ! -e "$log" ]; then  # never started: waiting would only repeat `still running` until someone notices
      [ -e "$dir/.refused-$name" ] && { echo "not started: $log: $(cat "$dir/.refused-$name")"; exit 4; }
      [ ! -e "$dir/query-$name.md" ] && [ "$(date +%s)" -ge $((begun + grace)) ] &&
        { echo "not started: $log: no launch of it is recorded; read step.sh's output and launch it again"; exit 4; }
    fi
    [ "$(date +%s)" -ge "$end" ] && { echo "still running: $log"; exit 3; }
    sleep 5
  done
done
for log in "$@"; do echo "== $log"; preview "$log"; done
python3 "$(dirname "$0")/cpipe.py" rounds "$r"
