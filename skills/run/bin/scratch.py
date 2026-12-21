"""Run a command with private disposable test data, never sweep its parent."""
from contextlib import ExitStack
import ctypes
import errno
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import time

GENERIC = 'CPIPE_DISPOSABLE_SCRATCH'
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def inside_env(args):
    # Let env itself apply assignments and unsets before examining the roots.
    i = 1
    while i < len(args):
        arg = args[i]
        if arg == '--':
            i += 1
            break
        if arg in ('-u', '--unset'):
            i += 2
        elif arg in ('-', '-i', '--ignore-environment') or arg.startswith(('--unset=', '-u')):
            i += 1
        elif arg.startswith('-'):
            return args
        else:
            break
    while i < len(args) and '=' in args[i]:
        i += 1
    if i >= len(args):
        return args
    return args[:i] + [sys.executable, '-I', os.path.abspath(__file__)] + args[i:]


def mount_id(fd):
    # st_dev alone cannot distinguish a bind mount on the same filesystem.
    with open(f'/proc/self/fdinfo/{fd}') as info:
        for line in info:
            if line.startswith('mnt_id:'):
                return line.strip()
    raise OSError('cannot verify mount')


def prune(fd):
    mount = mount_id(fd)
    for entry in os.scandir(fd):
        name = entry.name.lower()
        if name in ('log', 'logs') or '.log' in name or name.endswith(('.out', '.err')):
            continue
        if entry.is_dir(follow_symlinks=False):
            child = os.open(entry.name, DIRECTORY, dir_fd=fd)
            try:
                if mount_id(child) != mount:
                    raise OSError('nested mount')
                prune(child)
            finally:
                os.close(child)
            remove_empty(fd, entry.name)
        else:
            os.unlink(entry.name, dir_fd=fd)


def remove_empty(fd, name):
    try:
        os.rmdir(name, dir_fd=fd)
    except OSError as exc:
        if exc.errno != errno.ENOTEMPTY:
            raise


def adopt_helpers():
    # Orphans (including double forks and setsid) become our children on Linux.
    if sys.platform != 'linux':
        return False
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    prctl = getattr(ctypes.CDLL(None), 'prctl', None)
    PR_SET_CHILD_SUBREAPER = 36
    return bool(prctl and prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) == 0)


def helpers_exited():
    WALL = 0x40000000  # Linux __WALL includes clone children with non-SIGCHLD exit
    deadline = time.monotonic() + 1
    while True:
        try:
            pid, _ = os.waitpid(-1, os.WNOHANG | WALL)
        except ChildProcessError:  # ECHILD, not merely an empty process snapshot
            return True
        if time.monotonic() >= deadline:
            return False
        if not pid:
            time.sleep(0.025)


def open_root(root):
    # Walk components without following even intermediate symlinks.
    path = Path(root).absolute()
    fd = os.open(path.anchor, DIRECTORY)
    for part in path.parts[1:]:
        try:
            try:
                os.mkdir(part, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
            child = os.open(part, DIRECTORY, dir_fd=fd)
        finally:
            os.close(fd)
        fd = child
    return fd


class Scratch:
    def __init__(self, root, stack):
        self.parent = open_root(root)
        stack.callback(os.close, self.parent)
        info = os.fstat(self.parent)
        if info.st_uid not in (0, os.geteuid()) or (info.st_mode & 0o022 and not info.st_mode & 0o1000):
            raise OSError('unsafe shared scratch parent')
        self.name = 'scratch-' + secrets.token_hex(12)
        os.mkdir(self.name, 0o700, dir_fd=self.parent)
        self.fd = os.open(self.name, DIRECTORY, dir_fd=self.parent)
        stack.callback(os.close, self.fd)
        self.path = str(Path(root).absolute() / self.name)

    def cleanup(self):
        if not os.path.samestat(os.fstat(self.fd), os.lstat(self.path)):
            raise OSError('directory replaced')
        prune(self.fd)
        remove_empty(self.parent, self.name)


def main(args):
    if Path(args[0]).name == 'env':
        os.execvp(args[0], inside_env(args))
    fixture = os.environ.get('CPIPE_SCRATCH_VAR', '')
    if fixture and not re.fullmatch(r'[A-Z][A-Z0-9_]*_SCRATCH', fixture):
        print('invalid CPIPE_SCRATCH_VAR: expected NAME_SCRATCH', file=sys.stderr)
        return 125
    roots = {key: os.environ[key] for key in (fixture, GENERIC) if key and os.environ.get(key)}
    if not roots:
        os.execvp(args[0], args)
    with ExitStack() as stack:
        try:
            dirs = {key: Scratch(root, stack) for key, root in roots.items()}
        except OSError as exc:
            print(f'scratch setup failed: {exc}', file=sys.stderr)
            return 125
        for key, scratch in dirs.items():
            os.environ[key] = scratch.path
        if GENERIC in dirs:
            os.environ['TMPDIR'] = dirs[GENERIC].path
        tracking = adopt_helpers()
        try:
            status = subprocess.call(args)
        except OSError as exc:
            status = launch_error(exc)
        if not tracking or not helpers_exited():
            print('scratch retained: descendant exit unconfirmed', file=sys.stderr)
            return status
        for scratch in dirs.values():
            try:
                scratch.cleanup()
            except (OSError, RecursionError) as exc:
                print(f'scratch retained: {exc}', file=sys.stderr)
        return status


def launch_error(exc):
    print(f'scratch: {exc}', file=sys.stderr)
    return 127 if isinstance(exc, FileNotFoundError) else 126


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit('usage: scratch.py COMMAND [ARG ...]')
    try:
        result = main(sys.argv[1:])
    except OSError as error:
        result = launch_error(error)
    if result < 0:
        if -result not in (signal.SIGKILL, signal.SIGSTOP):
            signal.signal(-result, signal.SIG_DFL)
        os.kill(os.getpid(), -result)
    sys.exit(result)