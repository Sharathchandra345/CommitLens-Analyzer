"""Private GitHub publication. Never retry a write without reconciliation."""

import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .presentation import inline_text
from .review import render


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class GitHub:
    def __init__(self, slug):
        if not re.fullmatch(r"[\w-]+/[\w.-]+", slug, re.ASCII) or slug.split("/")[
            1
        ] in (".", ".."):
            raise ValueError("Expected owner/repo")
        self.slug = slug
        self.token = os.environ.get("GITHUB_TOKEN")
        if not self.token:
            raise ValueError("Publishing requires GITHUB_TOKEN")
        self.http = build_opener(NoRedirect())
        meta = self.request("")
        if meta["full_name"].lower() != slug.lower() or meta["private"] is not True:
            raise ValueError("Expected a private repository")
        self.slug = meta["full_name"]

    def request(self, path, payload=None):
        req = Request(
            "https://api.github.com/repos/" + self.slug + path,
            data=json.dumps(payload).encode() if payload else None,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": "Bearer " + self.token,
                "X-GitHub-Api-Version": "2026-03-10",
                "Content-Type": "application/json",
                "User-Agent": "CommitLens",
            },
        )
        for attempt in range(3):
            try:
                with self.http.open(req, timeout=20) as response:
                    return json.load(response)
            except HTTPError as exc:
                delay = int(exc.headers.get("Retry-After", 2**attempt))
                limited = exc.code == 403 and (
                    "Retry-After" in exc.headers
                    or exc.headers.get("X-RateLimit-Remaining") == "0"
                )
                if limited and "X-RateLimit-Reset" in exc.headers:
                    delay = max(
                        delay,
                        int(exc.headers["X-RateLimit-Reset"]) - int(time.time()) + 1,
                    )
                if (
                    payload
                    or (not limited and exc.code not in (429, 500, 502, 503, 504))
                    or attempt == 2
                    or delay > 30
                ):
                    raise ValueError(
                        f"GitHub HTTP {exc.code}. Check permissions or rate limit before resuming."
                    ) from None
            except (URLError, TimeoutError, OSError):
                if payload or attempt == 2:
                    raise ValueError(
                        "GitHub unreachable. Verify comments before resuming."
                    ) from None
                delay = 2**attempt
            time.sleep(delay)


def position(patch, line):
    """Count from the first hunk, including subsequent hunk headers."""
    n = None
    pos = -1
    for row in patch.split("\n"):
        header = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", row)
        if header:
            n = int(header[1])
        if n is None:
            continue
        pos += 1
        if row.startswith("+") and n == line:
            return pos
        if row.startswith((" ", "+")):
            n += 1
    return None


def publish(api, r):
    base = f"/commits/{r.sha}"
    remote = api.request(base)
    if remote["sha"] != r.sha:
        raise ValueError("Unexpected remote SHA")
    endpoint = base + "/comments"
    key = f"<!-- commitlens:{api.slug.lower()}:{r.sha}:"
    existing = {}
    for page in range(1, 101):
        comments = api.request(f"{endpoint}?per_page=100&page={page}")
        for c in comments:
            if c["commit_id"] == r.sha:
                existing[c["body"].split("\n", 1)[0]] = c
        if len(comments) < 100:
            break
    else:
        raise ValueError("Comment pagination budget exhausted")

    def ensure(role, body, **anchor):
        marker = key + role + " -->"
        c = existing.get(marker)
        if not c:
            c = api.request(endpoint, {"body": marker + "\n" + body, **anchor})
        if c["commit_id"] != r.sha:
            raise ValueError("Comment SHA mismatch")
        return c

    summary = ensure("summary", render(r, api.slug))
    urls = [summary["html_url"]]
    patches = {f["filename"]: f.get("patch", "") for f in remote.get("files", [])}
    for f in r.findings:
        if f.previous or f.confidence != "high" or len(remote["parents"]) > 1:
            continue
        idx = position(patches.get(f.path) or "", f.line)
        if not idx:
            continue
        inline = ensure(
            "inline",
            inline_text(f, summary["html_url"]),
            path=f.path,
            position=idx,
        )
        if (
            inline.get("path") != f.path
            or inline.get("position") != idx
            or inline.get("line") not in (None, f.line)
        ):
            raise ValueError(
                "GitHub returned a different anchor. Inspect the remote comment."
            )
        urls.append(inline["html_url"])
        break
    return urls
