"""Linux supervisor lifecycle with a private unit directory and no service manager."""
import subprocess
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

SPEC = spec_from_file_location("supervisor", Path(__file__).resolve().parents[1] / "skills/run/bin/supervisor.py")
assert SPEC and SPEC.loader
sup = module_from_spec(SPEC)
SPEC.loader.exec_module(sup)


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CPIPE_DETACH", "systemd")
    monkeypatch.setattr(sup.sys, "platform", "linux")
    monkeypatch.setattr(sup.shutil, "which", lambda name: name)
    calls = []
    units = tmp_path / ".config/systemd/user"

    def fake(argv, **kwargs):
        assert argv[:2] == ["systemctl", "--user"]
        calls.append(argv[2:])
        if argv[2] == "show":
            name = argv[-1]
            state = (f"Id={name}\nFragmentPath={units / name}\nDropInPaths=\nMainPID=0\n"
                     "ActiveState=activating\nSubState=auto-restart\nNeedDaemonReload=no\n")
            if "--all" not in argv:
                state = state.replace("DropInPaths=\n", "")
            return subprocess.CompletedProcess(argv, 0, state, "")
        return subprocess.CompletedProcess(argv, 0, "running\n", "")

    monkeypatch.setattr(sup.subprocess, "run", fake)
    d = tmp_path / "my run"
    (d / "logs").mkdir(parents=True)
    (d / "run.json").write_text('{"env":{"LANG":"C"}}')
    return d, units / f"cpipe-{sup.run_id(d)}.service", calls


def test_reject_specifier_before_install(manager):
    d, unit, calls = manager
    bad = d.rename(d.with_name('unsafe-%n'))
    with pytest.raises(RuntimeError, match='unsupported systemd'):
        sup.detach(bad)
    assert not list(unit.parent.glob('cpipe-*.service'))
    assert not any('enable' in cmd for cmd in calls)


def test_restart_guards_precede_log_open(manager):
    d, unit, calls = manager
    sup.detach(d)
    header, service = unit.read_text().split("[Service]")
    assert f"ConditionPathExists={d}/run.json" in header
    assert f"ConditionPathIsDirectory={d}/logs" in header
    assert "StartLimitIntervalSec=300" in header and "StartLimitBurst=5" in header
    assert f"supervisor.py run '{d}'" in service
    assert "Restart=on-failure" in service and "KillMode=process" in service
    assert f"StandardError=append:{d}/logs/supervisor.txt" in service
    assert calls[-1] == ["enable", "--now", unit.stem]


def orphan(manager):
    d, unit, calls = manager
    sup.detach(d)
    # Legacy template, already caught in auto-restart before the new conditions existed.
    unit.write_text("".join(line for line in unit.read_text().splitlines(True)
                            if not line.startswith(("Condition", "StartLimit"))))
    d.rename(d.with_name("archived"))
    calls.clear()
    return d, unit, calls


def test_next_detach_retires_legacy_orphan(manager):
    d, unit, calls = orphan(manager)
    sup.detach(d.with_name("archived"))
    assert ["disable", "--now", unit.name] in calls
    assert not unit.exists()
    assert ["daemon-reload"] in calls


@pytest.mark.parametrize("case", ["existing", "missing_logs", "renamed", "symlink", "foreign", "extra_exec",
                                  "override", "running", "different_fragment", "reappeared"])
def test_uncertain_or_live_units_are_untouched(manager, monkeypatch, case):
    d, unit, calls = orphan(manager)
    if case == "existing":
        d.mkdir()
    elif case == "missing_logs":
        d.mkdir()
        (d / "run.json").write_text("{}")
    elif case == "renamed":
        unit = unit.rename(unit.with_name("cpipe-000000000000.service"))
    elif case == "symlink":
        unit.symlink_to(unit.rename(unit.with_suffix(".backup")))
    elif case == "foreign":
        unit.write_text(unit.read_text().replace("supervisor.py", "other.py"))
    elif case == "extra_exec":
        unit.write_text(unit.read_text() + "[Service]\nExecStop=/bin/false\n")
    else:
        fake = sup.subprocess.run

        def changed(argv, **kwargs):
            result = fake(argv, **kwargs)
            if argv[2] == "show":
                if case == "reappeared":
                    d.mkdir()
                result.stdout = result.stdout.replace(*{
                    "override": ("DropInPaths=", "DropInPaths=custom.conf"),
                    "running": ("MainPID=0", "MainPID=42"),
                    "different_fragment": ("FragmentPath=", "FragmentPath=/elsewhere"),
                    "reappeared": ("", ""),
                }[case])
            return result

        monkeypatch.setattr(sup.subprocess, "run", changed)
    before = unit.read_bytes()
    sup._sweep_systemd(unit.parent)
    assert unit.read_bytes() == before
    assert all(call[0] == "show" for call in calls)


def test_failed_disable_keeps_evidence_and_does_not_block_start(manager, monkeypatch, capsys):
    d, unit, calls = orphan(manager)
    fake = sup.subprocess.run

    def denied(argv, **kwargs):
        if argv[2] == "disable":
            return subprocess.CompletedProcess(argv, 1, "", "permission denied")
        return fake(argv, **kwargs)

    monkeypatch.setattr(sup.subprocess, "run", denied)
    sup.detach(d.with_name("archived"))
    assert unit.exists() and calls[-1][0] == "enable"
    assert "permission denied" in capsys.readouterr().err


@pytest.mark.parametrize("missing", ["logs", "run.json"])
def test_do_not_enable_incomplete_run(manager, missing):
    d, unit, calls = manager
    if missing == "logs":
        (d / missing).rmdir()
    else:
        (d / missing).unlink()
    with pytest.raises(RuntimeError, match=missing):
        sup.detach(d)
    assert not unit.exists()
    assert not any(c[0] == "enable" for c in calls)


def test_foreign_name_collision(manager):
    d, unit, calls = manager
    unit.parent.mkdir(parents=True)
    unit.write_text("[Service]\nExecStart=/bin/true\n")
    with pytest.raises(RuntimeError, match="unrecognized"):
        sup.detach(d)
    sup.undetach(d)
    assert unit.read_text() == "[Service]\nExecStart=/bin/true\n"
    assert all(c[0] == "is-system-running" for c in calls)
