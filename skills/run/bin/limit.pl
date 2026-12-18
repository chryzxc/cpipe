# perl limit.pl [-h|--parallel-heavy] <seconds> <command> [<arguments>]: low priority under a time limit (exit 124).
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
  return undef if $private && ($st[3] != 1 || $st[4] != $> || ($st[2] & 0077));
  return $f;
}

my ($l, $slot, $mode, $queued, $started);
if (@ARGV && ($ARGV[0] eq '-h' || $ARGV[0] eq '--parallel-heavy')) {
  $mode = shift eq '-h' ? 'exclusive' : 'parallel';
  my $lock = $ENV{CPIPE_HEAVY_LOCK} // '/tmp/cpipe-heavy.lock';
  $queued = clock_gettime(CLOCK_MONOTONIC);
  if (exists $ENV{CPIPE_HEAVY_PARALLEL_HELD}) {
    print STDERR "cpipe: cannot start a nested heavy check inside a parallel heavy check\n";
    exit 2;
  }
  if (($ENV{CPIPE_HEAVY_HELD} // '') eq $lock) {
    $mode = 'exclusive';
  } else {
    $l = queue_file($lock, 0) or die "heavy lock: $lock is not an accessible regular file\n";
    # An optional queue private to the primary lock's owner. A missing or unsafe queue falls back to -h.
    my ($gate, @slots);
    my $dir = "$lock.d";
    if (-o $l) {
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
    if ($mode eq 'parallel') {
      # Take a slot before entering admission so readers without a slot do not delay exclusive waiters.
      while (!$slot) {
        for my $f (@slots) {
          if (flock $f, LOCK_EX | LOCK_NB) { $slot = $f; last }
          die "heavy slot lock: $!" unless $!{EWOULDBLOCK} || $!{EAGAIN};
        }
        select undef, undef, undef, 0.1 unless $slot;
      }
    }
    # Exclusive waiters close admission before waiting on existing readers. The primary lock still
    # interlocks with older wrappers, which don't participate in admission and have no fairness guarantee.
    flock $gate, LOCK_EX or die "heavy admission lock: $!" if $gate;
    flock $l, ($mode eq 'parallel' ? LOCK_SH : LOCK_EX) or die "heavy lock: $!";
    close $gate if $gate;
    if ($mode eq 'parallel') {
      $ENV{CPIPE_HEAVY_PARALLEL_HELD} = 1;
      delete $ENV{CPIPE_HEAVY_HELD};  # legacy wrappers must never mistake shared for exclusive
    } else {
      $ENV{CPIPE_HEAVY_HELD} = $lock;
    }
  }
  $started = clock_gettime(CLOCK_MONOTONIC);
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
my $t = shift; my $p = fork // die "fork: $!";
if (!$p) {
  unless ($in_group) {
    setpgrp or die "setpgrp: $!";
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
    for (1 .. $poll) { last if $done = waitpid($p, WNOHANG) > 0; sleep 1 }  # notice the end within a second
    last if $done;
    my (%parent, %cpu, %cmd, %has);
    for (`ps -axo pid=,ppid=,time=,command=`) {
      my ($pid, $pp, $time, $c) = /^\s*(\d+)\s+(\d+)\s+(\S+)\s+(.*)$/ or next;
      my $s = 0; $s = $s * 60 + $_ for split /:/, $time;
      ($parent{$pid}, $cpu{$pid}, $cmd{$pid}) = ($pp, $s, $c); $has{$pp} = 1;
    }
    my $now = time;
    for my $pid (keys %parent) {
      next if $pid == $p || $has{$pid};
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
