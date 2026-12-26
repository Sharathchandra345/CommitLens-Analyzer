import argparse
import json
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

from .github import GitHub, publish
from .repository import Repo
from .review import analyze, render


def demo():
    with tempfile.TemporaryDirectory() as directory:
        repo = Repo(directory)
        repo.git("init", "-q")
        for divisor in (2, 0):
            Path(directory, "stats.py").write_text(
                f"def mean(total):\n    return total / {divisor}\n"
            )
            repo.git("add", "stats.py")
            repo.git(
                "-c",
                "user.name=Demo",
                "-c",
                "user.email=demo@example.invalid",
                "commit",
                "--no-gpg-sign",
                "-qm",
                "Change divisor",
            )
        return analyze(repo)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="commitlens")
    subs = parser.add_subparsers(dest="cmd", required=True)
    subs.add_parser("demo")
    review = subs.add_parser("review")
    review.add_argument("rev", nargs="?", default="HEAD")
    review.add_argument("--repo", default=".")
    review.add_argument("--json", action="store_true")
    review.add_argument("--publish", metavar="OWNER/REPO")
    review.add_argument("--allow-hosted-triage", metavar="MODEL")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "demo":
            print(render(demo()))
            return 0
        result = analyze(Repo(args.repo), args.rev)
        if args.allow_hosted_triage:
            try:
                from .triage import hosted

                hosted(result, args.allow_hosted_triage)
            except ImportError:
                result.limits.append("Hosted triage unavailable. Install the ai extra.")
        if args.publish:
            print(*publish(GitHub(args.publish), result), sep="\n")
        else:
            print(json.dumps(asdict(result), indent=2) if args.json else render(result))
        return 0
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
