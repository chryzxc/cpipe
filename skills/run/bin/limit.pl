# perl limit.pl [-h|--parallel-heavy|--auto-heavy] <seconds> <command> [<arguments>]: low priority under a time limit (exit 124).
# Low priority is nice 10, plus on macOS the utility QoS clamp (nice alone does not keep it off the fast cores);
# every process the command starts inherits both.
# -h: an exclusive heavy job. --parallel-heavy: share the heavy queue with at most one other opted-in job.
# A heavy job's limit starts once its turn comes. A hung process must not hold its slot for the whole limit: a
# process the command started that has no children of its own and uses no CPU for CPIPE_HANG_SECONDS (600; 0 turns
# this off) is stopped and named in the output. The command itself carries on, so a test runner records that one
# file as failed and finishes the rest.
# Nested heavy jobs may reuse an exclusive turn only. Heavy jobs must stay in their process group.
use Fcntl qw(:flock O_APPEND O_CREAT O_NOFOLLOW O_NONBLOCK O_WRONLY);
use POSIX qw(:sys_wait_h setpgid);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC);

sub queue_file {
  my ($path, $private) = @_;
  sysopen my $f, $path, O_CREAT | O_NOFOLLOW | O_NONBLOCK | O_WRONLY | ($private ? 0 : O_APPEND),
    ($private ? 0600 : 0666) or return undef;
  my @st = stat $f;
  return undef unless @st && -f _;
  # Aliased lock files can make a wrapper block on a lock it already holds.
  return undef if $private && ($st[3] != 1 || $st[4] != $>);
  # Migrate old umask-created primaries in the private directory without splitting a live lock.
  if ($private eq 'worktree' && (($st[2] & 07777) == 0644 || ($st[2] & 07777) == 0664)) {
    chmod 0600, $f or return undef;
  } elsif ($private && ($st[2] & 0077)) { return undef }
  return $f;
}

# Legacy auto falls back to exclusive; worktree admission waits for headroom.
sub resource_blocker {
  my ($local, $remaining) = @_;
  my $floor = $ENV{CPIPE_HEAVY_MIN_AVAILABLE_MB} // ($local ? 3584 : '');
  return 'memory_floor' unless $floor =~ /\A[1-9][0-9]{0,8}\z/;
  open my $mem, '<', '/proc/meminfo' or return 'meminfo';
  my ($kb) = map { /^MemAvailable:\s+(\d+)\s+kB\s*$/ } <$mem>;
  return 'meminfo' unless defined $kb;
  return 'memory' if $kb < $floor * 1024;
  my %threshold = $local ? (cpu => 75, memory => 5, io => 20) : (cpu => 20, memory => 1, io => 1);
  for my $resource (qw(cpu memory io)) {
    open my $psi, '<', "/proc/pressure/$resource" or return 'psi';
    my $line = <$psi> // '';
    return 'psi' unless $line =~ /^some avg10=(\d+(?:\.\d+)?)\s/;
    return ($local ? $resource : "pressure_$resource") if $1 >= $threshold{$resource};
  }
  return undef unless $local;
  my $scratch = $ENV{CPIPE_SCRATCH_ROOT} || $ENV{TMPDIR} || '/tmp';
  my $disk = $ENV{CPIPE_HEAVY_MIN_DISK_MB} // 4096;
  return 'disk_floor' unless $disk =~ /\A[1-9][0-9]{0,8}\z/;
  # Bound even a stalled filesystem probe. No shell, no mount-name parsing.
  local $ENV{LC_ALL} = 'C';
  my $seconds = sprintf '%.6f', $remaining < 2 ? $remaining : 2;
  return 'disk' if $seconds == 0;
  open my $df, '-|', '/usr/bin/timeout', '-s', 'KILL', $seconds,
    '/usr/bin/df', '-k', '--output=avail', '--', $scratch or return 'disk';
  my ($header, $available) = <$df>;
  return 'disk' unless close($df) && defined($available) && $available =~ /^\s*(\d+)\s*$/ && $1 >= $disk * 1024;
  return undef;
}

sub worktree_scope {
  return 0 if $^O ne 'linux' || exists $ENV{CPIPE_HEAVY_LOCK};
  return $ENV{CPIPE_QUEUE_SCOPE} eq 'worktree' if exists $ENV{CPIPE_QUEUE_SCOPE};
  return 0 unless $ENV{HOME};
  my $path = "$ENV{HOME}/.config/cpipe/queue-scope";
  return 0 unless -f $path;
  open my $config, '<', $path or die "queue scope: $!\n";
  local $/;
  return (<$config> // '') =~ /\A\s*worktree\s*\z/;
}

sub worktree_lock {
  require Cwd;
  require Digest::SHA;
  require File::Path;
  require File::Basename;
  # Git may itself be a queue wrapper. Both linked trees and ordinary checkouts have a .git marker.
  my $cwd = Cwd::getcwd() // die "missing working directory\n";
  my $root = $cwd;
  while (!-d "$root/.git" && !-f "$root/.git") {
    my $parent = File::Basename::dirname($root);
    if ($parent eq $root) { $root = $cwd; last }
    $root = $parent;
  }
  die "worktree queue needs an absolute HOME\n" unless $ENV{HOME} =~ m{^/};
  my $dir = "$ENV{HOME}/.local/share/cpipe-capacity/worktrees";
  File::Path::make_path($dir, {mode => 0700});
  my @st = lstat $dir;
  die "unsafe worktree queue\n" unless @st && -d _ && $st[4] == $> && ($st[2] & 07777) == 0700;
  return "$dir/" . Digest::SHA::sha256_hex($root) . '.lock';
}

my ($l, $slot, $mode, $queued, $started);
my $auto = @ARGV && $ARGV[0] eq '--auto-heavy';
if (@ARGV && ($auto || $ARGV[0] eq '-h' || $ARGV[0] eq '--parallel-heavy')) {
  $mode = shift eq '-h' ? 'exclusive' : 'parallel';
  my $local = worktree_scope();
  my $lock = $local ? worktree_lock() : ($ENV{CPIPE_HEAVY_LOCK} // '/tmp/cpipe-heavy.lock');
  if ($local) {
    $mode = 'exclusive';
    warn "cpipe: scope=worktree\n";
  }
  $queued = clock_gettime(CLOCK_MONOTONIC);
  if (exists $ENV{CPIPE_HEAVY_PARALLEL_HELD}) {
    print STDERR "cpipe: cannot start a nested heavy check inside a parallel heavy check\n";
    exit 2;
  }
  if (exists $ENV{CPIPE_HEAVY_HELD}) {
    if ($ENV{CPIPE_HEAVY_HELD} ne $lock) {
      print STDERR "cpipe: cannot start a nested heavy check under a different heavy lock\n";
      exit 2;
    }
    $mode = 'exclusive';
  } else {
    $l = queue_file($lock, $local ? 'worktree' : 0) or die "heavy lock: $lock is not an accessible regular file\n";
    # An optional queue private to the primary lock's owner. A missing or unsafe queue falls back to -h.
    my ($gate, @slots);
    my $dir = "$lock.d";
    if (!$local && -o $l) {
      mkdir $dir, 0700;
      my @st = lstat $dir;
      if (@st && -d _ && ($st[2] & 07777) == 0700 && $st[4] == $>) {
        $gate = queue_file("$dir/admission", 1);
        @slots = map { queue_file("$dir/slot-$_", 1) } (1, 2) if $mode eq 'parallel';
      }
    }
    if ($mode eq 'parallel' && (!$gate || grep { !defined $_ } @slots)) {
      warn "cpipe: shared heavy queue unavailable; running exclusively\n";
      $mode = 'exclusive';
    }
    my $budget = $ENV{CPIPE_HEAVY_WAIT_SECONDS} // 3600;
    unless ($budget =~ /\A[1-9][0-9]{0,8}\z/) {
      warn "cpipe: CPIPE_HEAVY_WAIT_SECONDS must be a positive whole number (up to nine digits)\n";
      exit 2;
    }
    # One monotonic deadline across all stages. Never release admission while waiting on readers.
    my $acquire = sub {
      my ($stage, $kind, @files) = @_;
      my $next = 0;
      while (1) {
        my $elapsed = clock_gettime(CLOCK_MONOTONIC) - $queued;
        if ($elapsed >= $budget) {
          printf STDERR "cpipe: heavy state=queue_timeout stage=%s mode=%s wait_s=%.3f run_s=0.000\n",
            $stage, $mode, $elapsed;
          exit 124;
        }
        if (!@files) {
          my $why = resource_blocker(1, $budget - $elapsed);
          $elapsed = clock_gettime(CLOCK_MONOTONIC) - $queued;
          $stage = "pressure_$why" if $why;
          next if $elapsed >= $budget;
          return unless $why;
        }
        for my $f (@files) {
          return $f if flock $f, $kind | LOCK_NB;
          die "heavy $stage lock: $!" unless $!{EWOULDBLOCK} || $!{EAGAIN};
        }
        if ($elapsed >= $next) {
          printf STDERR "cpipe: heavy state=waiting stage=%s mode=%s elapsed_s=%.3f limit_s=%d\n",
            $stage, $mode, $elapsed, $budget;
          $next = $elapsed + 30;
        }
        my $delay = @files ? 0.1 : 0.5;
        select undef, undef, undef, ($budget - $elapsed < $delay ? $budget - $elapsed : $delay);
      }
    };
    # Readers without a slot must not delay exclusive waiters. Older wrappers use only the primary lock.
    $slot = $acquire->('slot', LOCK_EX, @slots) if $mode eq 'parallel';
    $acquire->('admission', LOCK_EX, $gate) if $gate;
    $acquire->('primary', $mode eq 'parallel' ? LOCK_SH : LOCK_EX, $l);
    # Sample after waiting, not before. Never upgrade in place: retain admission while
    # dropping our reader and draining existing readers on the same legacy lock.
    if ($auto && $mode eq 'parallel' && (my $why = resource_blocker())) {
      warn "cpipe: auto heavy running exclusively reason=$why\n";
      flock $l, LOCK_UN or die "heavy unlock: $!";
      $mode = 'exclusive';
      $acquire->('primary', LOCK_EX, $l);
    }
    $acquire->('pressure') if $local;
    close $gate if $gate;
    if ($mode eq 'parallel') {
      $ENV{CPIPE_HEAVY_PARALLEL_HELD} = 1;
      delete $ENV{CPIPE_HEAVY_HELD};  # legacy wrappers must never mistake shared for exclusive
    } else {
      $ENV{CPIPE_HEAVY_HELD} = $lock;
    }
  }
  $started = clock_gettime(CLOCK_MONOTONIC);
  printf STDERR "cpipe: heavy state=running mode=%s wait_s=%.3f\n", $mode, $started - $queued;
}
sub report_heavy {
  return unless $mode;
  printf STDERR "cpipe: heavy mode=%s wait_s=%.3f run_s=%.3f\n", $mode,
    $started - $queued, clock_gettime(CLOCK_MONOTONIC) - $started;
}
my $group = getpgrp();
my $owner = $ENV{CPIPE_HEAVY_GROUP_OWNER} // '';
my $in_group = $owner =~ /^([1-9][0-9]*):([1-9][0-9]*)$/ && $2 == $group;
my $owner_pid = $in_group ? $1 : 0;
my $t = shift;
my $scratch;
if ($ENV{CPIPE_SCRATCH_VAR} || $ENV{CPIPE_DISPOSABLE_SCRATCH}
    || ($ARGV[0] =~ m{^(?:/usr/bin/|/bin/)?env$} && grep { /^CPIPE_(?:DISPOSABLE_SCRATCH|SCRATCH_VAR)=/ } @ARGV)) {
  require FindBin;
  $scratch = "$FindBin::Bin/scratch.py";
  unshift @ARGV, 'python3', '-I', $scratch;
}
my $p = fork // die "fork: $!";
if (!$p) {
  unless ($in_group) {
    # The parent may win between fork and setup. Accept only our own group on failure.
    getpgrp() == $$ || setpgid(0, 0) || getpgrp() == $$ or die "setpgid: $!";
    $ENV{CPIPE_HEAVY_GROUP_OWNER} = getppid() . ":$$" if $mode;
  }
  setpriority 0, 0, 10;
  my @q = -x "/usr/sbin/taskpolicy" ? ("/usr/sbin/taskpolicy", "-c", "utility") : (); exec @q, @ARGV or exit 127
}
sub group_busy {
  return 0 unless kill 0, -$p;
  # Ignore zombies, which cannot consume capacity and may not be reaped promptly in containers.
  my @processes = `ps -axo pgid=,stat=`;
  return $? != 0 || grep { /^\s*\Q$p\E\s+[^Z\s]/ } @processes;
}
if ($in_group) {
  # Nested cancellation belongs to the owner, which can stop every worker before releasing the turn.
  $SIG{ALRM} = $SIG{TERM} = $SIG{INT} = sub { kill 'TERM', $owner_pid; report_heavy(); exit 124 };
} else {
  setpgid($p, $p);  # Either parent or child can establish the group first.
  $SIG{ALRM} = $SIG{TERM} = $SIG{INT} = sub {
    alarm 0;
    $SIG{ALRM} = $SIG{TERM} = $SIG{INT} = 'IGNORE';
    kill 'TERM', -$p; sleep 5; kill 'KILL', -$p;
    # SIGKILL ends the group's work; don't make timeout completion depend on ps or zombie reaping.
    waitpid $p, WNOHANG;
    report_heavy(); exit 124;
  };
}
alarm $t;
my $hang = $ENV{CPIPE_HANG_SECONDS} // 600;
if ($mode && $hang =~ /^\d+$/ && $hang > 0) {
  my $poll = $hang < 60 ? 1 : 30; my %idle;  # pid => [cpu seconds, unchanged since]
  my $done;
  while (!$done) {
    # Do not charge short checks a full second of idle slot time (or race a one-second alarm).
    for (1 .. $poll * 20) {
      last if $done = waitpid($p, WNOHANG) > 0;
      select undef, undef, undef, 0.05;
    }
    last if $done;
    my (%parent, %cpu, %cmd, %has);
    for (`ps -axo pid=,ppid=,time=,command=`) {
      my ($pid, $pp, $time, $c) = /^\s*(\d+)\s+(\d+)\s+(\S+)\s+(.*)$/ or next;
      my $s = 0; $s = $s * 60 + $_ for split /:/, $time;
      ($parent{$pid}, $cpu{$pid}, $cmd{$pid}) = ($pp, $s, $c); $has{$pp} = 1;
    }
    # With no configured root scratch.py execs the command in place. Only
    # skip an extra level while the wrapper itself is still supervising it.
    my $wrapped = $scratch && ($cmd{$p} // '') =~ m{^(?:/\S*/)?python3 -I \Q$scratch\E };
    my $now = time;
    for my $pid (keys %parent) {
      next if $pid == $p || $has{$pid};
      next if $wrapped && $parent{$pid} == $p;
      my $up = $parent{$pid}; $up = $parent{$up} while $up > 1 && $up != $p && exists $parent{$up};
      next unless $up == $p;  # not started by this command
      my $was = $idle{$pid};
      if (!$was || $was->[0] != $cpu{$pid}) { $idle{$pid} = [$cpu{$pid}, $now]; next }
      next if $now - $was->[1] < $hang;
      print STDERR "limit.pl: stopped hung process $pid after ${hang}s without CPU: $cmd{$pid}\n";
      kill 'TERM', $pid; delete $idle{$pid};
    }
    delete @idle{grep { !exists $parent{$_} } keys %idle};
  }
} else { waitpid $p, 0 }
my $status = $?;
if ($mode && !$in_group) {
  # A command can exit before a worker in its group. Keep the turn while any such worker can still run.
  while (group_busy()) { select undef, undef, undef, 0.1 }
}
alarm 0;
report_heavy();
exit($status >> 8 or $status & 127);
