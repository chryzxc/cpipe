. "$(dirname "$0")/preview.sh" || exit 2
# sh check.sh [-h|--parallel-heavy|--auto-heavy] <seconds> <log> <command> [<arguments>]: run one check under `limit.pl`, its whole
# output and an `exit <code>` line in <log>, then print the log's end. It exits with the check's own status, so no
# pipe (`| tail`, `| grep`) stands between the check and the code that says whether it passed.
heavy=
case "$1" in -h|--parallel-heavy|--auto-heavy) heavy=$1; shift ;; esac
if [ $# -lt 3 ]; then
  echo "usage: check.sh [-h|--parallel-heavy|--auto-heavy] <seconds> <log> <command> [<arguments>]" >&2
  exit 2
fi
seconds=$1 log=$2; shift 2
case $seconds in ''|*[!0-9]*) echo "check.sh: seconds must be a positive whole number" >&2; exit 2 ;; esac
case $seconds in *[1-9]*) ;; *) echo "check.sh: seconds must be greater than zero" >&2; exit 2 ;; esac
# Node's test runner waits forever on a test or hook that never settles, holding every other run's heavy turn: give
# each test a time limit (CPIPE_TEST_TIMEOUT ms, 300000) when the command set none; the timed-out test is reported as
# failed and the rest of the suite still runs. From Node 22, also --test-force-exit: on 23+ a timed-out test's open
# timer otherwise keeps its file, and the whole run, alive. Never on Node 20, where it cuts off the JUnit report.
# limit.pl's hang watchdog covers older Node and other runners.
case "${1##*/} $* " in
  node\ *\ --test\ *)
    node=$1; shift; extra=
    major=$("$node" -p 'process.versions.node.split(".")[0]' 2>/dev/null)
    case $major in ''|*[!0-9]*) major=0 ;; esac
    case " $* " in *" --test-timeout"*) ;; *)
      [ "$major" -ge 20 ] && extra="--test-timeout=${CPIPE_TEST_TIMEOUT:-300000}" ;; esac
    case " $* " in *" --test-force-exit"*) ;; *)
      [ "$major" -ge 22 ] && extra="$extra --test-force-exit" ;; esac
    # shellcheck disable=SC2086 # at most two fixed flags, neither with a space inside
    set -- "$node" $extra "$@" ;;
esac
mkdir -p "$(dirname "$log")" || exit 2
: >"$log" || exit 2
perl "$(dirname "$0")/limit.pl" $heavy "$seconds" "$@" >"$log" 2>&1
status=$?
echo "exit $status" >>"$log" || exit 2
preview "$log"
exit "$status"
