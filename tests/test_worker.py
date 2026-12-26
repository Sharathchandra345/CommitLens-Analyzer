from types import SimpleNamespace

import pytest

from commitlens.worker import members, process


def test_batch_resume_and_replay(history):
    repo, commit = history
    first = commit(a="initial")
    middle = commit(**{"lib.py": "x=1/0"})
    tip = commit(**{"lib.py": "x=1/2"})
    sent = []

    def send(api, r):
        sent.append((r.sha, len(r.findings)))
        return ["local"]

    def run(start=None, limit=1, fn=send):
        return process(
            repo,
            SimpleNamespace(slug="owner/repo"),
            "main",
            start,
            limit,
            read_tip=lambda *_: tip,
            send=fn,
        )

    with pytest.raises(ValueError):
        run()
    assert run(first) == 1

    def fail(*_):
        raise ValueError("rate limit")

    with pytest.raises(ValueError):
        run(fn=fail)
    assert run() == 1 and run(first) == 0
    assert sent == [(middle, 1), (tip, 0)]
    assert members(repo, "empty", tip) == [first, middle, tip]
    with pytest.raises(ValueError):
        members(repo, tip, first)


def test_merge_members(history):
    repo, commit = history
    base = commit(a="a")
    repo.git("checkout", "-qb", "branch")
    side = commit(b="b")
    repo.git("checkout", "-q", "main")
    main = commit(c="c")
    repo.git("merge", "--no-edit", "branch")
    tip = repo.resolve("HEAD")
    assert set(members(repo, base, tip)) == {side, main, tip}


def test_no_blind_write_retry(monkeypatch):
    from urllib.error import HTTPError

    from commitlens.github import GitHub

    api = object.__new__(GitHub)
    api.slug = "test/test"
    api.token = "test"
    calls = []

    def fail(*args, **kwargs):
        calls.append(1)
        raise HTTPError("local", 429, "rate", {"Retry-After": "1"}, None)

    api.http = SimpleNamespace(open=fail)
    monkeypatch.setattr("commitlens.github.time.sleep", lambda _: None)
    with pytest.raises(ValueError):
        api.request("/comments", {"body": "text"})
    assert len(calls) == 1
    with pytest.raises(ValueError):
        api.request("/comments")
    assert len(calls) == 4
