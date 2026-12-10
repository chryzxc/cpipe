import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / 'skills/run/bin/index.sh'


def _repo(path):
    path.mkdir()
    subprocess.run(['git', 'init', '-q', str(path)], check=True)
    (path / 'm.py').write_text('def a():\n    return 1\n')
    subprocess.run(['git', '-C', str(path), 'add', '.'], check=True)
    subprocess.run(['git', '-C', str(path), '-c', 'user.email=x@x', '-c', 'user.name=x',
                    'commit', '-qm', 'init'], check=True)
    return path


def _run(target, bin_dir, home):
    # Only git and the shell's basics: no codegraph, npm or curl unless the test puts a stub in bin_dir.
    tools = bin_dir / 'tools'
    tools.mkdir(exist_ok=True)
    for name in ('git', 'dirname', 'mkdir', 'cp', 'printf', 'nohup', 'sleep', 'chmod'):
        real = subprocess.run(['sh', '-c', f'command -v {name}'], capture_output=True, text=True).stdout.strip()
        if real.startswith('/') and not (tools / name).exists():
            (tools / name).symlink_to(real)
    env = dict(os.environ, PATH=f'{bin_dir}{os.pathsep}{tools}', HOME=str(home))
    return subprocess.run(['/bin/sh', str(INDEX), str(target)], env=env, text=True,
                          capture_output=True, timeout=30)


def test_no_tool_and_no_installer_never_fails_the_run(tmp_path):
    repo = _repo(tmp_path / 'r')
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    result = _run(repo, bin_dir, tmp_path)
    assert result.returncode == 0
    assert result.stdout.startswith('index: none (codegraph could not be installed')


def test_falls_back_to_a_graphify_graph(tmp_path):
    repo = _repo(tmp_path / 'r')
    (repo / 'graphify-out').mkdir()
    (repo / 'graphify-out/graph.json').write_text('{}')
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    result = _run(repo, bin_dir, tmp_path)
    assert result.returncode == 0
    assert result.stdout.startswith(f'index: graphify {repo}')


def test_installs_codegraph_when_missing(tmp_path):
    repo = _repo(tmp_path / 'r')
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    calls = tmp_path / 'calls'
    stub = f'#!/bin/sh\necho "codegraph $*" >> {calls}\n'
    npm = bin_dir / 'npm'
    npm.write_text(f'#!/bin/sh\necho "npm $*" >> {calls}\nprintf \'{stub}\' > {bin_dir}/codegraph\n'
                   f'chmod +x {bin_dir}/codegraph\n')
    npm.chmod(0o755)
    result = _run(repo, bin_dir, tmp_path)
    assert result.returncode == 0
    assert result.stdout.startswith(f'index: codegraph {repo} (building')
    assert 'npm install -g @colbymchenry/codegraph' in calls.read_text()


def test_a_new_worktree_clones_the_main_index_and_stays_untracked(tmp_path):
    repo = _repo(tmp_path / 'r')
    (repo / '.codegraph').mkdir()
    (repo / '.codegraph/codegraph.db').write_text('db')
    worktree = tmp_path / 'wt'
    subprocess.run(['git', '-C', str(repo), 'worktree', 'add', '-q', str(worktree), '-b', 't'], check=True)
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    stub = bin_dir / 'codegraph'
    stub.write_text('#!/bin/sh\nexit 0\n')
    stub.chmod(0o755)
    result = _run(worktree, bin_dir, tmp_path)
    assert result.returncode == 0
    assert result.stdout.startswith(f'index: codegraph {worktree} (cloned from {repo}')
    assert (worktree / '.codegraph/codegraph.db').read_text() == 'db'
    assert str(worktree) in (worktree / '.codegraph/source.json').read_text()
    status = subprocess.run(['git', '-C', str(worktree), 'status', '--porcelain'],
                            capture_output=True, text=True).stdout
    assert '.codegraph' not in status
