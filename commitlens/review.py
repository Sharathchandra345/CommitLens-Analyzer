import ast
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import quote

from .repository import MAX_BYTES, MAX_FILE, MAX_FILES, Repo


@dataclass(frozen=True)
class Finding:
    rule: str
    path: str
    line: int
    symbol: str
    risk: str
    test: str
    confidence: Literal["high", "medium"] = "high"
    previous: bool = False
    caller: str = ""
    call_line: int = 0
    prior_line: int = 0
    payload: str = ""


@dataclass(frozen=True)
class Impact:
    symbol: str
    path: str
    line: int
    caller: str
    call_line: int
    previous: bool


@dataclass
class Review:
    sha: str
    parent: str | None
    files: list[str]
    findings: list[Finding] = field(default_factory=list)
    tests: list[str] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)
    impacts: list[Impact] = field(default_factory=list)
    priority: str = ""


def shared_defaults(node, lines):
    """Require a direct write to a parameter with a mutable literal default."""
    args = node.args
    params = args.posonlyargs + args.args
    pairs = list(zip(params[len(params) - len(args.defaults) :], args.defaults))
    pairs.extend(zip(args.kwonlyargs, args.kw_defaults))
    defaults = {
        p.arg: d for p, d in pairs if isinstance(d, (ast.List, ast.Set, ast.Dict))
    }
    if not defaults:
        return
    # Process statements in order. A direct rebinding to a fresh collection
    # prevents later writes from reaching the literal default.
    direct = set(node.body)
    stack = list(reversed(node.body))
    while stack:
        child = stack.pop()
        if child in direct and isinstance(child, (ast.Assign, ast.AnnAssign)):
            targets = child.targets if isinstance(child, ast.Assign) else [child.target]
            value = child.value
            for target in targets:
                if not isinstance(target, ast.Name) or target.id not in defaults:
                    continue
                copied = (
                    isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Attribute)
                    and value.func.attr == "copy"
                    and isinstance(value.func.value, ast.Name)
                    and value.func.value.id == target.id
                )
                fresh = isinstance(
                    value,
                    (
                        ast.List,
                        ast.Dict,
                        ast.Set,
                        ast.ListComp,
                        ast.DictComp,
                        ast.SetComp,
                    ),
                ) or (
                    isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Name)
                    and value.func.id in {"list", "dict", "set"}
                )
                sliced = (
                    isinstance(value, ast.Subscript)
                    and isinstance(value.slice, ast.Slice)
                    and isinstance(defaults[target.id], ast.List)
                )
                if copied or fresh or sliced:
                    defaults.pop(target.id)
        if isinstance(
            child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
        ):
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(child))))
        if (
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and child.func.attr
            in {
                "append",
                "extend",
                "insert",
                "update",
                "add",
                "setdefault",
                "remove",
                "pop",
                "clear",
                "discard",
                "sort",
                "reverse",
            }
        ):
            obj = child.func.value
        elif isinstance(child, ast.Subscript) and isinstance(
            child.ctx, (ast.Store, ast.Del)
        ):
            obj = child.value
        else:
            continue
        if isinstance(obj, ast.Name) and obj.id in defaults:
            default = defaults[obj.id]
            if default.lineno in lines or child.lineno in lines:
                yield default.lineno if default.lineno in lines else child.lineno
                del defaults[obj.id]


def python_rules(path, source, lines):
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as e:
        if e.lineno in lines:
            yield Finding(
                "PY-SYNTAX",
                path,
                e.lineno,
                "module",
                "The current Python parser rejects this file.",
                "Compile with the project's Python version.",
            )
        return
    owners = {}
    for node in ast.walk(tree):
        owner = owners.get(node, "module")
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            owner = node.name
        for child in ast.iter_child_nodes(node):
            owners[child] = owner
        if isinstance(node, ast.BinOp) and isinstance(
            node.op, (ast.Div, ast.FloorDiv, ast.Mod)
        ):
            right = node.right
            if (
                isinstance(right, ast.Constant)
                and right.value == 0
                and right.lineno in lines
            ):
                yield Finding(
                    "PY-ZERO",
                    path,
                    right.lineno,
                    owner,
                    "A literal zero divisor raises for numeric operands.",
                    "Exercise this branch with a numeric input.",
                )
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for line in shared_defaults(node, lines):
                yield Finding(
                    "PY-DEFAULT",
                    path,
                    line,
                    owner,
                    "A mutable default can retain state across calls.",
                    "Call twice without passing the argument and compare state.",
                    "medium",
                )
        if (
            isinstance(node, ast.ExceptHandler)
            and len(node.body) == 1
            and isinstance(node.body[0], ast.Pass)
        ):
            if node.body[0].lineno in lines and (
                node.type is None
                or isinstance(node.type, ast.Name)
                and node.type.id in {"Exception", "BaseException"}
            ):
                yield Finding(
                    "PY-SILENT",
                    path,
                    node.body[0].lineno,
                    owner,
                    "Broad exception handling hides unexpected failures.",
                    "Inject a failure and assert visible recovery.",
                    "medium",
                )


def analyze(repo: Repo, rev="HEAD"):
    sha = repo.resolve(rev)
    parents = repo.parents(sha)
    parent = parents[0] if parents else None
    before, after = repo.tree(parent), repo.tree(sha)
    paths = sorted(
        p for p in before.keys() | after.keys() if before.get(p) != after.get(p)
    )
    review = Review(sha, parent, paths)
    if len(parents) > 1:
        review.limits.append("Merge compared with parent one.")
    total = 0
    selected = {}
    for path in paths:
        if path not in after or not path.endswith(".py"):
            continue
        blob = after[path]
        if (
            blob.size > MAX_FILE
            or total + blob.size > MAX_BYTES
            or len(selected) >= MAX_FILES
            or (path in before and before[path].size > MAX_FILE)
        ):
            review.limits.append("Source budget reached.")
            continue
        total += blob.size
        selected[path] = blob.oid
    sources = repo.read(list(dict.fromkeys(selected.values())))
    for path, oid in selected.items():
        try:
            source = sources[oid].decode("utf-8-sig")
            candidates = list(
                python_rules(path, source, range(1, source.count("\n") + 2))
            )
            if candidates:
                lines = repo.changed(
                    before.get(path), after[path], source.count("\n") + 1
                )
                direct = list(python_rules(path, source, lines))
                review.findings.extend(direct)
                # Deleting a defensive copy can expose an unchanged write.
                exposed = {f.symbol: f for f in candidates if f.rule == "PY-DEFAULT"}
                for f in direct:
                    if f.rule == "PY-DEFAULT":
                        exposed.pop(f.symbol, None)
                if exposed and path in before:
                    old = repo.read([before[path].oid])[before[path].oid].decode(
                        "utf-8-sig"
                    )
                    for f in python_rules(path, old, range(1, old.count("\n") + 2)):
                        if f.rule == "PY-DEFAULT":
                            exposed.pop(f.symbol, None)
                    review.findings.extend(exposed.values())
        except (UnicodeError, RecursionError, ValueError):
            review.limits.append("Some Python evidence unavailable.")
        stem = path.rsplit("/", 1)[-1][:-3]
        review.tests.extend(
            p
            for p in after
            if p.rsplit("/", 1)[-1] in {f"test_{stem}.py", f"{stem}_test.py"}
            or (p == path and stem.startswith("test_"))
        )
    from .impact import investigate

    investigate(repo, before, after, review)
    review.tests = sorted(set(review.tests))
    review.limits = list(dict.fromkeys(review.limits))
    return review


def safe(s):
    return quote(s, safe="/._-")[:220]


def link(path, line, sha, slug):
    label = f"`{safe(path)}:{line}`"
    if not slug:
        return label
    return f"[{label}](https://github.com/{slug}/blob/{sha}/{quote(path)}#L{line})"


def render(r, slug=None):
    out = [
        f"### CommitLens · `{r.sha[:12]}`",
        f"**{len(r.files)} changed file{'s' if len(r.files) != 1 else ''}** · {len(r.findings)} finding{'s' if len(r.findings) != 1 else ''} · baseline `{(r.parent or 'empty tree')[:12]}`",
        "",
    ]
    if r.priority:
        out.extend(["**Hosted triage** · " + r.priority, ""])
    for f in r.findings[:5]:
        out.append(
            f"- **{f.rule}** ({f.confidence}) {link(f.path, f.line, r.parent if f.previous else r.sha, slug)} · `{safe(f.symbol)}` — {f.risk} {f.test}"
            + (" Evidence in parent." if f.previous else "")
            + (
                f" Caller {link(f.caller, f.call_line, r.sha, slug)}"
                if f.caller
                else ""
            )
            + (f" Payload {link(f.payload, 1, r.sha, slug)}" if f.payload else "")
            + (
                f" Previous guard {link(f.path, f.prior_line, r.parent, slug)}"
                if f.prior_line
                else ""
            )
        )
    if not r.findings:
        out.append("No covered regression pattern found on changed lines.")
    if len(r.findings) > 5:
        out.append("Showing five findings. See local JSON for the complete list.")
    if r.impacts:
        out.extend(["", "**Potential impact**"])
        unique = {(e.symbol, e.caller): e for e in reversed(r.impacts)}
        for edge in list(reversed(unique.values()))[:3]:
            out.append(
                f"- `{safe(edge.symbol)}` {link(edge.path, edge.line, r.parent if edge.previous else r.sha, slug)} → {link(edge.caller, edge.call_line, r.sha, slug)}"
            )
    tests = ", ".join("`" + safe(p) + "`" for p in r.tests[:6])
    out.extend(
        [
            "",
            "**Tests** · "
            + (
                tests
                or "No matching test identified. Check the changed behavior directly."
            ),
        ]
    )
    out.extend(
        ["", "Offline static analysis · No tests executed. " + " ".join(r.limits)]
    )
    return "\n".join(out).strip()
