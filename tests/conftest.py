import pytest

from commitlens.repository import Repo


@pytest.fixture
def history(tmp_path):
    repo = Repo(tmp_path)
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.name", "Fixture")
    repo.git("config", "user.email", "fixture@example.invalid")
    repo.git("config", "commit.gpgsign", "false")

    def commit(**files):
        for path, text in files.items():
            file = tmp_path / path
            file.parent.mkdir(parents=True, exist_ok=True)
            if text is None:
                file.unlink()
            else:
                file.write_text(text, encoding="utf8")
        repo.git("add", "-A")
        repo.git("commit", "-qm", "Controlled fixture")
        return repo.resolve("HEAD")

    return repo, commit
