import json
from dataclasses import asdict

import pytest

from commitlens.presentation import inline_text
from commitlens.review import analyze, render


def check(history, source):
    repo, commit = history
    commit(**{"subject.py": source})
    return analyze(repo)


def test_secrets_stay_out_of_outputs(history):
    repo, commit = history
    commit(
        **{
            "subject.py": """import os, logging
def trace():
    code = os.getenv("DEMO_SECRET", "synthetic-marker-only")
    logging.warning("state %s",code)
"""
        }
    )
    r = analyze(repo)
    (f,) = r.findings
    assert f.rule == "SEC-LOG" and f.line == 4 and f.evidence[0].line == 3
    for output in [render(r), inline_text(f, "test"), json.dumps(asdict(r))]:
        assert "synthetic-marker-only" not in output
        assert "DEMO_SECRET" not in output


@pytest.mark.parametrize(
    "op",
    [
        "logging.info('ready')",
        "logging.info(mask(code))",
        "code='ok'\n    logging.info(code)",
    ],
)
def test_safe_logging(history, op):
    assert not check(
        history,
        f"import logging, os\ndef log():\n    code=os.environ['DEMO_TOKEN']\n    {op}",
    ).findings


def test_removed_guard(history):
    repo, commit = history
    parent = commit(
        **{
            "ops.py": "def edit(actor):\n    if not actor.has_perm('edit'): raise PermissionError\n    return save()"
        }
    )
    commit(**{"ops.py": "def edit(actor):\n    return save()"})
    r = analyze(repo)
    (f,) = r.findings
    assert f.rule == "SEC-PERMISSION" and f.confidence == "medium"
    assert parent + "/ops.py#L2" in render(r, "org/repo")
    commit(**{"ops.py": "def edit(actor):\n    return save()\n# note"})
    assert not analyze(repo).findings


def test_guard_replacement(history):
    repo, commit = history
    commit(
        **{
            "ops.py": "def edit(actor):\n    if not actor.has_perm('edit'): raise PermissionError\n    return save()"
        }
    )
    commit(
        **{"ops.py": "def edit(actor):\n    require_owner(actor)\n    return save()"}
    )
    assert not analyze(repo).findings


HEADER = "from typing import Annotated\n"


@pytest.mark.parametrize(
    "body,rule",
    [
        (
            "import requests as client\ndef get(url): return client.get(url,verify=False)",
            "SEC-VERIFY",
        ),
        (
            "import sqlite3\ndef find(db: sqlite3.Cursor, n: Annotated[str,'untrusted']):\n    return db.execute(f'SELECT {n}')",
            "SEC-BIND",
        ),
        (
            "from pathlib import Path\ndef read(n: Annotated[str,'untrusted']): return (Path('drafts')/n).read_text()",
            "SEC-PATH",
        ),
        (
            "import pickle\ndef decode(b: Annotated[bytes,'untrusted']): return pickle.loads(b)",
            "SEC-DECODE",
        ),
    ],
)
def test_local_contract(history, body, rule):
    r = check(history, HEADER + body)
    (f,) = r.findings
    assert f.rule == rule and f.fix and f.test and f.condition
    assert all(
        label in render(r)
        for label in [
            "confidence",
            "New static evidence",
            "Potential impact",
            "Fix",
            "Regression test",
        ]
    )
    assert analyze(history[0]) == r


@pytest.mark.parametrize(
    "body",
    [
        "import requests\ndef get(url): return requests.get(url,verify=True)",
        "import requests\ndef get(requests): return requests.get('fixture',verify=False)",
        "import requests\nrequests=Fake()\ndef get(url): return requests.get(url,verify=False)",
        "import pickle\ndef read(b):return pickle.loads(b)",
        "import sqlite3\ndef find(db: sqlite3.Connection, n: Annotated[str,'untrusted']):return db.execute('SELECT ?', (n,))",
        "from pathlib import Path\ndef read(n: Annotated[str,'untrusted']): return (Path('drafts')/lookup(n)).read_bytes()",
        "import logging\ndef trace(x: Annotated[str,'sensitive']): logging.info(redact(x))",
    ],
)
def test_controls(history, body):
    assert not check(history, HEADER + body).findings


def test_new_cross_file_source(history):
    repo, commit = history
    sink = "import logging\ndef write(value):\n    logging.info(value)"
    source = "from .writer import write as record\nimport os\ndef audit():\n    record('done')"
    commit(**{"svc/writer.py": sink, "svc/audit.py": source})
    assert not analyze(repo).findings
    commit(
        **{
            "svc/audit.py": source.replace(
                "record('done')", "key=os.getenv('TEMP_PASSWORD')\n    record(key)"
            )
        }
    )
    r = analyze(repo)
    (f,) = r.findings
    assert (f.path, f.line) == ("svc/writer.py", 3)
    assert [(e.path, e.line) for e in f.evidence] == [
        ("svc/audit.py", 4),
        ("svc/audit.py", 5),
        ("svc/writer.py", 2),
    ]
    assert "TEMP_PASSWORD" not in render(r)
    commit(**{"svc/writer.py": "# explain\n" + sink})
    assert not analyze(repo).findings


def test_cross_file_second_argument(history):
    repo, commit = history
    commit(
        **{
            "reader.py": "import pickle\ndef read(label,b): return pickle.loads(b)",
            "feed.py": HEADER
            + "from reader import read\ndef parse(x: Annotated[bytes,'untrusted']):return read(x,b'')",
        }
    )
    assert not analyze(repo).findings
    commit(
        **{
            "feed.py": HEADER
            + "from reader import read\ndef parse(x: Annotated[bytes,'untrusted']):return read('tag',x)"
        }
    )
    (f,) = analyze(repo).findings
    assert (
        f.rule == "SEC-DECODE" and f.confidence == "medium" and f.severity == "critical"
    )


def test_security_bypasses_provider(history, monkeypatch):
    pytest.importorskip("langgraph")
    from commitlens import triage

    r = check(
        history, "import requests\ndef read(url):return requests.get(url,verify=False)"
    )
    monkeypatch.setenv("OPENAI_API_KEY", "testing")
    monkeypatch.setattr(triage, "provider", lambda *_: pytest.fail("provider called"))
    triage.hosted(r, "mock")
    assert "skipped" in r.limits[-1]
