import importlib.util
import subprocess
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CPIPE = ROOT / "skills/run/bin/cpipe.py"


def run(*args, cwd):
    return subprocess.run([sys.executable, str(CPIPE), *map(str, args)], cwd=cwd, text=True,
                          capture_output=True, timeout=30)


def test_an_unknown_option_is_refused_before_anything_is_written(tmp_path):
    batch = tmp_path / "batch"
    (batch / "1").mkdir(parents=True)
    before = sorted(p.relative_to(batch) for p in batch.rglob("*"))
    result = run("lanes", batch, "--no-record", cwd=tmp_path)
    assert result.returncode == 2 and "unknown option --no-record" in result.stderr
    assert sorted(p.relative_to(batch) for p in batch.rglob("*")) == before


def test_malformed_calls_print_usage_and_exit_2(tmp_path):
    (tmp_path / "run").mkdir()
    for args, why in ((["gate", "run", "--before-merg"], "unknown option"),
                      (["lanes", "run", "--at-once", "x"], "whole number"),
                      (["gate", "missing"], "not a directory"),
                      (["compare", "run"], "at least 2"),
                      (["reply", "nolog.txt"], "no such log"),
                      (["bogus"], "unknown command")):
        result = run(*args, cwd=tmp_path)
        assert result.returncode != 0 and why in result.stderr, (args, result.stderr)
    assert run("lanes", "--help", cwd=tmp_path).stdout.startswith("lanes <batch dir>")


def test_wait_without_its_inputs_never_reports_success(tmp_path):
    result = subprocess.run(["sh", str(ROOT / "skills/run/bin/wait.sh")], text=True, capture_output=True, timeout=10)
    assert result.returncode == 2 and "usage: wait.sh" in result.stderr


def _commands():
    sys.modules.setdefault("gateway", types.ModuleType("gateway"))
    sys.modules["gateway.session_context"] = types.SimpleNamespace(get_session_env=lambda _: None)
    spec = importlib.util.spec_from_file_location("cpipe_plugin_args", ROOT / "__init__.py")
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    class Ctx:
        commands, text = {}, None
        def register_skill(self, *_): pass
        def register_command(self, name, handler, **_): self.commands[name] = handler
        def inject_message(self, text, **_):
            self.text = text
            return True
    ctx = Ctx()
    plugin.register(ctx)
    return ctx


def test_slash_command_typos_never_start_a_run():
    ctx = _commands()
    assert "not a budget" in ctx.commands["cpipe-budget"]("huge") and ctx.text is None
    assert "not a step" in ctx.commands["cpipe-restart"]("bulid") and ctx.text is None
    assert "takes no text" in ctx.commands["cpipe-learnings"]("x") and ctx.text is None
    assert "restarting from **build**" in ctx.commands["cpipe-restart"]("6")
