import pytest

from commitlens.cli import main
from commitlens.github import position, publish
from commitlens.review import analyze, render


def test_demo(capsys):
    assert main(["demo"]) == 0
    assert "stats.py:2" in capsys.readouterr().out


def test_root_dirty_and_parent(history):
    repo, commit = history
    root = commit(**{"a b.py": "bad=2//0\n", "test_a b.py": ""})
    (repo.path / "a b.py").write_text("x=1")
    r = analyze(repo, root)
    assert not r.parent and r.findings[0].line == 1 and r.tests == ["test_a b.py"]
    commit(**{"a b.py": "bad=2//0\nx=2\n"})
    assert not analyze(repo).findings
    assert analyze(repo).parent == root
    assert "a%20b.py#L1" in render(r, "a/b")


@pytest.mark.parametrize(
    "code,rule",
    [
        ("def f(a=[]): a.append(1)", "PY-DEFAULT"),
        ("try: f()\nexcept: pass", "PY-SILENT"),
        ("if :", "PY-SYNTAX"),
    ],
)
def test_rules(history, code, rule):
    repo, commit = history
    commit(**{"a.py": code})
    assert analyze(repo).findings[0].rule == rule


def test_merge(history):
    repo, commit = history
    commit(a="base")
    repo.git("checkout", "-qb", "feature")
    commit(**{"b.py": "x=1/0"})
    repo.git("checkout", "-q", "main")
    base = commit(c="main")
    repo.git("merge", "--no-edit", "feature")
    r = analyze(repo)
    assert r.parent == base and r.findings and "Merge" in r.limits[0]


def test_bad_rev(history):
    with pytest.raises(ValueError):
        analyze(history[0], "--help")


def test_hunks():
    patch = "@@ -1 +1 @@\n-a\n+b\n@@ -9 +9,2 @@\n c\n+d"
    assert position(patch, 1) == 2
    assert position(patch, 10) == 5
    assert position(patch, 9) is None


class Server:
    slug = "Owner/Repo"

    def __init__(self, sha, patch):
        self.sha = sha
        self.patch = patch
        self.comments = []

    def request(self, path, payload=None):
        assert path.startswith("/commits/" + self.sha)
        if payload:
            c = dict(payload, commit_id=self.sha, html_url=str(len(self.comments)))
            self.comments.append(c)
            return c
        if "comments" in path:
            return self.comments
        return dict(
            sha=self.sha, parents=[], files=[dict(filename="x.py", patch=self.patch)]
        )


@pytest.mark.parametrize("patch,count", [("", 1), ("@@ -0,0 +1 @@\n+x=2/0", 2)])
def test_idempotent(history, patch, count):
    repo, commit = history
    server = Server(commit(**{"x.py": "x=2/0"}), patch)
    r = analyze(repo)
    assert publish(server, r) == publish(server, r)
    assert len(server.comments) == count
