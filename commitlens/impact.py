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

from . import gates, java_checks, json_contracts, null_guards, safeguards
from .repository import MAX_BYTES, MAX_FILE, MAX_FILES
from .review import Finding, Impact


def digest(data):
    return hashlib.sha256(data).hexdigest()


def module_bindings(tree):
    """Only reason about modules with a statically enumerable namespace."""
    names = set()
    imports = []
    dynamic = False
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])
                if (
                    isinstance(node, ast.ImportFrom)
                    and node.module
                    and alias.name != "*"
                ):
                    imports.append(
                        ["." * node.level + node.module, alias.name, alias.lineno]
                    )
        elif isinstance(node, ast.Assign) and all(
            isinstance(t, ast.Name) for t in node.targets
        ):
            names.update(t.id for t in node.targets)
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value
        ):
            names.add(node.target.id)
        elif not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
            dynamic = True
    return [None if dynamic or names & {"*", "__getattr__"} else sorted(names), imports]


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
                    null_guards.entry(node),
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
            [
                name,
                node.lineno,
                argc,
                [kw.arg for kw in node.keywords if kw.arg],
                bool(node.args and null_guards.is_none(node.args[0])),
            ]
        )
    return [
        "",
        defs,
        calls,
        [
            *module_bindings(tree),
            list(json_contracts.consumers(tree, imports)),
            list(safeguards.bindings(tree, imports)),
        ],
    ]


def java_facts(data):
    checks = []
    predicates = []
    guards = []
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
            if fact := gates.predicate(method, name):
                predicates.append(fact)
            if guard := gates.guarded_call(method, package, imports):
                guards.append(guard)
            defs.append([name, method.start_point.row + 1, bounds, digest(method.text)])
            stack = [method]
            while stack:
                node = stack.pop()
                stack.extend(node.named_children)
                checks.extend(java_checks.candidates(node, method, name))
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
    return ["java", defs, calls, [checks, predicates, guards]]


def cache_key(path, blob):
    return "v10:" + path.rsplit(".", 1)[-1] + ":" + blob.oid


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
            key = cache_key(path, blob)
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
            indexed[key] = (python_facts if key.split(":")[1] == "py" else java_facts)(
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


def local_name(path):
    return path[:-3].replace("/", ".").removeprefix("src.").removesuffix(".__init__")


def resolve_relative(name, package):
    if not name.startswith("."):
        return name
    tail = name.lstrip(".")
    level = len(name) - len(tail)
    bits = package.split(".") if package else []
    if level > len(bits):
        return name
    return ".".join([*bits[: len(bits) - level + 1], tail])


def unresolved(tree, index):
    modules = defaultdict(list)
    requests = []
    for path, blob in tree.items():
        if not path.endswith(".py"):
            continue
        entry = index.get(cache_key(path, blob))
        module = local_name(path)
        modules[module].append(path)
        if not entry:
            continue
        package = module if path.endswith("/__init__.py") else module.rpartition(".")[0]
        for owner, name, line in entry[3][1]:
            requests.append((path, resolve_relative(owner, package), name, line))
    absent = {}
    for path, owner, name, line in requests:
        paths = modules.get(owner, [])
        if len(paths) != 1 or paths[0].endswith("/__init__.py"):
            continue
        target = paths[0]
        entry = index.get(cache_key(target, tree[target]))
        if entry and entry[3][0] is not None and name not in entry[3][0]:
            absent[(path, owner + "." + name)] = (line, target)
    return absent


def bind(tree, index):
    defs = defaultdict(list)
    calls = defaultdict(list)
    for path, blob in tree.items():
        key = cache_key(path, blob)
        if key not in index:
            continue
        lang, items, refs, _ = index[key]
        module = local_name(path)
        package = module if path.endswith("/__init__.py") else module.rpartition(".")[0]
        for name, line, bounds, signature, *keywords in items:
            target = name if lang else module + "." + name
            defs[(lang, target)].append(
                (
                    path,
                    line,
                    bounds,
                    signature,
                    keywords[0] if keywords else None,
                    keywords[1] if len(keywords) > 1 else None,
                )
            )
        for name, line, argc, *keywords in refs:
            if name.startswith("@"):
                name = module + "." + name[1:]
            elif name.startswith("."):
                name = resolve_relative(name, package)
            calls[(lang, name)].append(
                (
                    path,
                    line,
                    argc,
                    keywords[0] if keywords else [],
                    len(keywords) > 1 and keywords[1],
                )
            )
    return defs, calls


def is_test(path):
    name = path.split("/")[-1]
    return name.startswith("test_") or name.endswith(
        ("_test.py", "Test.java", "Tests.java")
    )


def investigate(repo, before, after, review):
    if not any(p.endswith((".py", ".java", ".json")) for p in review.files):
        return
    directory = Path(repo.git("rev-parse", "--absolute-git-dir").decode().strip())
    try:
        with closing(sqlite3.connect(directory / "commitlens.sqlite")) as db:
            index = facts(repo, [after, before], review, db)
    except sqlite3.Error:
        review.limits.append("Cache unavailable. Used memory.")
        with closing(sqlite3.connect(":memory:")) as db:
            index = facts(repo, [after, before], review, db)
    if any(p.endswith(".py") for p in review.files):
        safeguards.compare(
            before, after, index, review, cache_key, local_name, resolve_relative
        )
    if any(p.endswith(".java") for p in review.files):
        gates.compare(before, after, index, review, cache_key)
    if any(p.endswith(".json") for p in review.files):
        readers = []
        for path, blob in after.items():
            if path.endswith(".py") and before.get(path) == blob:
                item = index.get(cache_key(path, blob))
                if item:
                    readers.extend([*ref, path] for ref in item[3][2])
        json_contracts.check(repo, before, after, readers, review)
    for path in review.files:
        if not path.endswith(".java") or path not in after:
            continue
        item = index.get(cache_key(path, after[path]))
        if not item or not item[3][0]:
            continue
        if path in before and before[path].size > MAX_FILE:
            review.limits.append("Java parent exceeds source budget.")
            continue
        lines = repo.changed(before[path], after[path], 0) if path in before else None
        for rule, symbol, refs in item[3][0]:
            line = next((n for n in refs if lines is None or n in lines), None)
            if line:
                review.findings.append(java_checks.finding(rule, path, line, symbol))
    old, _ = bind(before, index)
    new, refs = bind(after, index)
    reverse = defaultdict(set)
    for key, targets in new.items():
        if len(targets) == 1:
            reverse[targets[0][0]].update(p for p, *_ in refs[key])
    queue = deque((f.caller, 0) for f in review.findings if f.rule.startswith("JSON-"))
    for key in sorted(old.keys() | new.keys()):
        prior, current = old[key], new[key]
        if len(prior) > 1 or len(current) > 1:
            if prior != current:
                review.limits.append("Ambiguous definitions skipped.")
            continue
        if current and prior and prior[0][3] == current[0][3]:
            continue
        path, line, bounds, _, accepted, entry = (current or prior)[0]
        if path not in review.files:
            continue
        if (
            not current
            and path in after
            and any("budget" in s or "parsed" in s for s in review.limits)
        ):
            continue
        queue.append((path, 0))
        old_entry = prior[0][5] if prior else None
        if (
            current
            and entry
            and old_entry
            and old_entry[1]
            and entry[2]
            and old_entry[0] == entry[0]
            and prior[0][0] == path
        ):
            witness = next(((p, ln) for p, ln, _, _, null in refs[key] if null), None)
            if old_entry[3] or witness:
                caller, at = witness or ("", 0)
                review.findings.append(
                    Finding(
                        "PY-NULL-GUARD",
                        path,
                        entry[2],
                        key[1],
                        "The previous fallback handled None. The first operation now accesses that argument directly.",
                        "Check the None case and a normal value.",
                        "medium",
                        caller=caller,
                        call_line=at,
                        prior_line=old_entry[1],
                    )
                )
        for caller, at, n, supplied, _ in refs[key]:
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
    missing = unresolved(after, index)
    prior_missing = unresolved(before, index)
    for (path, symbol), (line, target) in missing.items():
        if (path, symbol) in prior_missing or not {path, target}.intersection(
            review.files
        ):
            continue
        if any(
            f.rule == "API-REMOVED" and f.caller == path and f.symbol == symbol
            for f in review.findings
        ):
            continue
        review.findings.append(
            Finding(
                "PY-IMPORT",
                path,
                line,
                symbol,
                "The local module has no static binding for this imported name.",
                "Check the export and import the consumer in a focused test.",
                "medium",
            )
        )
        queue.append((path, 0))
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
