"""Object-only access to a trusted local Git database."""

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

MAX_FILE = 256_000
MAX_BYTES = 8_000_000
MAX_FILES = 800


@dataclass(frozen=True)
class Blob:
    oid: str
    size: int


class Repo:
    def __init__(self, path):
        self.path = Path(path).resolve()

    def git(self, *args, data=None):
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("GIT_", "OPENAI_", "GITHUB_", "LANGSMITH_"))
        }
        env.update(
            GIT_TERMINAL_PROMPT="0",
            GIT_NO_LAZY_FETCH="1",
            GIT_NO_REPLACE_OBJECTS="1",
            GIT_OPTIONAL_LOCKS="0",
        )
        proc = subprocess.run(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "core.fsmonitor=false",
                *args,
            ],
            cwd=self.path,
            env=env,
            input=data or b"",
            capture_output=True,
            timeout=30,
        )
        if proc.returncode:
            raise ValueError(
                f"Git {args[0]} failed. Check the revision and complete local history."
            )
        return proc.stdout

    def resolve(self, rev):
        if not re.fullmatch(r"HEAD|[0-9a-fA-F]{7,40}", rev):
            raise ValueError("Expected HEAD or a commit SHA")
        return (
            self.git("rev-parse", "--verify", "--end-of-options", rev + "^{commit}")
            .decode()
            .strip()
        )

    def parents(self, sha):
        header = self.git("cat-file", "commit", sha).split(b"\n\n", 1)[0]
        return [
            line[7:].decode()
            for line in header.splitlines()
            if line.startswith(b"parent ")
        ]

    def tree(self, sha):
        if not sha:
            return {}
        files = {}
        for entry in self.git("ls-tree", "-rlz", sha).split(b"\0"):
            if not entry:
                continue
            meta, path = entry.split(b"\t", 1)
            mode, _, oid, size = meta.split()
            if mode.startswith(b"100"):
                files[path.decode("utf8")] = Blob(oid.decode(), int(size))
        return files

    def read(self, blobs):
        if not blobs:
            return {}
        buf = self.git(
            "cat-file", "--batch", data="".join(b + "\n" for b in blobs).encode()
        )
        pos = 0
        result = {}
        for oid in blobs:
            end = buf.index(b"\n", pos)
            name, kind, size = buf[pos:end].decode().split()
            if name != oid or kind != "blob":
                raise ValueError("Invalid blob response")
            pos = end + 1
            result[oid] = buf[pos : pos + int(size)]
            pos += int(size) + 1
        return result

    def changed(self, old, new, lines):
        if old is None:
            return set(range(1, lines + 1))
        patch = self.git(
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--text",
            "--no-color",
            "-U0",
            old.oid,
            new.oid,
        )
        changed = set()
        for start, count in re.findall(
            rb"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", patch, re.M
        ):
            changed.update(range(int(start), int(start) + int(count or 1)))
        return changed
