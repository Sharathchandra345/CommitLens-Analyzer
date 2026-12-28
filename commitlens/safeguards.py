"""Defensive policy checks on trusted source snapshots. No execution or probing.

Keep only symbolic facts: locations, API identities, argument positions and
hashes for parent comparison. Never save source strings or environment values.
"""

import ast
import hashlib
import re
from collections import defaultdict

from .review import Evidence, Finding
from .transactions import order_change, transaction

# Title, observed consequence, prerequisite/impact, remedy, safe test.
POLICY = {
    "SEC-ORDER": (
        "Commit moved ahead of a related operation",
        "The same receiver now commits between two previously consecutive calls. Only their order changed.",
        "If commit persists the first write, failure of the later call can leave a partial update.",
        "Keep both operations inside the intended transaction. Confirm the receiver’s rollback behavior.",
        "Make the second call fail in a test double and assert no commit occurred. Check the success order too.",
    ),
    "SEC-VERIFY": (
        "HTTP client disables certificate verification",
        "Requests now receives an explicit false verification flag.",
        "On HTTPS, the client can accept an unauthenticated peer. Responses and credentials may be exposed.",
        "Remove the override. Configure a trusted CA bundle for private issuers.",
        "Use a mock transport and assert verification is enabled with the expected trust store.",
    ),
    "SEC-PERMISSION": (
        "Permission check removed before the same operation",
        "The parent rejected a failed permission check. The remaining function body is unchanged.",
        "If no upstream policy replaces it, a caller without permission may reach the operation.",
        "Restore the deny branch or enforce the equivalent policy at a documented boundary.",
        "Use a denied test principal and a spy. Assert denial and zero operation calls, then test the allowed path.",
    ),
    "SEC-LOG": (
        "Sensitive value reaches logging",
        "A value identified as sensitive now flows to a logging call without a visible redaction step.",
        "If emitted, the record can expose the value to log readers and downstream storage.",
        "Log a non-sensitive event ID instead. Restrict access and rotate any credential confirmed exposed.",
        "Capture logs using a synthetic marker and assert it is absent after formatting.",
    ),
    "SEC-BIND": (
        "External value enters SQL text",
        "A parameter marked untrusted is interpolated into the statement passed to an SQLite execute call.",
        "If this input is user-controlled, it can change query meaning and compromise record isolation.",
        "Keep statement text constant and pass values separately using SQLite placeholders.",
        "Use a recording cursor with two benign names. Assert identical statement text and different bound values.",
    ),
    "SEC-DECODE": (
        "Untrusted input passed to pickle",
        "The decoder receives a value marked untrusted without a trust check in the observed path.",
        "If an external party supplies the bytes, deserialization can execute code in the worker.",
        "Replace pickle with a data-only format and validate the decoded structure.",
        "Pass an ordinary invalid record to the new parser and assert rejection without calling pickle.",
    ),
    "SEC-PATH": (
        "Untrusted name reaches a file read",
        "A path segment marked untrusted is joined to a base directory and read directly.",
        "If callers choose that segment, the base directory alone does not confine the read.",
        "Map permitted IDs to known files. Enforce resolved containment and a symlink policy before access.",
        "Use a temporary directory and an unknown ID. Assert rejection before any file is opened.",
    ),
}


def qualified(node, imports):
    if isinstance(node, ast.Name):
        return imports.get(node.id, "")
    if isinstance(node, ast.Attribute):
        base = qualified(node.value, imports)
        return base + "." + node.attr if base else ""
    return ""


def label(param, imports):
    ann = param.annotation
    if (
        isinstance(ann, ast.Subscript)
        and qualified(ann.value, imports)
        in {"typing.Annotated", "typing_extensions.Annotated"}
        and isinstance(ann.slice, ast.Tuple)
    ):
        for tag in ann.slice.elts[1:]:
            if isinstance(tag, ast.Constant) and tag.value in (
                "untrusted",
                "sensitive",
            ):
                return tag.value


def fingerprint(body):
    return hashlib.sha256(
        ast.dump(ast.Module(body=body, type_ignores=[])).encode()
    ).hexdigest()


def guard_line(body):
    if len(body) < 2:
        return
    first = body[0]
    if not isinstance(first, ast.If) or first.orelse or len(first.body) != 1:
        return
    test, deny = first.test, first.body[0]
    if not isinstance(test, ast.UnaryOp) or not isinstance(test.op, ast.Not):
        return
    check = test.operand
    if not isinstance(check, ast.Call):
        return
    func = check.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    if name not in {"has_permission", "has_perm", "is_authorized"}:
        return
    if not isinstance(deny, ast.Raise):
        return
    error = deny.exc.func if isinstance(deny.exc, ast.Call) else deny.exc
    if isinstance(error, ast.Name) and error.id == "PermissionError":
        return first.lineno


def secret_source(node, imports):
    key = None
    if (
        isinstance(node, ast.Call)
        and qualified(node.func, imports) in {"os.getenv", "os.environ.get"}
        and node.args
    ):
        key = node.args[0]
    if (
        isinstance(node, ast.Subscript)
        and qualified(node.value, imports) == "os.environ"
    ):
        key = node.slice
    return (
        isinstance(key, ast.Constant)
        and isinstance(key.value, str)
        and re.search(
            r"(?:^|_)(?:TOKEN|PASSWORD|SECRET|API_KEY|PRIVATE_KEY)$", key.value, re.I
        )
    )


def expression(node, values, imports):
    if isinstance(node, ast.Name):
        return values.get(node.id)
    if secret_source(node, imports):
        return ["sensitive", node.lineno]
    if isinstance(node, ast.JoinedStr):
        parts = [x for x in node.values if isinstance(x, ast.FormattedValue)]
        if len(parts) == 1:
            return expression(parts[0].value, values, imports)
    return None


def paths(body, values, sql, names):
    """Keep opposite branches separate. Never guess through an opaque predicate."""
    # Limit the number of visited forks across the function, not per path.
    remaining = 7
    params = {name: i for i, name in enumerate(values)}

    def walk(stmts, state, cursors, facts, route):
        nonlocal remaining
        for i, stmt in enumerate(stmts):
            choice = isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.IfExp)
            if isinstance(stmt, ast.If) or choice:
                if not remaining:
                    return
                remaining -= 1
                branch = stmt.value if choice else stmt
                test = branch.test
                invert = isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not)
                if invert:
                    test = test.operand
                if (
                    not isinstance(test, ast.Name)
                    or test.id not in params
                    or test.id in facts
                    and facts[test.id] is None
                ):
                    return
                for take, block in [(True, branch.body), (False, branch.orelse)]:
                    truth = take != invert
                    if test.id in facts and facts[test.id] != truth:
                        continue
                    if choice:
                        block = [
                            ast.copy_location(
                                ast.Assign(targets=stmt.targets, value=block), stmt
                            )
                        ]
                    arm = [
                        "Then" if take else "Else",
                        branch.lineno,
                        params[test.id],
                        truth,
                    ]
                    yield from walk(
                        block + stmts[i + 1 :],
                        state.copy(),
                        cursors.copy(),
                        {**facts, test.id: truth},
                        route + [arm],
                    )
                return
            if isinstance(stmt, ast.Pass):
                continue
            if not isinstance(stmt, (ast.Return, ast.Expr, ast.Assign)):
                return
            node = stmt.value
            if node and any(isinstance(n, ast.NamedExpr) for n in ast.walk(node)):
                return
            yield node, state, cursors, route
            if isinstance(stmt, ast.Return):
                return
            if isinstance(stmt, ast.Assign):
                if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
                    return
                dest = stmt.targets[0].id
                facts[dest] = None
                cursors.discard(dest)
                value = expression(node, state, names)
                if value and value[1] != stmt.lineno:
                    value = [*value[:2], ["Binding", stmt.lineno]]
                state[dest] = value

    yield from walk(body, values, sql, {}, [])


def collect(node, values, sql, names, route, record):
    def trace(arg):
        value = expression(arg, values, names)
        return [*value[:2], *route, *value[2:]] if value else None

    if isinstance(node, ast.Call):
        target = qualified(node.func, names)
        if target in {
            "requests.get",
            "requests.post",
            "requests.put",
            "requests.patch",
            "requests.delete",
            "requests.request",
            "requests.head",
        } and not (
            node.args
            and isinstance(node.args[0], ast.Constant)
            and str(node.args[0].value).startswith("http://")
        ):
            for kw in node.keywords:
                if (
                    kw.arg == "verify"
                    and isinstance(kw.value, ast.Constant)
                    and kw.value.value is False
                ):
                    record["checks"].append(["SEC-VERIFY", kw.lineno, None])
        if target in {
            "logging.debug",
            "logging.info",
            "logging.warning",
            "logging.error",
            "logging.critical",
            "logging.exception",
        }:
            for arg in node.args:
                origin = trace(arg)
                if origin:
                    record["checks"].append(["SEC-LOG", node.lineno, origin])
        if target == "pickle.loads" and node.args:
            origin = trace(node.args[0])
            if origin:
                record["checks"].append(["SEC-DECODE", node.lineno, origin])
        if isinstance(node.func, ast.Attribute):
            obj = node.func.value
            if (
                node.func.attr == "execute"
                and isinstance(obj, ast.Name)
                and obj.id in sql
                and node.args
                and isinstance(node.args[0], ast.JoinedStr)
            ):
                origin = trace(node.args[0])
                if origin:
                    record["checks"].append(["SEC-BIND", node.lineno, origin])
            if (
                node.func.attr in {"read_text", "read_bytes"}
                and isinstance(obj, ast.BinOp)
                and isinstance(obj.op, ast.Div)
                and isinstance(obj.left, ast.Call)
                and qualified(obj.left.func, names) == "pathlib.Path"
            ):
                origin = trace(obj.right)
                if origin:
                    record["checks"].append(["SEC-PATH", node.lineno, origin])
        if (
            target
            and len(node.args) <= 16
            and not node.keywords
            and not any(isinstance(a, ast.Starred) for a in node.args)
        ):
            known = [
                [i, bool(arg.value)]
                for i, arg in enumerate(node.args)
                if isinstance(arg, ast.Constant)
            ]
            for pos, arg in enumerate(node.args):
                origin = trace(arg)
                if origin and isinstance(origin[0], str):
                    record["calls"].append(
                        [target, node.lineno, pos, origin, known, len(node.args)]
                    )


def witnesses(origin, path):
    return tuple(Evidence(role, path, line) for role, line, *_ in origin[2:])


def bindings(tree, imports):
    """Extract bounded path facts for undecorated module functions."""
    # A module-level reassignment can replace a library or imported helper.
    shadowed = {
        n.name
        for n in tree.body
        if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for stmt in tree.body:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            shadowed.update(
                n.id
                for n in ast.walk(stmt)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
            )
        if isinstance(stmt, ast.ImportFrom) and any(a.name == "*" for a in stmt.names):
            return
    imports = {k: v for k, v in imports.items() if k not in shadowed}
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or fn.decorator_list:
            continue
        args = fn.args.posonlyargs + fn.args.args
        if fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs:
            continue
        body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
        if not body:
            continue
        shadow = {a.arg for a in args}
        shadow.update(
            n.id
            for n in ast.walk(fn)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
        )
        names = {k: v for k, v in imports.items() if k not in shadow}
        values = {a.arg: [label(a, imports) or i, a.lineno] for i, a in enumerate(args)}
        sql = {
            a.arg
            for a in args
            if qualified(a.annotation, imports)
            in ("sqlite3.Connection", "sqlite3.Cursor")
        }
        guard = guard_line(body)
        record = {
            "name": fn.name,
            "start": body[0].lineno,
            "guard": guard,
            "signature": fingerprint([fn.args]),
            "body": fingerprint(body[1:] if guard else body),
            "checks": [],
            "calls": [],
        }
        record["order"] = transaction(
            body,
            args,
            {
                a.arg
                for a in args
                if qualified(a.annotation, imports) == "sqlite3.Connection"
            },
        )
        record["arity"] = [len(args) - len(fn.args.defaults), len(args)]
        for node, state, cursors, route in paths(body, values, sql, names):
            collect(node, state, cursors, names, route, record)
        # Independent branches can reconverge on the same call.
        for field in ("calls", "checks"):
            record[field] = list(
                {repr(entry): entry for entry in record[field]}.values()
            )
        yield record


def policies(tree, index, key, module, resolve):
    records = defaultdict(list)
    for path, blob in tree.items():
        if not path.endswith(".py"):
            continue
        item = index.get(key(path, blob))
        if not item:
            continue
        for record in item[3][3]:
            records[module(path) + "." + record["name"]].append((path, record))
    unique = {k: v[0] for k, v in records.items() if len(v) == 1}
    callers = defaultdict(list)
    for owner, (path, rec) in unique.items():
        package = (
            module(path)
            if path.endswith("/__init__.py")
            else module(path).rpartition(".")[0]
        )
        for target, line, pos, origin, known, argc in rec["calls"]:
            target = resolve(target, package)
            if target in unique:
                low, high = unique[target][1]["arity"]
                if low <= argc <= high:
                    callers[(target, pos)].append(
                        (owner, path, line, origin, dict(known), argc)
                    )
    results = {}
    for name, (path, rec) in unique.items():
        for rule, line, origin in rec["checks"]:
            if origin is None:
                results[(name, rule, "")] = (path, line, ())
                continue
            expected = "sensitive" if rule == "SEC-LOG" else "untrusted"
            if origin[0] == expected:
                results[(name, rule, "")] = (
                    path,
                    line,
                    (Evidence("Source", path, origin[1]), *witnesses(origin, path)),
                )
            elif isinstance(origin[0], int):
                for owner, src, call, actual, known, argc in callers[(name, origin[0])]:
                    if actual[0] != expected:
                        continue
                    if any(
                        i >= argc or known.get(i, truth) != truth
                        for _, _, i, truth in (
                            arm for arm in origin[2:] if len(arm) == 4
                        )
                    ):
                        continue
                    proof = (
                        Evidence("Source", src, actual[1]),
                        *witnesses(actual, src),
                        Evidence("Pass", src, call),
                        Evidence("Parameter", path, origin[1]),
                        *witnesses(origin, path),
                    )
                    results[(name, rule, owner)] = (path, line, proof)
    return unique, results


def compare(before, after, index, review, key, module, resolve):
    old, prior = policies(before, index, key, module, resolve)
    current, now = policies(after, index, key, module, resolve)
    for name, (path, item) in current.items():
        if name in old and old[name][0] == path:
            previous = old[name][1]
            if previous["signature"] == item["signature"]:
                moved = order_change(previous["order"], item["order"], path)
                if moved:
                    now[(name, "SEC-ORDER", "")] = moved
        if name not in old or item["guard"]:
            continue
        previous_path, previous = old[name]
        if (
            previous["guard"]
            and previous_path == path
            and previous["body"] == item["body"]
            and previous["signature"] == item["signature"]
        ):
            now[(name, "SEC-PERMISSION", "")] = (
                path,
                item["start"],
                (Evidence("Removed guard", path, previous["guard"], True),),
            )
    for identity, (path, line, proof) in now.items():
        name, rule, owner = identity
        if identity in prior or not ({path} | {e.path for e in proof}).intersection(
            review.files
        ):
            continue
        if any(
            p in before and key(p, before[p]) not in index
            for p in {path} | {e.path for e in proof}
        ):
            continue
        title, risk, condition, fix, test = POLICY[rule]
        conditional = any(e.role in {"Then", "Else"} for e in proof)
        if conditional and rule == "SEC-LOG":
            test = "Exercise both branch outcomes with a synthetic marker. Assert no formatted log contains it."
        confidence = (
            "medium"
            if owner or rule in {"SEC-PERMISSION", "SEC-ORDER"} or conditional
            else "high"
        )
        review.findings.append(
            Finding(
                rule,
                path,
                line,
                name,
                risk,
                test,
                confidence,
                severity="critical" if rule == "SEC-DECODE" else "high",
                title=title,
                condition=condition,
                fix=fix,
                evidence=proof,
            )
        )
