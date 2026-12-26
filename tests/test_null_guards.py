import pytest

from commitlens.review import analyze, render


@pytest.mark.parametrize(
    "signature,body,new",
    [
        ("x", "if x is None: return None\n    return x.strip()", "return x.strip()"),
        ("x: str | None", "return x.upper() if x else '-'", "return x.upper()"),
        ("x: Optional[str]", "if not x: return ''\n    return x[0]", "return x[0]"),
        ("x=None", "return x[0] if x else ''", "clean = x.strip()\n    return clean"),
        ("x", "return '' if None is x else x.label", "return x.label"),
    ],
)
def test_deleted_guard(history, signature, body, new):
    repo, commit = history
    head = f"def show({signature}):\n    "
    old = commit(**{"labels.py": head + body})
    commit(**{"labels.py": head + new})
    r = analyze(repo)
    (f,) = r.findings
    assert (f.rule, f.line, f.prior_line) == ("PY-NULL-GUARD", 2, 2)
    assert old + "/labels.py#L2" in render(r, "a/b")


def test_none_caller(history):
    repo, commit = history
    commit(
        **{
            "labels.py": "def show(x): return x[0] if x else '?'",
            "test_usage.py": "from labels import show\nshow(None)",
        }
    )
    commit(**{"labels.py": "def show(x): return x.strip()[0] or '?'"})
    (f,) = analyze(repo).findings
    assert (f.caller, f.call_line) == ("test_usage.py", 2)


@pytest.mark.parametrize(
    "old,new",
    [
        ("def f(x): return x.strip() if x else ''", "def f(x): return x.strip()"),
        (
            "def f(x): return x if x is not None else ''",
            "def f(x): return (x or '').strip()",
        ),
        (
            "def f(x): return x if x is not None else ''",
            "def f(x): return x and x.strip()",
        ),
        (
            "def f(x): return x if x is not None else ''",
            "def f(x): return x.strip() if x else ''",
        ),
        (
            "def f(x): return x if x is not None else ''",
            "def f(x):\n    assert x is not None\n    return x.strip()",
        ),
        ("def f(x=None): return x if x else ''", "def f(x: str): return x.strip()"),
        (
            "def f(x): return x if x is not None else ''",
            "@wrap\ndef f(x): return x.strip()",
        ),
        ("def f(x): return x if x is not None else ''", "def f(x): return x.__class__"),
        ("def f(x): return x.strip()", "def f(x): return x.upper()"),
        ("def f(x): return x if x is not None else ''", "def f(x): return 'fixed'"),
        (
            "def f(x): return x if x is not None else ''",
            "def f(x):\n    try: return x.strip()\n    except AttributeError: return ''",
        ),
    ],
)
def test_abstain(history, old, new):
    repo, commit = history
    commit(**{"a.py": old})
    commit(**{"a.py": new})
    assert not analyze(repo).findings
