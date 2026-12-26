import json
from decimal import Decimal

import pytest

from commitlens.json_contracts import DRAFT, accepts, key_line, schema_change
from commitlens.review import analyze, render

VALIDATOR = """import json
import jsonschema
from pathlib import Path

def check():
    obj = json.loads(Path("data.json").read_text())
    spec = json.loads(Path("spec.json").read_text())
    jsonschema.validate(obj, spec)
"""
READER = """import json
from pathlib import Path

def retries():
    return json.loads(Path("local.json").read_text())["jobs"]["limit"]
"""


def spec(**changes):
    return {
        "$schema": DRAFT,
        "type": "object",
        "properties": {"code": {"type": "string"}, "n": {"type": "number"}},
        "required": ["code"],
        **changes,
    }


def test_schema_witness(history):
    repo, commit = history
    commit(
        **{
            "spec.json": json.dumps(spec()),
            "data.json": '{"code":"redacted-value","n":2}',
            "verify.py": VALIDATOR,
            "test_run.py": "from verify import check\ncheck()",
        }
    )
    commit(**{"spec.json": json.dumps(spec(required=["code", "unit"]), indent=2)})
    r = analyze(repo)
    (f,) = r.findings
    assert f.rule == "JSON-REQUIRED" and f.symbol == "unit"
    assert f.payload == "data.json" and f.caller == "verify.py" and f.call_line == 8
    assert r.tests == ["test_run.py"]
    assert "redacted-value" not in render(r, "a/b")
    assert "data.json#L1" in render(r, "a/b")


@pytest.mark.parametrize(
    "props,extra,expected",
    [
        ({"code": {"type": "string"}}, True, None),
        ({"code": {"type": "string"}}, False, "JSON-EXTRA"),
        ({"code": {"type": "number"}}, True, "JSON-TYPE"),
        ({"code": {"type": "string"}, "n": {"type": "integer"}}, True, None),
    ],
)
def test_shape(history, props, extra, expected):
    repo, commit = history
    old = commit(
        **{
            "spec.json": json.dumps(spec()),
            "data.json": '{"code":"ok","n":2.0}',
            "verify.py": VALIDATOR,
        }
    )
    commit(
        **{
            "spec.json": json.dumps(
                spec(properties=props, additionalProperties=extra), indent=2
            )
        }
    )
    r = analyze(repo)
    assert [f.rule for f in r.findings] == ([expected] if expected else [])
    if expected == "JSON-EXTRA":
        assert old + "/spec.json#L1" in render(r, "a/b")


@pytest.mark.parametrize(
    "mode",
    [
        "no-reader",
        "migrated",
        "different-reader",
        "invalid-parent",
        "duplicate",
        "dynamic",
        "unsupported",
    ],
)
def test_abstain(history, mode):
    repo, commit = history
    files = {
        "spec.json": json.dumps(spec()),
        "data.json": '{"code":"ok"}',
        "verify.py": VALIDATOR,
    }
    if mode == "no-reader":
        files.pop("verify.py")
    if mode == "invalid-parent":
        files["data.json"] = "{}"
    if mode == "dynamic":
        files["verify.py"] = VALIDATOR.replace('Path("spec.json")', "Path(config)")
    if mode == "duplicate":
        files["data.json"] = '{"code":"ok","code":"bad"}'
    commit(**files)
    new = spec(required=["region"])
    changes = {}
    if mode == "migrated":
        changes["data.json"] = '{"region":"ok"}'
    if mode == "different-reader":
        changes["verify.py"] = VALIDATOR.replace("spec.json", "other.json")
    if mode == "unsupported":
        new["anyOf"] = [{}]
    commit(**{"spec.json": json.dumps(new), **changes})
    r = analyze(repo)
    assert not r.findings
    if mode in {"duplicate", "unsupported"}:
        assert r.limits


@pytest.mark.parametrize(
    "value,flag",
    [
        ('{"jobs":3}', True),
        ('{"jobs":{"limit":4}}', False),
        ('{"jobs":{"size":3}}', True),
        ('{"other":3}', True),
    ],
)
def test_nested_reader(history, value, flag):
    repo, commit = history
    commit(**{"local.json": '{"jobs":{"limit":3}}', "prefs.py": READER})
    commit(**{"local.json": value})
    assert [f.rule for f in analyze(repo).findings] == (["JSON-LOOKUP"] if flag else [])


def test_no_inference_from_optional_get(history):
    repo, commit = history
    commit(
        **{
            "local.json": '{"jobs":{"limit":3}}',
            "prefs.py": READER.replace('["jobs"]["limit"]', '.get("jobs",{})'),
        }
    )
    commit(**{"local.json": "{}"})
    assert not analyze(repo).findings


def test_strict_json_types_and_positions():
    assert not accepts("integer", True) and not accepts("number", False)
    assert accepts("integer", Decimal("3.0")) and not accepts("integer", Decimal("3.2"))
    assert key_line('{"required":["code"],\n"properties":{"code":{}}}', "code") == 2
    assert key_line('{"code":1,"nested":{"code":2}}', "code") is None
    assert not list(schema_change(spec(), spec(required=["region"]), {"code": 0}))
