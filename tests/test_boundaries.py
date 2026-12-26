import pytest

from commitlens.github import GitHub, NoRedirect
from commitlens.review import analyze, render


@pytest.mark.parametrize(
    "slug", ["https://example.invalid/repo", "a/b?redirect", "a/..", "a/b/c"]
)
def test_reject_untrusted_destination(slug):
    with pytest.raises(ValueError, match="owner/repo"):
        GitHub(slug)


def test_private_only(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "placeholder")
    monkeypatch.setattr(
        GitHub, "request", lambda *_: {"private": False, "full_name": "owner/project"}
    )
    with pytest.raises(ValueError, match="private"):
        GitHub("owner/project")
    assert (
        NoRedirect().redirect_request(
            None, None, 302, None, None, "https://example.invalid/"
        )
        is None
    )


def test_budget_and_inert_source(history):
    repo, commit = history
    commit(**{"huge.py": "#" + ("a" * 260000), "a.py": "open('executed','w')\nx = 1/0"})
    r = analyze(repo)
    assert any("budget" in limit for limit in r.limits)
    assert len(r.findings) == 1 and not (repo.path / "executed").exists()


def test_markdown_does_not_propagate_mentions(history):
    repo, commit = history
    commit(**{"@someone[1].py": "x=1/0  # @everyone"})
    body = render(analyze(repo), "a/b")
    assert "@" not in body and "%40someone%5B1%5D" in body


def test_actual_entry_point(history):
    import json
    import subprocess
    import sys

    repo, commit = history
    sha = commit(**{"a.py": "x=1/0"})
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "commitlens",
            "review",
            sha,
            "--repo",
            str(repo.path),
            "--json",
        ],
        capture_output=True,
        check=True,
    )
    payload = json.loads(result.stdout)
    assert payload["sha"] == sha and payload["findings"][0]["line"] == 1
