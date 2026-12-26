from commitlens.review import analyze, render


def test_relative_alias_and_transitive(history):
    repo, commit = history
    files = {
        "pkg/api.py": "def add(x): return x",
        "pkg/client.py": "from .api import add as plus\ndef run(): return plus(1)",
        "tests/test_flow.py": "from pkg.client import run\nrun()",
    }
    commit(**files)
    commit(**{"pkg/api.py": "def add(x,y): return x+y"})
    r = analyze(repo)
    assert r.tests == ["tests/test_flow.py"]
    assert [(e.caller, e.call_line) for e in r.impacts] == [("pkg/client.py", 2)]
    assert r.findings[0].rule == "API-ARITY"
    assert r == analyze(repo)
    commit(**{"pkg/api.py": None})
    r = analyze(repo)
    assert r.findings[0].previous and r.findings[0].rule == "API-REMOVED"
    assert r.parent + "/pkg/api.py#L1" in render(r, "owner/repo")


def test_java(history):
    repo, commit = history
    commit(
        **{
            "Maths.java": "package p; class Maths { static int sum(int x){return x;} }",
            "OtherTest.java": "package tests; import p.Maths; class OtherTest { void check(){\n Maths.sum(1);\n} }",
        }
    )
    commit(
        **{
            "Maths.java": "package p; class Maths { static int sum(int x,int y){return x+y;} }"
        }
    )
    r = analyze(repo)
    assert r.tests == ["OtherTest.java"]
    assert r.findings[0].symbol == "p.Maths.sum" and r.findings[0].call_line == 2
    commit(
        **{
            "Maths.java": "package p; class Maths { static int sum(int x,int y){return x+y;} static int sum(int x){return x;} }"
        }
    )
    assert not analyze(repo).findings


def test_compatible_and_dynamic(history):
    repo, commit = history
    commit(
        **{
            "src/lib.py": "def f(x):return x",
            "app.py": "import lib as l\nl.f(2)\nl.f(**opts)",
        }
    )
    commit(**{"src/lib.py": "def f(x,y=1):return x+y"})
    assert not analyze(repo).findings
    commit(**{"src/lib.py": "def f(x,y):return x+y"})
    assert len(analyze(repo).findings) == 1


def test_cache(history, monkeypatch):
    repo, commit = history
    commit(**{"helpers.py": "def foo(x): return x"})
    analyze(repo)

    def fail(*args):
        raise AssertionError("cache miss")

    monkeypatch.setattr("commitlens.impact.python_facts", fail)
    analyze(repo)
