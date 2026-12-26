import pytest

from commitlens.review import analyze


@pytest.mark.parametrize("copy", ["state.copy()", "dict(state)", "{}"])
def test_rebinding_and_deletion(history, copy):
    repo, commit = history
    head = "def attach(k, state={}):\n"
    write = "    state[k] = True\n    return state"
    commit(**{"store.py": head + f"    state = {copy}\n" + write})
    assert not analyze(repo).findings
    commit(**{"store.py": head + write})
    assert [f.rule for f in analyze(repo).findings] == ["PY-DEFAULT"]
    commit(**{"store.py": "# stamp\n" + head + write})
    assert not analyze(repo).findings


def test_relative_bad_alias(history):
    repo, commit = history
    commit(
        **{
            "lib/units.py": "DENOM=100",
            "lib/format.py": "from .units import DENOM as base",
        }
    )
    assert not analyze(repo).findings
    commit(**{"lib/format.py": "from .units import SCALE as base"})
    (f,) = analyze(repo).findings
    assert (f.rule, f.symbol, f.path, f.line) == (
        "PY-IMPORT",
        "lib.units.SCALE",
        "lib/format.py",
        1,
    )
    commit(**{"lib/format.py": "from .units import SCALE as base\nx=4"})
    assert not analyze(repo).findings


@pytest.mark.parametrize(
    "dynamic",
    [
        "def __getattr__(name): return 1",
        "from external import *",
        "if condition: value=5",
    ],
)
def test_unknown_namespace(history, dynamic):
    repo, commit = history
    commit(
        **{
            "lib.py": dynamic,
            "a.py": "from lib import value\nfrom missing_dependency import attr",
        }
    )
    assert not analyze(repo).findings


def test_removed_export_without_call(history):
    repo, commit = history
    commit(**{"values.py": "LIMIT=3", "worker.py": "from values import LIMIT"})
    commit(**{"values.py": "SIZE=3"})
    (f,) = analyze(repo).findings
    assert f.rule == "PY-IMPORT" and f.path == "worker.py"


def test_one_removal_report(history):
    repo, commit = history
    commit(**{"jobs.py": "def run(): pass", "cli.py": "from jobs import run\nrun()"})
    commit(**{"jobs.py": "def execute():pass"})
    assert [f.rule for f in analyze(repo).findings] == ["API-REMOVED"]
