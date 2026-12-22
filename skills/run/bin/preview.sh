# Sourced by the check, role and wait launchers. Small check logs need no Python startup.
preview() {
  # Even a short role log may contain enough tool panes to bury a finding.
  case ${1##*/} in
    build-*|plan-*|qa-*|review-*|security-*|explore-*|design-*)
      python3 "$(dirname "$0")/cpipe.py" preview "$1"; return ;;
  esac
  if [ "$(wc -c <"$1")" -le 4096 ]; then
    tail -n 30 "$1"
  else
    python3 "$(dirname "$0")/cpipe.py" preview "$1"
  fi
}
