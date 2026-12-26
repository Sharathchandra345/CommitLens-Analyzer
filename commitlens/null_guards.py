"""Compare the entry paths of ordinary top-level Python functions."""

import ast


def is_none(node):
    return isinstance(node, ast.Constant) and node.value is None


def nullable(annotation):
    if isinstance(annotation, ast.Subscript):
        return ast.unparse(annotation.value) in ("Optional", "typing.Optional")
    return (
        isinstance(annotation, ast.BinOp)
        and isinstance(annotation.op, ast.BitOr)
        and (is_none(annotation.left) or is_none(annotation.right))
    )


def access(node, name):
    # Follow only the first, eagerly evaluated operand. Never cross a fallback.
    while True:
        if isinstance(node, ast.BoolOp):
            node = node.values[0]
        elif isinstance(node, ast.Call):
            node = node.func
        elif isinstance(node, (ast.Subscript, ast.Attribute)):
            if isinstance(node.value, ast.Name) and node.value.id == name:
                if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
                    return None
                return node.lineno
            node = node.value
        else:
            return None


def null_branch(test, name):
    """True if the true branch handles None, False if the false branch does."""
    if isinstance(test, ast.Name) and test.id == name:
        return False
    if (
        isinstance(test, ast.UnaryOp)
        and isinstance(test.op, ast.Not)
        and isinstance(test.operand, ast.Name)
        and test.operand.id == name
    ):
        return True
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        left, right = test.left, test.comparators[0]
        if is_none(left):
            left, right = right, left
        if isinstance(left, ast.Name) and left.id == name and is_none(right):
            if isinstance(test.ops[0], ast.Is):
                return True
            if isinstance(test.ops[0], ast.IsNot):
                return False
    return None


def fallback(value):
    return value is None or isinstance(value, ast.Constant)


def entry(fn):
    """Return JSON-safe facts for matching identical signatures across snapshots."""
    params = fn.args.posonlyargs + fn.args.args
    if not params or fn.decorator_list:
        return None
    param = params[0]
    body = fn.body
    if ast.get_docstring(fn) is not None:
        body = body[1:]
    if not body:
        return None
    first = body[0]
    guarded = None
    exposed = None
    test = None
    if isinstance(first, ast.If) and len(first.body) == 1:
        result = first.body[0]
        if (
            isinstance(result, ast.Return)
            and fallback(result.value)
            and null_branch(first.test, param.arg) is True
        ):
            test = first.test
    elif isinstance(first, ast.Return):
        expr = first.value
        if isinstance(expr, ast.IfExp):
            branch = null_branch(expr.test, param.arg)
            if branch is not None and fallback(expr.body if branch else expr.orelse):
                test = expr.test
        else:
            exposed = access(expr, param.arg)
    elif isinstance(first, (ast.Assign, ast.AnnAssign)):
        exposed = access(first.value, param.arg)
    if test is not None:
        guarded = test.lineno
    if not guarded and not exposed:
        return None
    explicit = (
        isinstance(test, ast.Compare)
        or nullable(param.annotation)
        or (len(params) == len(fn.args.defaults) and is_none(fn.args.defaults[0]))
    )
    return [ast.dump(fn.args), guarded, exposed, explicit]
