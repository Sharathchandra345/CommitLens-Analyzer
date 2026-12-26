"""Compare a small, closed set of JSON contracts against explicit consumers."""

import ast
import json
import re
from decimal import Decimal

from .repository import MAX_BYTES, MAX_FILE, MAX_FILES
from .review import Finding

DRAFT = "https://json-schema.org/draft/2020-12/schema"
KINDS = {"boolean", "number", "integer", "object", "string", "null", "array"}


def method(node, owner, name):
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == owner
        and node.func.attr == name
        and not node.keywords
    )


def literal_file(expr, local):
    if isinstance(expr, ast.Name):
        return local.get(expr.id)
    if not method(expr, "json", "loads") or len(expr.args) != 1:
        return None
    read = expr.args[0]
    if not (
        isinstance(read, ast.Call)
        and isinstance(read.func, ast.Attribute)
        and read.func.attr == "read_text"
        and not read.args
        and not read.keywords
    ):
        return None
    path = read.func.value
    if not (
        isinstance(path, ast.Call)
        and isinstance(path.func, ast.Name)
        and path.func.id == "Path"
        and len(path.args) == 1
        and not path.keywords
        and isinstance(path.args[0], ast.Constant)
    ):
        return None
    name = path.args[0].value
    if (
        isinstance(name, str)
        and re.fullmatch(r"[\w./-]+\.json", name)
        and not name.startswith("/")
        and ".." not in name.split("/")
    ):
        return name.removeprefix("./")
    return None


def consumers(tree, imports):
    """Record straight-line loads and the first direct use, never evaluate Python."""
    if imports.get("json") != "json" or imports.get("Path") != "pathlib.Path":
        return
    reserved = {"json", "Path", "jsonschema"}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Store)
            and node.id in reserved
        ):
            return
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in reserved:
            return
    for fn in tree.body:
        if (
            not isinstance(fn, ast.FunctionDef)
            or fn.decorator_list
            or any(isinstance(a, ast.arg) for a in ast.walk(fn.args))
        ):
            continue
        local = {}
        for line in fn.body:
            if isinstance(line, ast.Expr) and isinstance(line.value, ast.Constant):
                continue
            if (
                isinstance(line, ast.Assign)
                and len(line.targets) == 1
                and isinstance(line.targets[0], ast.Name)
            ):
                filename = literal_file(line.value, local)
                if not filename:
                    break
                local[line.targets[0].id] = filename
                continue
            if not isinstance(line, (ast.Return, ast.Expr)):
                break
            value = line.value
            if (
                method(value, "jsonschema", "validate")
                and imports.get("jsonschema") == "jsonschema"
                and len(value.args) == 2
            ):
                instance, schema = [literal_file(arg, local) for arg in value.args]
                if instance and schema:
                    yield [schema, instance, [], line.lineno]
            elif isinstance(line, ast.Return):
                keys = []
                while (
                    isinstance(value, ast.Subscript)
                    and isinstance(value.slice, ast.Constant)
                    and isinstance(value.slice.value, str)
                ):
                    keys.append(value.slice.value)
                    value = value.value
                file = literal_file(value, local)
                if file and keys:
                    yield [file, None, keys[::-1], line.lineno]
            break


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("ambiguous keys")
    return obj


def reject(_):
    raise ValueError("non-JSON constant")


def parse(data):
    source = data.decode("utf-8-sig")
    value = json.loads(
        source, object_pairs_hook=unique, parse_float=Decimal, parse_constant=reject
    )
    return source, value


def supports(obj):
    if (
        not isinstance(obj, dict)
        or obj.get("$schema") != DRAFT
        or obj.get("type") != "object"
    ):
        return False
    if obj.keys() - {
        "$schema",
        "type",
        "properties",
        "required",
        "additionalProperties",
    }:
        return False
    props = obj.get("properties")
    required = obj.get("required", [])
    if not (
        isinstance(props, dict)
        and isinstance(required, list)
        and all(isinstance(k, str) for k in required)
        and len(set(required)) == len(required)
        and isinstance(obj.get("additionalProperties", True), bool)
    ):
        return False
    return all(
        isinstance(spec, dict)
        and set(spec) == {"type"}
        and isinstance(spec["type"], str)
        and spec["type"] in KINDS
        for spec in props.values()
    )


def accepts(kind, value):
    if kind == "number":
        return type(value) in (int, Decimal)
    if kind == "integer":
        return (
            type(value) is int
            or isinstance(value, Decimal)
            and value == value.to_integral_value()
        )
    return (
        type(value)
        is {
            "object": dict,
            "array": list,
            "boolean": bool,
            "string": str,
            "null": type(None),
        }[kind]
    )


def problems(schema, data):
    props = schema["properties"]
    for key in schema.get("required", []):
        if key not in data:
            yield "JSON-REQUIRED", key
    for key, value in data.items():
        if key in props:
            if not accepts(props[key]["type"], value):
                yield "JSON-TYPE", key
        elif schema.get("additionalProperties") is False:
            yield "JSON-EXTRA", key


def schema_change(old, new, data):
    if not supports(old) or not supports(new) or not isinstance(data, dict):
        raise ValueError("unsupported schema or instance")
    if any(problems(old, data)):
        return
    for rule, key in problems(new, data):
        if rule == "JSON-REQUIRED":
            yield (
                rule,
                key,
                "required",
                False,
                "A newly required property is absent from the linked payload.",
            )
        elif rule == "JSON-TYPE":
            yield (
                rule,
                key,
                key,
                False,
                "The linked payload value fails the current property type.",
            )
        elif key in old["properties"]:
            yield (
                rule,
                key,
                key,
                True,
                "This removed property is still supplied and the new schema rejects extra keys.",
            )
        else:
            yield (
                rule,
                key,
                "additionalProperties",
                False,
                "The new restriction on extra keys rejects the linked payload.",
            )


def lookup_change(old, new, keys):
    # The entire access must have succeeded on the parent.
    prior = old
    for key in keys:
        if not isinstance(prior, dict) or key not in prior:
            return
        prior = prior[key]
    for i, key in enumerate(keys):
        if not isinstance(new, dict) or key not in new:
            yield (
                "JSON-LOOKUP",
                ".".join(keys[: i + 1]),
                key,
                True,
                "An unchanged reader still indexes this path. A key is missing or its container is no longer an object.",
            )
            return
        new = new[key]


def key_line(source, key):
    # A property can also occur as a string in the required array.
    # Count object keys only, rejecting repeated names at different depths.
    offset = None
    for token in re.finditer(r'"(?:[^"\\]|\\.)*"(\s*:)?', source):
        if token[1] and json.loads(token[0][:-1]) == key:
            if offset is not None:
                return None
            offset = token.start()
    return source.count("\n", 0, offset) + 1 if offset is not None else None


def check(repo, before, after, readers, review):
    jobs = []
    needed = {}
    total = 0
    for path, instance, keys, line, reader in readers:
        if path not in before or path not in after or before[path] == after[path]:
            continue
        if instance and (
            instance not in after or after[instance] != before.get(instance)
        ):
            continue
        blobs = [before[path], after[path]] + ([after[instance]] if instance else [])
        fresh = {b.oid: b.size for b in blobs if b.oid not in needed}
        if (
            len(jobs) >= MAX_FILES
            or total + sum(fresh.values()) > MAX_BYTES
            or any(n > MAX_FILE for n in fresh.values())
        ):
            review.limits.append("JSON evidence budget reached.")
            break
        total += sum(fresh.values())
        needed.update(fresh)
        jobs.append((path, instance, keys, line, reader))
    if not jobs:
        return
    parsed = {}
    for oid, raw in repo.read(list(needed)).items():
        try:
            parsed[oid] = parse(raw)
        except (ValueError, RecursionError, ArithmeticError):
            review.limits.append("Invalid or ambiguous JSON skipped.")
    for path, instance, keys, line, reader in jobs:
        try:
            old_src, old = parsed[before[path].oid]
            new_src, new = parsed[after[path].oid]
            changes = (
                schema_change(old, new, parsed[after[instance].oid][1])
                if instance
                else lookup_change(old, new, keys)
            )
            for rule, key, anchor, previous, reason in changes:
                loc = key_line(old_src if previous else new_src, anchor)
                if not loc:
                    review.limits.append("Ambiguous JSON location skipped.")
                    continue
                review.findings.append(
                    Finding(
                        rule,
                        path,
                        loc,
                        key,
                        reason,
                        "Validate the payload against both versions."
                        if instance
                        else "Read the new configuration with the existing loader.",
                        "medium",
                        previous,
                        reader,
                        line,
                        payload=instance or "",
                    )
                )
                if len(review.findings) >= 100:
                    review.limits.append("JSON findings capped.")
                    return
        except KeyError:
            continue
        except (ValueError, ArithmeticError):
            review.limits.append("Unsupported JSON Schema or payload skipped.")
