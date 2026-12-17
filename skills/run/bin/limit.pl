# perl limit.pl [-h] <seconds> <command> [<arguments>]: run a command at low priority under a time limit (exit 124).
# Low priority is nice 10, plus on macOS the utility QoS clamp (nice alone does not keep it off the fast cores);
# every process the command starts inherits both.
# -h: a heavy job; heavy jobs from every run on the machine take turns, and the limit starts once its turn comes.
# A heavy job holds every other run's turn, so a hung process inside it must not hold it for the whole limit: a
# process the command started that has no children of its own and uses no CPU for CPIPE_HANG_SECONDS (600; 0 turns
# this off) is stopped and named in the output. The command itself carries on, so a test runner records that one
# file as failed and finishes the rest.
# The turn is held for everything the command starts: a heavy job inside it (a check command that itself goes
# through check.sh -h) runs in the same turn rather than waiting forever for the one its own parent holds.
use Fcntl ':flock'; use POSIX ':sys_wait_h'; my ($l, $heavy);
if ($ARGV[0] eq '-h') {
  shift; $heavy = 1; my $lock = $ENV{CPIPE_HEAVY_LOCK} // '/tmp/cpipe-heavy.lock';
  if (($ENV{CPIPE_HEAVY_HELD} // '') ne $lock) {
    open $l, '>>', $lock or die "lock: $!"; flock $l, LOCK_EX; $ENV{CPIPE_HEAVY_HELD} = $lock;
  }
}
my $t = shift; my $p = fork // die "fork: $!";
if (!$p) { setpgrp; setpriority 0, 0, 10;
  my @q = -x "/usr/sbin/taskpolicy" ? ("/usr/sbin/taskpolicy", "-c", "utility") : (); exec @q, @ARGV or exit 127 }
$SIG{ALRM} = $SIG{TERM} = $SIG{INT} = sub { kill 'TERM', -$p; sleep 5; kill 'KILL', -$p; exit 124 };
alarm $t;
my $hang = $ENV{CPIPE_HANG_SECONDS} // 600;
if ($heavy && $hang =~ /^\d+$/ && $hang > 0) {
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
exit($? >> 8 or $? & 127);
