"""Narrow order comparisons, never inferring actual isolation or durability."""

import ast
import hashlib
import re

from .review import Evidence

WRITES = {
    "save",
    "create",
    "insert",
    "update",
    "delete",
    "reserve",
    "debit",
    "credit",
    "write",
    "persist",
    "add",
    "remove",
}
STEPS = WRITES | {
    "record",
    "validate",
    "verify",
    "approve",
    "check",
    "assign",
    "link",
    "register",
    "require",
}


def transaction(body, args, connections):
    # Require exactly two operations and one explicit commit, on one parameter.
    if len(body) != 3:
        return
    calls = []
    for stmt in body:
        if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
            return
        call = stmt.value
        if not isinstance(call.func, ast.Attribute) or not isinstance(
            call.func.value, ast.Name
        ):
            return
        if call.keywords or any(
            not isinstance(n, (ast.Name, ast.Constant, ast.Tuple, ast.Load))
            for a in call.args
            for n in ast.walk(a)
        ):
            return
        calls.append(call)
    receiver = calls[0].func.value.id
    if any(c.func.value.id != receiver for c in calls):
        return
    param = next((a for a in args if a.arg == receiver), None)
    if not param:
        return
    positions = [
        i for i, c in enumerate(calls) if c.func.attr == "commit" and not c.args
    ]
    if positions not in ([1], [2]):
        return
    pos = positions[0]
    commit = calls.pop(pos)
    first, second = calls

    def parameters(c):
        return {n.id for a in c.args for n in ast.walk(a) if isinstance(n, ast.Name)}

    if (
        not parameters(first)
        & parameters(second)
        & {a.arg for a in args if a.arg != receiver}
    ):
        return
    if first.func.attr == second.func.attr == "execute":
        if receiver not in connections:
            return
        for c in calls:
            query = c.args[0]
            if (
                not isinstance(query, ast.Constant)
                or not isinstance(query.value, str)
                or not re.match(
                    r"\s*(INSERT|UPDATE|DELETE|REPLACE)\b", query.value, re.I
                )
            ):
                return
    elif (
        first.func.attr.split("_")[0] not in WRITES
        or second.func.attr.split("_")[0] not in STEPS
    ):
        return
    digest = hashlib.sha256(
        ast.dump(ast.Module(body=calls, type_ignores=[])).encode()
    ).hexdigest()
    return [digest, pos, first.lineno, second.lineno, commit.lineno]


def order_change(old, new, path):
    if not old or not new or old[0] != new[0] or (old[1], new[1]) != (2, 1):
        return
    return (
        path,
        new[4],
        (
            Evidence("Former second step", path, old[3], True),
            Evidence("Former commit", path, old[4], True),
            Evidence("First write candidate", path, new[2]),
            Evidence("Now after commit", path, new[3]),
        ),
    )
