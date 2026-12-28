"""Compare small Java Boolean contracts. Never infer a runtime policy from a name."""

import re
from collections import Counter, defaultdict

from .java_checks import field, text, unwrap
from .review import Evidence, Finding


def single(node):
    if node and node.named_child_count == 1:
        return unwrap(node.named_children[0])


def predicate(method, symbol):
    if text(field(method, "type")) != "boolean":
        return
    owner, _, name = symbol.rpartition(".")
    if not re.match(
        r"(?:can|may|hasPermission|isAllowed|isAuthorized)(?:[A-Z]|$)", name
    ):
        return
    modifiers = next((n for n in method.named_children if n.type == "modifiers"), None)
    if not modifiers or not any(n.type == "static" for n in modifiers.children):
        return
    params = field(method, "parameters").named_children
    if len(params) != 2 or any(text(field(p, "type")) != "boolean" for p in params):
        return
    stmt = single(field(method, "body"))
    if not stmt or stmt.type != "return_statement":
        return
    expr = single(stmt)
    if not expr or expr.type != "binary_expression":
        return
    op = field(expr, "operator")
    names = [text(field(p, "name")) for p in params]
    if (
        len(set(names)) != 2
        or [text(field(expr, k)) for k in ("left", "right")] != names
    ):
        return
    if text(op) in {"&&", "||"}:
        return [
            symbol,
            names,
            text(op),
            op.start_point.row + 1,
            owner.endswith(("Gate", "Policy", "Permission", "Access")),
        ]


def guarded_call(method, package, imports):
    """Require a direct positive condition and an immediate invocation in its body."""
    body = field(method, "body")
    if not body or not body.named_child_count:
        return
    stmt = body.named_children[0]
    if stmt.type != "if_statement" or field(stmt, "alternative"):
        return
    condition = field(stmt, "condition")
    if not condition or condition.type != "method_invocation":
        return
    obj = field(condition, "object")
    if not obj or obj.type != "identifier" or not text(obj)[:1].isupper():
        return
    params = field(method, "parameters").named_children
    booleans = {
        text(field(p, "name")) for p in params if text(field(p, "type")) == "boolean"
    }
    if any(text(field(p, "name")) == text(obj) for p in params):
        return
    args = field(condition, "arguments").named_children
    if len(args) != 2 or len({text(a) for a in args} & booleans) != 2:
        return
    effect = field(stmt, "consequence")
    if effect and effect.type == "block" and effect.named_child_count:
        effect = effect.named_children[0]
    if not effect or effect.type != "expression_statement":
        return
    call = single(effect)
    if not call or call.type != "method_invocation":
        return
    target = (
        imports.get(text(obj), package + text(obj))
        + "."
        + text(field(condition, "name"))
    )
    return [target, condition.start_point.row + 1, call.start_point.row + 1]


def snapshot(tree, index, key):
    definitions = Counter()
    predicates = {}
    guards = defaultdict(list)
    for path, blob in tree.items():
        if not path.endswith(".java"):
            continue
        item = index.get(key(path, blob))
        if not item:
            continue
        definitions.update(d[0] for d in item[1])
        for symbol, names, op, line, policy in item[3][1]:
            predicates[symbol] = (path, names, op, line, policy)
        if not path.endswith(("Test.java", "Tests.java")):
            for target, branch, call in item[3][2]:
                guards[target].append((path, branch, call))
    return {s: v for s, v in predicates.items() if definitions[s] == 1}, guards


def compare(before, after, index, review, key):
    old, _ = snapshot(before, index, key)
    new, guards = snapshot(after, index, key)
    for symbol, (path, params, op, line, policy) in new.items():
        if op != "||" or symbol not in old or old[symbol][:3] != (path, params, "&&"):
            continue
        callers = [
            (src, branch, call)
            for src, branch, call in guards[symbol]
            if src != path and before.get(src) == after[src]
        ]
        if not callers and not policy:
            continue
        proof = [Evidence("Prior AND", path, old[symbol][3], True)]
        if callers:
            src, branch, call = sorted(callers)[0]
            proof.extend(
                [Evidence("Guard", src, branch), Evidence("Guarded call", src, call)]
            )
        review.findings.append(
            Finding(
                "SEC-GATE",
                path,
                line,
                symbol,
                "The same two Boolean parameters now use OR. Both mixed input pairs changed from false to true.",
                "Check all four input pairs. For a two-condition policy, assert both mixed cases are denied.",
                "medium",
                severity="high" if callers else "medium",
                title="Either condition now passes the gate",
                condition=(
                    "If both conditions are required, the linked call may now run with one missing."
                    if callers
                    else "If this gate enforces both requirements, either one alone now suffices. No guarded caller was established."
                ),
                fix="Confirm the policy. Restore AND if both conditions are mandatory.",
                evidence=tuple(proof),
            )
        )
