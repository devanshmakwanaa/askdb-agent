"""Runs the Kaggle notebook from top to bottom, with a stand-in for the machine it would run on."""

import importlib
import io
import json
import shlex
import subprocess

import pytest
from conftest import ROOT

NOTEBOOK = ROOT / "notebooks/kaggle.ipynb"
MODELS = json.loads((ROOT / "notebooks/models.json").read_text(encoding="utf-8"))


class Machine:
    """Remembers every command. A command that contains one of `fails` ends with an error."""

    def __init__(self, gpus=2, fails=()):
        self.gpus, self.fails, self.commands, self.servers = gpus, fails, [], []   # a server is (command, environment)

    def Popen(self, command, **options):
        is_server = isinstance(command, list)
        if is_server:
            self.servers.append((command, options["env"]))
        else:
            self.commands.append(command)
        return Process("" if is_server else command, any(text in str(command) for text in self.fails), is_server)

    def getoutput(self, _):
        return "\n".join(f"GPU {i}: Tesla T4 (UUID: GPU-1)" for i in range(self.gpus)) or "nvidia-smi: not found"

    def check_output(self, *_, **__):
        return "0123456789abcdef\n"


class Process:
    def __init__(self, command, failed, running):
        self.stdout, self.returncode = io.StringIO(f"output of {command[:20]}\n"), int(failed)
        self._running = running and not failed

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def wait(self):
        return self.returncode

    def poll(self):
        return None if self._running else self.returncode

    def terminate(self):
        self._running = False


@pytest.fixture
def run_notebook(monkeypatch, tmp_path):
    def run(machine, **settings):
        for name in ("Popen", "getoutput", "check_output"):
            monkeypatch.setattr(subprocess, name, getattr(machine, name))
        monkeypatch.setattr("os.chdir", lambda _: None)
        monkeypatch.setattr("time.sleep", lambda _: None)

        def urlopen(*_, **__):
            if machine.fails and "vllm" in machine.fails[0]:
                raise ConnectionError("nothing there")
        monkeypatch.setattr("urllib.request.urlopen", urlopen)
        monkeypatch.setenv("PATH", "/usr/bin")
        monkeypatch.chdir(ROOT)
        cells = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
        scope = {}
        for number, cell in enumerate(cell for cell in cells if cell["cell_type"] == "code"):
            code = "".join(cell["source"]).replace('"/tmp', f'"{tmp_path}/tmp').replace('"/kaggle', f'"{tmp_path}/kaggle')
            exec(compile(code, f"cell {number}", "exec"), scope)
            if number == 0:
                scope.update(settings)
                (tmp_path / "tmp").mkdir(exist_ok=True)
                (tmp_path / "kaggle/working").mkdir(parents=True, exist_ok=True)
        return machine
    return run


def askdb_commands(machine):
    """(module, arguments) of every `python -m askdb.something`."""
    parts = [shlex.split(command) for command in machine.commands if "-m askdb." in command]
    return [(words[2].removeprefix("askdb."), words[3:]) for words in parts]


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("part", ["trial", "practice", "exam"])
def test_every_command_is_valid(run_notebook, model, part):
    commands = askdb_commands(run_notebook(Machine(), MODEL=model, PART=part))
    assert [module for module, _ in commands] == ["fetch", "check", "run", "run", "run", "report"]
    for module, arguments in commands:
        args = importlib.import_module(f"askdb.{module}").parser().parse_args(arguments)
        if module == "run":
            assert (args.model, args.part, args.final) == (MODELS[model]["repo"], part, part == "exam")
            assert args.extra_body == MODELS[model]["extra_body"] and args.commit == "0123456789abcdef"
            assert 600 < args.max_minutes <= 660


def test_the_server_gets_the_models_flags(run_notebook):
    machine = run_notebook(Machine(), MODEL="qwen3.8-27b")
    ((server, environment),) = machine.servers
    assert server[server.index("--model") + 1] == "cyankiwi/Qwen3.8-27B-AWQ-INT4"
    assert json.loads(server[server.index("--limit-mm-per-prompt") + 1]) == {"image": 0, "video": 0}
    assert environment["PYTORCH_CUDA_ALLOC_CONF"] == "expandable_segments:True"
    assert any("vllm==0.29.0" in command for command in machine.commands)


def test_the_wrong_gpu_stops_it_at_once(run_notebook):
    machine = Machine(gpus=0)
    with pytest.raises(RuntimeError, match="GPU T4 x2"):
        run_notebook(machine)
    assert machine.commands == []


@pytest.mark.parametrize("settings", [{"MODEL": "qwen"}, {"PART": "final"}])
def test_a_mistyped_setting_stops_it_before_the_long_steps(run_notebook, settings):
    machine = Machine()
    with pytest.raises((KeyError, ValueError)):
        run_notebook(machine, **settings)
    assert not any("apt-get" in command for command in machine.commands)


def test_a_failed_step_stops_it(run_notebook):
    machine = Machine(fails=["askdb.fetch"])
    with pytest.raises(RuntimeError, match="askdb.fetch"):
        run_notebook(machine)
    assert not machine.servers


def test_a_server_that_dies_shows_its_log(run_notebook, tmp_path, capsys):
    (tmp_path / "tmp").mkdir()
    with pytest.raises(RuntimeError, match="model server"):
        run_notebook(Machine(fails=["vllm.entrypoints"]))


def test_unfinished_setups_are_named_and_still_saved(run_notebook, tmp_path, capsys):
    machine = run_notebook(Machine(fails=["--setup run_and_fix"]))
    assert "run_and_fix" in capsys.readouterr().out.splitlines()[-1]
    assert [module for module, _ in askdb_commands(machine)][-1] == "run"    # no report on half the results
    assert (tmp_path / "kaggle/working/results.zip").exists()
    assert (tmp_path / "kaggle/working/results/trial/qwen3-coder-30b/0123456/vllm.log").exists()    # says what went wrong


def test_it_carries_on_from_an_attached_run(run_notebook, tmp_path):
    old = tmp_path / "kaggle/input/earlier/results"
    (old / "trial").mkdir(parents=True)
    (old / "dropped.json").write_text("[]", encoding="utf-8")
    (old / "trial/log.jsonl").write_text("{}\n", encoding="utf-8")
    machine = run_notebook(Machine())
    assert (tmp_path / "kaggle/working/results/trial/log.jsonl").exists()
    assert "check" not in [module for module, _ in askdb_commands(machine)]
