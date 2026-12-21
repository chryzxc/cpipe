# Disposable test data

Run `python3 -I scratch.py COMMAND [ARG ...]` from the limiter child, after
setting the process group and priority. Pass the original argument vector,
not a shell string. With neither variable set, the wrapper execs the command.

```sh
CPIPE_SCRATCH_VAR=FIXTURE_SCRATCH python3 -I scratch.py env -u UNUSED FIXTURE_SCRATCH="$root" ./check
CPIPE_DISPOSABLE_SCRATCH="$root" python3 -I scratch.py ./check
```

Use `CPIPE_SCRATCH_VAR` to select an uppercase fixture variable ending in `_SCRATCH`.
Each nonempty value names a **parent**, never a deletion target. The command
gets a fresh private subdirectory in the corresponding variable. Generic
opt-in also sets `TMPDIR` to its subdirectory. A plain `TMPDIR` is not an
opt-in. A leading `env` with `-i`, `-u NAME` and assignments applies before
allocation. Other env options pass through unmanaged. Don't put assignments
inside a shell string. Use real paths, not symlinks. Parents must be owned by
the user or root, with sticky protection if group/world writable.

For Mongo fixtures, create a new `--dbpath` under the **received** scratch
path. Keep the helper in the job, request shutdown in test teardown even on
failure, and wait for it. Never share the directory with an independent
service. The wrapper doesn't start or kill services or trust PID files.
On Linux it adopts orphaned descendants, including detached helpers, and
allows one second after command exit for them to finish. Only after the
kernel confirms no children remain does it prune private data, on either
success or failure. A surviving helper, unavailable tracking (including
non-Linux), or interrupted wrapper can leave scratch behind. No later run
sweeps it. Nested mounts and replaced scratch directories are not traversed.

Keep reports and durable logs outside disposable data. Entries named `log`
or `logs`, containing `.log`, or ending in `.out` or `.err` are retained
(case insensitive), along with their containing directories. Other private
contents are disposable. Output and command exit status pass through;
scratch setup failure returns 125, launch failure 126, missing command 127.