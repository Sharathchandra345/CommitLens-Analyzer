"""Cache syntax per blob. Rebind names against the current tree on every review."""

import ast
import hashlib
import json
import sqlite3
from collections import defaultdict, deque
from contextlib import closing
from pathlib import Path

import tree_sitter_java
from tree_sitter import Language, Parser

from .repository import MAX_BYTES, MAX_FILE, MAX_FILES
from .review import Finding, Impact


def digest(data):
    return hashlib.sha256(data).hexdigest()


def python_facts(data):
    tree = ast.parse(data.decode("utf-8-sig"))
    imports = {}
    defs = []
    calls = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            for a in node.names:
                imports[a.asname or a.name] = (
                    "." * node.level
                    + ((node.module + ".") if node.module else "")
                    + a.name
                )
        elif isinstance(node, ast.Import):
            for a in node.names:
                imports[a.asname or a.name.split(".")[0]] = (
                    a.name if a.asname else a.name.split(".")[0]
                )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            count = len(args.posonlyargs) + len(args.args)
            bounds = (
                None
                if node.decorator_list or args.kwonlyargs or args.vararg or args.kwarg
                else [count - len(args.defaults), count]
            )
            defs.append(
                [
                    node.name,
                    node.lineno,
                    bounds,
                    digest(ast.dump(node).encode()),
                    None
                    if node.decorator_list or args.kwarg
                    else [a.arg for a in args.args + args.kwonlyargs],
                ]
            )
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        callee = node.func
        parts = []
        while isinstance(callee, ast.Attribute):
            parts.insert(0, callee.attr)
            callee = callee.value
        if not isinstance(callee, ast.Name):
            continue
        if callee.id not in imports and parts:
            continue
        name = ".".join([imports.get(callee.id, "@" + callee.id), *parts])
        argc = (
            None
            if node.keywords or any(isinstance(a, ast.Starred) for a in node.args)
            else len(node.args)
        )
        calls.append(
            [name, node.lineno, argc, [kw.arg for kw in node.keywords if kw.arg]]
        )
    return ["", defs, calls]


def java_facts(data):
    tree = Parser(Language(tree_sitter_java.language())).parse(data)
    root = tree.root_node
    if root.has_error:
        raise ValueError("Unsupported Java syntax")
    imports = {}
    package = ""
    defs = []
    calls = []

    def field(node, key):
        return node.child_by_field_name(key)

    def text(node):
        return node.text.decode()

    for item in root.named_children:
        if item.type == "package_declaration":
            package = text(item.named_children[-1]) + "."
        if item.type == "import_declaration":
            target = text(item.named_children[-1])
            imports[target.split(".")[-1]] = target
        if item.type not in (
            "class_declaration",
            "interface_declaration",
            "record_declaration",
        ):
            continue
        owner = package + text(field(item, "name"))
        for method in field(item, "body").named_children:
            if method.type != "method_declaration":
                continue
            params = field(method, "parameters").named_children
            n = len(params)
            bounds = (
                [n, n] if all(p.type == "formal_parameter" for p in params) else None
            )
            name = owner + "." + text(field(method, "name"))
            defs.append([name, method.start_point.row + 1, bounds, digest(method.text)])
            stack = [method]
            while stack:
                node = stack.pop()
                stack.extend(node.named_children)
                if node.type != "method_invocation":
                    continue
                obj = field(node, "object")
                target = owner
                if obj:
                    receiver = text(obj)
                    if not receiver[:1].isupper():
                        continue
                    target = imports.get(receiver, package + receiver)
                args = field(node, "arguments").named_children
                calls.append(
                    [
                        target + "." + text(field(node, "name")),
                        node.start_point.row + 1,
                        len([a for a in args if not a.type.endswith("comment")]),
                    ]
                )
    return ["java", defs, calls]


def facts(repo, trees, review, db):
    db.execute("CREATE TABLE IF NOT EXISTS facts (id TEXT PRIMARY KEY, data TEXT)")
    wanted = {}
    total = 0
    for tree in trees:
        for path, blob in tree.items():
            if not path.endswith((".py", ".java")):
                continue
            if (
                blob.size > MAX_FILE
                or total + blob.size > MAX_BYTES
                or len(wanted) >= MAX_FILES
            ):
                review.limits.append("Impact index limited by budget.")
                continue
            total += blob.size
            key = "v2:" + path.rsplit(".", 1)[1] + ":" + blob.oid
            wanted[key] = blob.oid
    indexed = {}
    missing = {}
    for key, oid in wanted.items():
        row = db.execute("SELECT data FROM facts WHERE id=?", (key,)).fetchone()
        if row:
            indexed[key] = json.loads(row[0])
        else:
            missing[key] = oid
    raw = repo.read(list(dict.fromkeys(missing.values())))
    for key, oid in missing.items():
        try:
            indexed[key] = (python_facts if key.startswith("v2:py:") else java_facts)(
                raw[oid]
            )
        except (SyntaxError, UnicodeError, ValueError, RecursionError):
            review.limits.append("Some modules could not be parsed.")
            continue
        db.execute(
            "INSERT OR REPLACE INTO facts VALUES(?,?)", (key, json.dumps(indexed[key]))
        )
    db.commit()
    return indexed


def bind(tree, index):
    defs = defaultdict(list)
    calls = defaultdict(list)
    for path, blob in tree.items():
        key = "v2:" + path.rsplit(".", 1)[-1] + ":" + blob.oid
        if key not in index:
            continue
        lang, items, refs = index[key]
        module = (
            path[:-3].replace("/", ".").removeprefix("src.").removesuffix(".__init__")
        )
        package = module if path.endswith("/__init__.py") else module.rpartition(".")[0]
        for name, line, bounds, signature, *keywords in items:
            target = name if lang else module + "." + name
            defs[(lang, target)].append(
                (path, line, bounds, signature, keywords[0] if keywords else None)
            )
        for name, line, argc, *keywords in refs:
            if name.startswith("@"):
                name = module + "." + name[1:]
            elif name.startswith("."):
                tail = name.lstrip(".")
                keep = len(name) - len(tail) - 1
                bits = package.split(".")
                name = ".".join([*bits[: max(0, len(bits) - keep)], tail]).lstrip(".")
            calls[(lang, name)].append(
                (path, line, argc, keywords[0] if keywords else [])
            )
    return defs, calls


def is_test(path):
    name = path.split("/")[-1]
    return name.startswith("test_") or name.endswith(
        ("_test.py", "Test.java", "Tests.java")
    )


def investigate(repo, before, after, review):
    if not any(p.endswith((".py", ".java")) for p in review.files):
        return
    directory = Path(repo.git("rev-parse", "--absolute-git-dir").decode().strip())
    try:
        with closing(sqlite3.connect(directory / "commitlens.sqlite")) as db:
            index = facts(repo, [after, before], review, db)
    except sqlite3.Error:
        review.limits.append("Cache unavailable. Used memory.")
        with closing(sqlite3.connect(":memory:")) as db:
            index = facts(repo, [after, before], review, db)
    old, _ = bind(before, index)
    new, refs = bind(after, index)
    reverse = defaultdict(set)
    for key, targets in new.items():
        if len(targets) == 1:
            reverse[targets[0][0]].update(p for p, *_ in refs[key])
    queue = deque()
    for key in sorted(old.keys() | new.keys()):
        prior, current = old[key], new[key]
        if len(prior) > 1 or len(current) > 1:
            if prior != current:
                review.limits.append("Ambiguous definitions skipped.")
            continue
        if current and prior and prior[0][3] == current[0][3]:
            continue
        path, line, bounds, _, accepted = (current or prior)[0]
        if path not in review.files:
            continue
        if (
            not current
            and path in after
            and any("budget" in s or "parsed" in s for s in review.limits)
        ):
            continue
        queue.append((path, 0))
        for caller, at, n, supplied in refs[key]:
            if len(review.impacts) >= 500:
                review.limits.append("Impact edge limit reached.")
                break
            review.impacts.append(Impact(key[1], path, line, caller, at, not current))
            queue.append((caller, 1))
            if not prior or any("budget" in s or "parsed" in s for s in review.limits):
                continue
            old_bounds = prior[0][2]
            if not current:
                rule = "API-REMOVED"
                risk = "A call still targets a definition removed from the parent. Check for a replacement or re-export."
            elif (
                accepted is not None
                and prior[0][4] is not None
                and (set(supplied) & set(prior[0][4])) - set(accepted)
            ):
                rule = "KEYWORD-RENAME"
                risk = "This caller supplies a keyword no longer accepted by the changed function."
            elif (
                n is not None
                and old_bounds
                and bounds
                and old_bounds[0] <= n <= old_bounds[1]
                and not bounds[0] <= n <= bounds[1]
            ):
                rule = "API-ARITY"
                risk = f"A {n}-argument call no longer fits the declared positional range {bounds[0]}–{bounds[1]}."
            else:
                continue
            review.findings.append(
                Finding(
                    rule,
                    path,
                    line,
                    key[1],
                    risk,
                    "Exercise this caller against the changed API.",
                    "medium",
                    not current,
                    caller,
                    at,
                )
            )
    seen = set()
    while queue:
        path, depth = queue.popleft()
        if path in seen:
            continue
        seen.add(path)
        if path in after and is_test(path):
            review.tests.append(path)
        if depth < 3:
            queue.extend((p, depth + 1) for p in sorted(reverse[path]))
    review.impacts.sort(
        key=lambda e: (not e.previous, not is_test(e.caller), e.caller, e.call_line)
    )
    if review.impacts:
        review.limits.append(
            "Static call candidates only. Dynamic dispatch is unresolved."
        )
