"""Fetch a trusted private branch without checking out pushed code."""

import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .github import publish
from .review import analyze


def fetch(repo, slug, branch):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]*", branch):
        raise ValueError("Invalid branch")
    repo.git("check-ref-format", "refs/heads/" + branch)
    ref = "refs/commitlens/" + slug + "/" + branch
    repo.git(
        "-c",
        "http.followRedirects=false",
        "-c",
        "protocol.allow=never",
        "-c",
        "protocol.https.allow=always",
        "fetch",
        "--no-tags",
        "--no-recurse-submodules",
        "--no-write-fetch-head",
        "--no-auto-maintenance",
        "https://github.com/" + slug + ".git",
        "refs/heads/" + branch + ":" + ref,
    )
    return repo.git("rev-parse", "--verify", ref + "^{commit}").decode().strip()


def members(repo, start, tip):
    if repo.git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("A full clone is required")
    tip = repo.resolve(tip)
    if start == "empty":
        spec = tip
    else:
        base = repo.resolve(start)
        if repo.git("merge-base", base, tip).decode().strip() != base:
            raise ValueError(
                "Non-fast-forward branch. Inspect history and choose a fresh clone and baseline."
            )
        spec = base + ".." + tip
    return repo.git("rev-list", "--reverse", "--topo-order", spec).decode().splitlines()


def process(repo, api, branch, start, limit, *, read_tip=fetch, send=publish):
    if not 1 <= limit <= 100:
        raise ValueError("Batch limit must be 1–100")
    directory = Path(repo.git("rev-parse", "--absolute-git-dir").decode().strip())
    key = api.slug + ":" + branch
    with closing(
        sqlite3.connect(directory / "commitlens-worker.sqlite", timeout=1)
    ) as db:
        db.execute("CREATE TABLE IF NOT EXISTS cursors (id TEXT PRIMARY KEY,tip TEXT)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS pending (id TEXT,sha TEXT,PRIMARY KEY(id,sha))"
        )
        db.execute("BEGIN IMMEDIATE")
        last = db.execute("SELECT tip FROM cursors WHERE id=?", (key,)).fetchone()
        if not last and not start:
            raise ValueError("First poll needs --start SHA or explicit --start empty")
        if not db.execute("SELECT 1 FROM pending WHERE id=?", (key,)).fetchone():
            tip = read_tip(repo, api.slug, branch)
            base = last[0] if last else start
            if tip != base:
                batch = members(repo, base, tip)
                db.executemany(
                    "INSERT INTO pending VALUES(?,?)", ((key, s) for s in batch)
                )
            db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?)", (key, tip))
        db.commit()
        count = 0
        for _ in range(limit):
            db.execute("BEGIN IMMEDIATE")
            entry = db.execute(
                "SELECT sha FROM pending WHERE id=? ORDER BY rowid LIMIT 1", (key,)
            ).fetchone()
            if not entry:
                db.commit()
                break
            sha = entry[0]
            urls = send(api, analyze(repo, sha))
            db.execute("DELETE FROM pending WHERE id=? AND sha=?", (key, sha))
            db.commit()
            print(sha, *urls, flush=True)
            count += 1
            if send is publish and count < limit:
                time.sleep(1)
        remaining = db.execute(
            "SELECT count(*) FROM pending WHERE id=?", (key,)
        ).fetchone()[0]
        print(f"Reviewed {count}, queued {remaining}.", flush=True)
        return count


def poll(repo, api, args):
    if args.interval and args.interval < 60:
        raise ValueError("Minimum interval is 60 seconds")
    while True:
        process(repo, api, args.branch, args.start, args.limit)
        if not args.interval:
            return
        time.sleep(args.interval)
