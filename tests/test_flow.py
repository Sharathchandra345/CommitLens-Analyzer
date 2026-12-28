from textwrap import indent

import pytest

from commitlens.review import analyze, render

PREFIX = """from typing import Annotated
import logging

def emit(private: Annotated[str,'sensitive'], show):
"""


def check(history, body):
    repo, commit = history
    commit(**{"audit.py": PREFIX + indent(body, "    ")})
    return analyze(repo)


@pytest.mark.parametrize(
    "body",
    [
        "if show:\n    logging.warning(private)",
        "if not show: return\nlogging.info(private)",
        "value='fixed'\nif show: value=private\nlogging.info(value)",
        "value=private if not show else 'fixed'\nlogging.info(value)",
        "if show: private=mask(private)\nlogging.info(private)",
    ],
)
def test_one_exposed_path(history, body):
    r = check(history, body)
    (f,) = r.findings
    assert f.rule == "SEC-LOG" and f.confidence == "medium"
    assert any(e.role in ("Then", "Else") for e in f.evidence)
    assert "private" not in render(r)
    assert r == analyze(history[0])


@pytest.mark.parametrize(
    "body",
    [
        "if show: private=mask(private)\nelse: private='fixed'\nlogging.info(private)",
        "if show: return\nif show: logging.info(private)",
        "if show: private='masked'\nif show: logging.info(private)",
        "if show: return\nif not show: private='safe'\nlogging.info(private)",
        "if False: logging.info(private)",
        "if show:\n    private=mask(private)\n    logging.info(private)",
        "if show: value=private\nelse: value='fixed'\nif not show: logging.info(value)",
        "show=False\nif show: logging.warning(private)",
        "if show:\n    raise ValueError\n    logging.warning(private)",
    ],
)
def test_disjoint_or_opaque(history, body):
    assert not check(history, body).findings


@pytest.mark.parametrize(
    "args", ["False,private", "True,mask(private)", "True,private,0"]
)
def test_cross_module_infeasible(history, args):
    repo, commit = history
    commit(
        **{
            "write.py": "import logging\ndef audit(active,v):\n    if active: logging.info(v)",
            "handler.py": "from write import audit\n" + PREFIX + f"    audit({args})",
        }
    )
    assert not analyze(repo).findings


def test_new_caller_path(history):
    repo, commit = history
    src = "from write import audit\n" + PREFIX + "    if show: audit(True,private)"
    commit(
        **{
            "write.py": "import logging\ndef audit(active,v):\n    if active: logging.info(v)",
            "handler.py": src.replace("True", "False"),
        }
    )
    commit(**{"handler.py": src})
    (f,) = analyze(repo).findings
    assert (f.rule, f.path, f.line) == ("SEC-LOG", "write.py", 3)
    assert [e.role for e in f.evidence] == [
        "Source",
        "Then",
        "Pass",
        "Parameter",
        "Then",
    ]
    commit(**{"handler.py": src + "\n# no change"})
    assert not analyze(repo).findings


def order(history, first, later, change=None):
    repo, commit = history
    head = "def post(u, other, ref, alt):\n    " + first + "\n    "
    commit(**{"post.py": head + later + "\n    u.commit()"})
    commit(**{"post.py": head + "u.commit()\n    " + (change or later)})
    return analyze(repo)


def test_advanced_commit(history):
    r = order(history, "u.debit(ref)", "u.credit(ref)")
    (f,) = r.findings
    assert (f.rule, f.line, f.confidence) == ("SEC-ORDER", 3, "medium")
    assert [e.line for e in f.evidence] == [3, 4, 2, 4]
    assert r.parent + "/post.py#L4" in render(r, "org/project")
    assert r.sha + "/post.py#L3" in render(r, "org/project")


@pytest.mark.parametrize(
    "later,change",
    [
        ("other.save(ref)", None),
        ("u.save(alt)", None),
        ("u.save(ref)", "u.delete(ref)"),
        ("u.notify(ref)", None),
        ("u.save(convert(ref))", None),
    ],
)
def test_order_abstention(history, later, change):
    assert not order(history, "u.update(ref)", later, change).findings


def test_typed_writes(history):
    repo, commit = history
    first = "from sqlite3 import Connection\ndef move(u: Connection,k):\n    u.execute('DELETE FROM a WHERE id=?',(k,))\n    "
    last = "u.execute('INSERT INTO b VALUES (?)',(k,))"
    commit(**{"move.py": first + last + "\n    u.commit()"})
    commit(**{"move.py": first + "u.commit()\n    " + last})
    (f,) = analyze(repo).findings
    assert f.rule == "SEC-ORDER"
