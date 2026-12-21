# Heavy check admission

`check.sh` uses `limit.pl` for admission. Checks without a heavy flag do not queue.

## Choosing a queue

1. An explicit `CPIPE_HEAVY_LOCK` selects that exact legacy lock, even in worktree scope. It does not also acquire a worktree lock or wait for worktree pressure checks.
2. On Linux, `CPIPE_QUEUE_SCOPE=worktree` opts in. If the variable is unset, the same opt-in comes from `~/.config/cpipe/queue-scope` containing only `worktree` (surrounding whitespace allowed). An environment value of `global` overrides the file for one invocation. Other values do not opt in.
3. Otherwise, including on other platforms, the default remains `/tmp/cpipe-heavy.lock`. Legacy locks retain exclusive `-h`, two-reader `--parallel-heavy`, and `--auto-heavy` with its existing conservative fallback to exclusive execution.

Worktree scope makes **all three heavy flags exclusive within each physical worktree**. There is no cross-tree slot limit. The key is the nearest enclosing directory with a `.git` file or directory, starting at the physical current working directory; without a marker it is the physical current directory itself. Discovery never invokes Git, so a Git wrapper cannot redirect or recurse into the queue. Start checks inside their target worktree; command arguments such as `git -C` do not change the key.

The lock is `$HOME/.local/share/cpipe-capacity/worktrees/<sha256-of-root-path>.lock` in a user-owned mode `0700` directory. Use the same absolute `HOME` and scope for cooperating checks. Different users, explicit locks and legacy queues do not coordinate with these locks. Nested checks reuse the same exclusive turn. Keep workers in the command's process group; the turn lasts until that group drains.

## Pressure and deadlines

After acquiring the worktree lock and before launching a command, the owner waits for all of:

- Linux `/proc/meminfo` `MemAvailable` at least `CPIPE_HEAVY_MIN_AVAILABLE_MB` (default 3584 MiB).
- `/proc/pressure/{cpu,memory,io}` `some avg10` strictly below 75%, 5%, and 20%, respectively.
- At least `CPIPE_HEAVY_MIN_DISK_MB` (default 4096 MiB) available on the filesystem containing the first nonempty of `CPIPE_SCRATCH_ROOT`, `TMPDIR`, or `/tmp`. The path must already exist. The probe uses GNU `/usr/bin/df` under `/usr/bin/timeout` with at most two seconds or the remaining queue budget per probe.

The floors accept positive whole MiB (one to nine digits, no leading zeros). Invalid floors, missing measurements and high pressure block admission. Samples are retried after up to half a second. These are start checks, not reservations or runtime limits; independent trees can observe the same headroom.

`CPIPE_HEAVY_WAIT_SECONDS` (default 3600, positive whole seconds up to nine digits without leading zeros; invalid values exit 2) supplies one monotonic budget for lock contention and pressure combined. `scope=worktree` identifies the queue; `state=waiting` reports the stage (`primary` or `pressure_*`) initially and about every 30 seconds while blocked. Expiry returns 124 with `state=queue_timeout` and `run_s=0.000` without launching the command. The separate command timeout starts only after admission. A completed command retains its exit code.
