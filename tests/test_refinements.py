import pytest

from commitlens.review import analyze


@pytest.mark.parametrize(
    "new,flag",
    [
        ("def f(*, y): pass", True),
        ("def f(**kw): pass", False),
        ("def f(*, x=1): pass", False),
    ],
)
def test_keywords(history, new, flag):
    repo, commit = history
    commit(**{"a.py": "def f(*, x): pass", "b.py": "from a import f\nf(x=1)"})
    commit(**{"a.py": new})
    assert [f.rule for f in analyze(repo).findings] == (
        ["KEYWORD-RENAME"] if flag else []
    )


def test_added_mutation(history):
    repo, commit = history
    commit(**{"a.py": "def f(a={}):\n    return len(a)"})
    assert not analyze(repo).findings
    commit(**{"a.py": "def f(a={}):\n    a[1]=2\n    return len(a)"})
    assert analyze(repo).findings[0].line == 2


def test_nested_binding(history):
    repo, commit = history
    commit(**{"a.py": "def f(a=[]):\n    def g(a): a.append(0)\n    return len(a)"})
    assert not analyze(repo).findings
