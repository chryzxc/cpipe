# Keep full output in the log. Bound console output even for a single giant line.
preview() {
  tail -c 4096 <"$1" | tail -n 30
}
