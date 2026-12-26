"""Small Java checks where the controlling expression is explicit."""

import re

from .review import Finding


def unwrap(node):
    while node and node.type == "parenthesized_expression":
        node = node.named_children[0]
    return node


def field(node, key):
    return unwrap(node.child_by_field_name(key)) if node else None


def text(node):
    return node.text.decode() if node else ""


def null_use(expr):
    # For && the left must be true, for || it must be false.
    op = text(field(expr, "operator"))
    if op not in ("&&", "||"):
        return
    test = field(expr, "left")
    if not test or test.type != "binary_expression":
        return
    comparison = text(field(test, "operator"))
    if (op, comparison) not in {("&&", "=="), ("||", "!=")}:
        return
    subject, other = field(test, "left"), field(test, "right")
    if subject.type == "null_literal":
        subject, other = other, subject
    if subject.type != "identifier" or other.type != "null_literal":
        return
    use = field(expr, "right")
    if use.type == "unary_expression" and text(field(use, "operator")) == "!":
        use = field(use, "operand")
    if (
        use
        and use.type == "binary_expression"
        and text(field(use, "operator")) in ("==", "!=", ">", "<", ">=", "<=")
    ):
        use = field(use, "left")
    if not use or use.type not in ("method_invocation", "field_access", "array_access"):
        return
    receiver = field(use, "array" if use.type == "array_access" else "object")
    if text(receiver) == text(subject):
        return [
            subject.start_point.row + 1,
            field(expr, "operator").start_point.row + 1,
            receiver.start_point.row + 1,
        ]


def array_end(loop, method):
    guard = field(loop, "condition")
    if not guard or text(field(guard, "operator")) != "<=":
        return
    index, limit = field(guard, "left"), field(guard, "right")
    if (
        index.type != "identifier"
        or limit.type != "field_access"
        or text(field(limit, "field")) != "length"
    ):
        return
    array = text(field(limit, "object"))
    params = field(method, "parameters").named_children
    if not any(
        text(field(p, "name")) == array
        and field(p, "type")
        and field(p, "type").type == "array_type"
        for p in params
    ):
        return
    init = field(loop, "init")
    decl = field(init, "declarator")
    if (
        not decl
        or text(field(decl, "name")) != text(index)
        or text(field(decl, "value")) != "0"
    ):
        return
    update = field(loop, "update")
    if (
        len(loop.children_by_field_name("update")) != 1
        or not update
        or update.type != "update_expression"
    ):
        return
    if re.sub(r"\s+", "", text(update)) not in (text(index) + "++", "++" + text(index)):
        return
    # Only a direct assignment, no intervening guard, break, or index change.
    body = field(loop, "body")
    if body.type == "block" and len(body.named_children) == 1:
        body = body.named_children[0]
    if body.type != "expression_statement" or not body.named_children:
        return
    statement = body.named_children[0]
    if statement.type != "assignment_expression":
        return
    dest = field(statement, "left")
    if not dest or dest.type != "identifier" or text(dest) in (array, text(index)):
        return
    access = field(statement, "right")
    if not access or access.type != "array_access":
        return
    if text(field(access, "array")) == array and text(field(access, "index")) == text(
        index
    ):
        return [
            guard.start_point.row + 1,
            access.start_point.row + 1,
            update.start_point.row + 1,
            init.start_point.row + 1,
        ]


def candidates(node, method, name):
    if node.type == "binary_expression":
        lines = null_use(node)
        if lines:
            yield ["JAVA-NULL", name, lines]
    if node.type == "for_statement":
        lines = array_end(node, method)
        if lines:
            yield ["JAVA-BOUND", name, lines]


def finding(rule, path, line, symbol):
    if rule == "JAVA-NULL":
        return Finding(
            rule,
            path,
            line,
            symbol,
            "Short-circuit evaluation reaches the receiver when it is null. An instance access can throw.",
            "Exercise the null and non-null branches.",
            "medium",
        )
    return Finding(
        rule,
        path,
        line,
        symbol,
        "The inclusive loop reaches the array length and reads one element past the end.",
        "Test empty and one-element arrays. Use an exclusive upper bound.",
    )
