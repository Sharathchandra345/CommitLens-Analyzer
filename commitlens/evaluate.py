"""Synthetic, labeled Git histories. Nothing from the current repository is read."""

import argparse
import json
import math
import os
import statistics
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .repository import Repo
from .review import analyze


@dataclass(frozen=True)
class Case:
    name: str
    change: str | None
    expected: str = ""
    line: int = 1
    call: str = "f(2)"
    test: bool = True
    java: bool = False


CASES = (
    Case("zero", "def f(x):\n    return x / 0", "PY-ZERO", 2),
    Case("syntax", "def f(x):\n    return (x +", "PY-SYNTAX", 2, test=False),
    Case(
        "shared", "def f(x, log=[]):\n    log.append(x)\n    return log", "PY-DEFAULT"
    ),
    Case(
        "swallowed",
        "def f(x):\n    try: return x.read()\n    except Exception: pass",
        "PY-SILENT",
        3,
    ),
    Case("required", "def f(x,y): return x+y", "API-ARITY"),
    Case("removed", None, "API-REMOVED"),
    Case("renamed", "def other(x): return x", "API-REMOVED"),
    Case(
        "java-required",
        "static int f(int x,int y){return x+y;}",
        "API-ARITY",
        java=True,
    ),
    Case("keyword-rename", "def f(y): return y", "KEYWORD-RENAME", call="f(x=2)"),
    Case("semantic-sign", "def f(x): return -x", "WRONG-SIGN"),
    Case("safe-default", "def f(x,y=0): return x+y"),
    Case("read-only-default", "def f(x, opts=[]): return x+len(opts)"),
    Case("doc-only", "# Document identity\ndef f(x): return x", test=False),
    Case("compatible", "def f(x): return x+0"),
    Case("java-compatible", "static int f(int x){return x+0;}", java=True),
    Case(
        "java-overload",
        "static int f(int x){return x;} static int f(int x,int y){return x+y;}",
        test=False,
        java=True,
    ),
)


def measure(case):
    with tempfile.TemporaryDirectory() as directory:
        repo = Repo(directory)
        repo.git("init", "-q")
        target = "Calc.java" if case.java else "lib.py"
        test = "FlowTest.java" if case.java else "test_flow.py"
        base = "static int f(int x){return x;}" if case.java else "def f(x): return x"
        caller = (
            "class FlowTest { void check(){ assert Calc.f(2)==2; } }"
            if case.java
            else "from lib import f\ndef test_flow(): assert " + case.call + " == 2"
        )
        Path(directory, test).write_text(caller, encoding="utf8")
        for body in [base, case.change]:
            source = Path(directory, target)
            if body is None:
                source.unlink()
            else:
                source.write_text(
                    "class Calc { " + body + " }" if case.java else body,
                    encoding="utf8",
                )
            repo.git("add", "-A")
            repo.git(
                "-c",
                "user.name=Benchmark",
                "-c",
                "user.email=fixture@example.invalid",
                "commit",
                "--no-gpg-sign",
                "-qm",
                case.name,
            )
        timings = []
        for _ in range(2):
            start = time.perf_counter()
            r = analyze(repo)
            timings.append(round((time.perf_counter() - start) * 1000, 1))
        hits = [
            f
            for f in r.findings
            if (f.rule, f.path, f.line, f.previous)
            == (case.expected, target, case.line, case.expected == "API-REMOVED")
        ]
        return {
            "name": case.name,
            "expected": case.expected,
            "reported": [f.rule for f in r.findings],
            "hit": bool(hits),
            "expected_test": case.test,
            "selected": test in r.tests,
            "cold_ms": timings[0],
            "warm_ms": timings[1],
        }


def summarize(rows):
    tp = sum(r["hit"] for r in rows)
    fp = sum(len(r["reported"]) for r in rows) - tp
    fn = sum(bool(r["expected"]) for r in rows) - tp
    test_hits = sum(r["expected_test"] and r["selected"] for r in rows)
    test_expected = sum(r["expected_test"] for r in rows)
    test_extra = sum(not r["expected_test"] and r["selected"] for r in rows)
    stats = {
        "cases": len(rows),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(tp / max(1, tp + fp), 3),
        "recall": round(tp / max(1, tp + fn), 3),
        "test_hits": test_hits,
        "test_expected": test_expected,
        "test_extra": test_extra,
    }
    for field in ("cold_ms", "warm_ms"):
        values = sorted(r[field] for r in rows)
        stats[field] = {
            "median": round(statistics.median(values), 1),
            "p95": values[math.ceil(0.95 * len(values)) - 1],
        }
    return stats


def exact(outputs, reference_outputs):
    return {
        "key": "matching_rules",
        "score": int(outputs["rules"] == reference_outputs["rules"]),
    }


def upload_fixture_results(client, rows):
    """Upload anonymous rule sets only. No repository text, paths, models or credentials."""
    from uuid import uuid4

    name = "commitlens-synthetic-" + uuid4().hex[:12]
    dataset = client.create_dataset(
        dataset_name=name, description="Synthetic rule checks"
    )
    by_id = {r["name"]: r["reported"] for r in rows}
    client.create_examples(
        dataset_id=dataset.id,
        examples=[
            {
                "inputs": {"fixture": r["name"]},
                "outputs": {"rules": [r["expected"]] if r["expected"] else []},
            }
            for r in rows
        ],
    )

    def replay(inputs):
        return {"rules": by_id[inputs["fixture"]]}

    return client.evaluate(
        replay,
        data=dataset.id,
        evaluators=[exact],
        experiment_prefix="commitlens-offline",
        max_concurrency=1,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upload-synthetic-to-langsmith", action="store_true")
    args = parser.parse_args()
    rows = [measure(c) for c in CASES]
    print(json.dumps({"summary": summarize(rows), "cases": rows}, indent=2))
    if args.upload_synthetic_to_langsmith:
        if not os.environ.get("LANGSMITH_API_KEY"):
            parser.error("Missing LANGSMITH_API_KEY")
        from langsmith import Client, tracing_context

        with tracing_context(enabled=True):
            upload_fixture_results(Client(), rows)


if __name__ == "__main__":
    main()
