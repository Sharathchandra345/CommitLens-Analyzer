"""Turn rule-specific evidence into a short decision and a reproducible check."""

from dataclasses import replace

from .review import link, safe

# Severity reflects consequence. Confidence reflects how the fact was established.
GUIDE = {
    "PY-SYNTAX": (
        "high",
        "Module cannot load",
        "An import on this interpreter will fail.",
        "Correct the syntax at or before the parser location.",
    ),
    "PY-IMPORT": (
        "high",
        "Import may fail",
        "If the local module supplies this import, startup can fail.",
        "Restore the export or migrate the import and its uses together.",
    ),
    "PY-NULL-GUARD": (
        "medium",
        "Missing input lost its fallback",
        "A missing value can now raise instead of returning the fallback.",
        "Restore the guard or normalize the value before its first use.",
    ),
    "PY-ZERO": (
        "high",
        "Numeric operation can fail",
        "The affected branch can abort its caller.",
        "Use the intended denominator and handle zero explicitly.",
    ),
    "PY-DEFAULT": (
        "medium",
        "Calls can share mutable state",
        "Omitting the argument can expose earlier results.",
        "Default to None and allocate a collection inside the function.",
    ),
    "PY-SILENT": (
        "medium",
        "Unexpected failure becomes invisible",
        "Callers may proceed after a failed operation.",
        "Catch the expected exception and return an explicit error or re-raise.",
    ),
    "API-REMOVED": (
        "high",
        "Caller still uses the removed API",
        "This path can fail to resolve the symbol.",
        "Migrate the linked call or keep a compatibility wrapper.",
    ),
    "API-ARITY": (
        "high",
        "Caller and signature disagree",
        "If this target resolves as shown, the call fails.",
        "Update the argument list or restore a compatible default or overload.",
    ),
    "KEYWORD-RENAME": (
        "high",
        "Caller uses the old keyword",
        "Python can reject this call before entering the function.",
        "Rename the keyword at the caller or support the old spelling during migration.",
    ),
    "JAVA-BOUND": (
        "high",
        "Loop reads past the array",
        "Reaching the final iteration can abort the operation.",
        "Stop before the array length.",
    ),
    "JAVA-NULL": (
        "medium",
        "Guard permits a null access",
        "Null input can terminate the operation.",
        "Short-circuit before the instance access or return early for null.",
    ),
    "JSON-REQUIRED": (
        "medium",
        "Payload lacks a required field",
        "The linked validator can reject the existing request.",
        "Populate the field before enforcing it, or keep it optional during migration.",
    ),
    "JSON-TYPE": (
        "medium",
        "Payload no longer fits the field type",
        "The consumer can reject previously valid data.",
        "Convert the producer first or retain the compatible type.",
    ),
    "JSON-EXTRA": (
        "medium",
        "Existing payload contains a forbidden field",
        "The consumer can reject previously valid data.",
        "Retain the property until existing producers stop sending it.",
    ),
    "JSON-LOOKUP": (
        "medium",
        "Reader still expects the old structure",
        "Loading this file can fail before initialization completes.",
        "Migrate the indexed path and the configuration in the same change.",
    ),
}
ORDER = ("critical", "high", "medium", "low")


def prepare(findings):
    result = []
    seen = set()
    for f in findings:
        key = (f.rule, f.path, f.line, f.symbol, f.caller, f.call_line, f.previous)
        if key in seen:
            continue
        seen.add(key)
        if f.rule in GUIDE:
            severity, title, condition, fix = GUIDE[f.rule]
            test = f.test
            if f.rule in {"API-ARITY", "API-REMOVED", "KEYWORD-RENAME"}:
                test = "Run the linked caller with its pre-change arguments and assert the expected result."
            if f.rule == "JAVA-BOUND":
                test = "Assert the empty and one-element cases complete with the expected totals."
            f = replace(
                f,
                severity=severity,
                title=title,
                condition=condition,
                fix=fix,
                test=test,
            )
        result.append(f)
    return sorted(
        result,
        key=lambda f: (
            ORDER.index(f.severity),
            not f.rule.startswith("SEC-"),
            f.confidence != "high",
            f.path,
            f.line,
        ),
    )


def inline_text(f, url):
    return f"**CommitLens · {f.severity} severity · {f.confidence} confidence**  \n{f.title or f.rule}. {f.fix or f.test} [Evidence and regression check]({url})"


def details(r, f, slug):
    location = link(f.path, f.line, r.parent if f.previous else r.sha, slug)
    proof = [
        ("Parent " if f.previous else "") + location + " · `" + safe(f.symbol) + "`"
    ]
    if f.prior_line:
        proof.append("Previous guard " + link(f.path, f.prior_line, r.parent, slug))
    for e in f.evidence:
        proof.append(
            e.role + " " + link(e.path, e.line, r.parent if e.parent else r.sha, slug)
        )
    if f.caller:
        proof.append("Caller " + link(f.caller, f.call_line, r.sha, slug))
    if f.payload:
        proof.append("Payload " + link(f.payload, 1, r.sha, slug))
    if f.rule.startswith("SEC-"):
        route = list(dict.fromkeys(proof[1:]))
        if f.rule == "SEC-GATE":
            route.insert(1, "Current OR " + location)
        elif f.rule == "SEC-ORDER" and route:
            route.insert(-1, "Commit " + location)
        elif route:
            route.append("Operation " + location)
        facts = " → ".join(route) if route else location
        return [
            f"#### {f.severity.upper()} · {f.title}",
            f"`{f.rule}` · {f.confidence} confidence · `{safe(f.symbol)}`",
            "",
            facts,
            "",
            "**New static evidence** — " + f.risk,
            "",
            "**Potential impact** — " + f.condition,
            "",
            f"- **Fix** — {f.fix}",
            f"- **Regression test** — {f.test}",
        ]
    return [
        f"#### {f.severity.upper()} · {f.title or f.rule}",
        f"`{f.rule}` · {f.confidence} confidence · " + " · ".join(proof),
        "",
        f"{f.risk} {f.condition}".strip(),
        "",
        f"- **Fix** — {f.fix}",
        f"- **Regression test** — {f.test}",
    ]


def markdown(r, slug=None):
    findings = prepare(r.findings)
    head = f"### CommitLens · `{r.sha[:12]}`"
    if not findings:
        supported = any(p.endswith((".py", ".java", ".json")) for p in r.files)
        state = "No new rule matches" if supported else "No supported source changes"
        head += " · " + state
    out = [head]
    if r.priority:
        out += ["", "**Hosted triage** · " + r.priority]
    cards = {}
    for f in findings:
        cards.setdefault((f.rule, f.path, f.line, f.symbol), f)
    for f in list(cards.values())[:3]:
        out += ["", *details(r, f, slug)]
    if len(findings) > min(3, len(cards)):
        out += [
            "",
            f"{len(findings)} evidence records in local JSON. Showing up to three distinct locations.",
        ]
    if not findings and r.impacts:
        e = r.impacts[0]
        out += [
            "",
            f"**First affected caller to check** · `{safe(e.symbol)}` {link(e.path, e.line, r.parent if e.previous else r.sha, slug)} → {link(e.caller, e.call_line, r.sha, slug)}",
        ]
    if r.tests:
        out += [
            "",
            "**Candidate tests** · "
            + ", ".join("`" + safe(p) + "`" for p in r.tests[:3]),
        ]
    limits = [s for s in r.limits if not s.startswith("Static call candidates")]
    if limits:
        out += ["", "**Scope** · " + " ".join(dict.fromkeys(limits))]
    out += [
        "",
        f"Static review · {len(r.files)} file{'s' if len(r.files) != 1 else ''} · compared with `{(r.parent or 'empty tree')[:12]}` · no execution",
    ]
    return "\n".join(out)
