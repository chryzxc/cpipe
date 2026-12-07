# Sourced by the check, role and wait launchers. Small logs need no Python startup.
preview() {
  if [ "$(wc -c <"$1")" -le 4096 ]; then
    tail -n 30 "$1"
  else
    python3 "$(dirname "$0")/cpipe.py" preview "$1"
  fi
}
