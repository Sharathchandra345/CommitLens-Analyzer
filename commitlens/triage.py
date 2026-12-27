"""One optional model decision. No generated text can reach a review."""

import json
import os
import re
import secrets
from typing import Literal, TypedDict

from langchain.tools import tool
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict

from .review import safe

STRATEGIES = {
    "SEC-VERIFY": "failure",
    "SEC-PERMISSION": "failure",
    "SEC-LOG": "failure",
    "SEC-BIND": "caller",
    "SEC-PATH": "failure",
    "SEC-DECODE": "failure",
    "PY-SYNTAX": "compile",
    "PY-IMPORT": "caller",
    "PY-NULL-GUARD": "failure",
    "JSON-TYPE": "failure",
    "JSON-REQUIRED": "failure",
    "JSON-EXTRA": "failure",
    "JSON-LOOKUP": "failure",
    "JAVA-NULL": "failure",
    "JAVA-BOUND": "numeric",
    "PY-ZERO": "numeric",
    "PY-DEFAULT": "repeat",
    "PY-SILENT": "failure",
    "API-ARITY": "caller",
    "API-REMOVED": "caller",
    "KEYWORD-RENAME": "caller",
}


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    snapshot: str
    candidate: int
    test: int
    strategy: Literal["compile", "numeric", "repeat", "failure", "caller", "abstain"]


class State(TypedDict, total=False):
    risks: list
    cases: list
    decision: Decision
    priority: str
    steps: list[str]


def prioritize(review, model):
    """Return only a verified choice computed against frozen local evidence."""
    if not review.findings:
        return {}
    findings = tuple(review.findings[:8])
    tests = tuple(review.tests[:12])
    scope = (review.sha, review.parent)
    ticket = secrets.token_hex(12)

    @tool
    def related(candidate: int) -> dict:
        """Retrieve only direct caller and test evidence for a finding ID."""
        if not 0 <= candidate < len(findings):
            raise ValueError("Invalid candidate")
        f = findings[candidate]
        callers = {
            e.caller
            for e in review.impacts
            if e.path == f.path
            and e.previous == f.previous
            and (e.symbol == f.symbol or e.symbol.endswith("." + f.symbol))
        }
        if f.caller:
            callers.add(f.caller)
        return {
            "id": candidate,
            "callers": min(99, len(callers)),
            "tests": [i for i, t in enumerate(tests) if t in callers or t == f.path],
        }

    def risk(state):
        return {
            "risks": [
                {
                    "id": i,
                    "rule": f.rule,
                    "confidence": f.confidence,
                    "prior": f.previous,
                }
                for i, f in enumerate(findings)
                if f.rule in STRATEGIES
            ],
            "steps": ["risk"],
        }

    def impact(state):
        return {
            "cases": [
                related.invoke({"candidate": item["id"]}) for item in state["risks"]
            ],
            "steps": state["steps"] + ["impact"],
        }

    def decide(state):
        payload = json.dumps(
            {"snapshot": ticket, "risks": state["risks"], "impact": state["cases"]}
        )
        if len(payload) > 4096:
            raise ValueError("Budget")
        instructions = (
            "Choose the regression to test first. Weigh likelihood, blocked callers and available direct tests. "
            "Copy the snapshot ticket. Pick one candidate id and one of its test ids (-1 only if none). "
            "Use this strategy map or abstain: " + json.dumps(STRATEGIES)
        )
        result = model.invoke([("system", instructions), ("human", payload)])
        return {
            "decision": Decision.model_validate(result),
            "steps": state["steps"] + ["decide"],
        }

    def verify(state):
        d = state["decision"]
        rejected = {"steps": state["steps"] + ["abstain"]}
        if (
            d.snapshot != ticket
            or scope != (review.sha, review.parent)
            or not 0 <= d.candidate < len(findings)
        ):
            return rejected
        f = findings[d.candidate]
        if f not in review.findings or d.strategy != STRATEGIES.get(f.rule):
            return rejected
        options = related.invoke({"candidate": d.candidate})["tests"]
        if d.test not in (options or [-1]):
            return rejected
        if d.test != -1 and tests[d.test] not in review.tests:
            return rejected
        reason = f"Start with {f.rule} at `{safe(f.path)}:{f.line}`. {f.test}"
        if d.test != -1:
            reason += f" Run `{safe(tests[d.test])}` first."
        return {"priority": reason, "steps": state["steps"] + ["verify"]}

    graph = StateGraph(State)
    graph.add_sequence([risk, impact, decide, verify])
    graph.add_edge(START, "risk")
    graph.add_edge("verify", END)
    with tracing_context(enabled=False):
        return graph.compile().invoke({"steps": []}, config={"recursion_limit": 6})


def provider(model, key, **options):
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=model,
        api_key=key,
        base_url="https://api.openai.com/v1",
        timeout=20,
        max_retries=0,
        max_tokens=256,
        **options,
    ).with_structured_output(Decision, method="json_schema", strict=True)


def hosted(review, model):
    if any(f.rule.startswith("SEC-") for f in review.findings):
        review.limits.append("Security findings stay offline. Hosted triage skipped.")
        return
    if not review.findings:
        review.limits.append("No candidates for hosted triage.")
        return
    key = os.environ.get("OPENAI_API_KEY")
    if not key or not re.fullmatch("[A-Za-z0-9._-]{1,80}", model):
        review.limits.append(
            "Missing hosted credentials or invalid model. Offline only."
        )
        return
    try:
        with tracing_context(enabled=False):
            review.priority = prioritize(review, provider(model, key)).get(
                "priority", ""
            )
    except Exception:
        # Provider errors may contain request data. Do not log them.
        review.limits.append("Hosted triage failed. Offline only.")
        return
    if not review.priority:
        review.limits.append("Hosted triage abstained.")
