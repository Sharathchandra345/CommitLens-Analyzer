import pytest

from commitlens.review import analyze, render

GATE = """package rules;
public class Rights {
    public static boolean canEdit(boolean active, boolean owner) {
        return active && owner;
    }
}
"""
USE = """package staff;
import rules.Rights;
class Editor {
    void execute(boolean enabled, boolean owns) {
        if (Rights.canEdit(enabled, owns)) {
            applyChange();
        }
    }
    void applyChange() {}
}
"""


def compare(history, gate=GATE, caller=USE, other=None):
    repo, commit = history
    parent = commit(**{"Rights.java": gate, "Editor.java": caller})
    commit(**{"Rights.java": other or gate.replace("&&", "||")})
    r = analyze(repo)
    assert r.parent == parent and analyze(repo) == r
    return r


def test_cross_file(history):
    r = compare(history)
    (f,) = r.findings
    assert (f.rule, f.line, f.severity) == ("SEC-GATE", 4, "high")
    assert [(e.path, e.line, e.parent) for e in f.evidence] == [
        ("Rights.java", 4, True),
        ("Editor.java", 5, False),
        ("Editor.java", 6, False),
    ]
    body = render(r, "org/project")
    for marker in [
        r.parent + "/Rights.java#L4",
        r.sha + "/Rights.java#L4",
        r.sha + "/Editor.java#L6",
        "mixed",
        "medium confidence",
    ]:
        assert marker in body


def test_gate_without_caller(history):
    r = compare(history, GATE.replace("Rights", "AccessPolicy"), "class Other {}")
    (f,) = r.findings
    assert f.severity == "medium" and "No guarded caller" in f.condition


@pytest.mark.parametrize(
    "caller",
    [
        USE.replace("enabled, owns", "owns, owns"),
        USE.replace("Rights.canEdit", "!Rights.canEdit"),
        USE.replace("rules.Rights", "other.Rights"),
        USE.replace(
            "Rights.canEdit(enabled, owns)", "Rights.canEdit(enabled, owns) && owns"
        ),
        USE.replace("applyChange();", "return;"),
        "class Other {}",
    ],
)
def test_no_guarded_action(history, caller):
    assert not compare(history, caller=caller).findings


@pytest.mark.parametrize(
    "gate",
    [
        GATE.replace("static ", ""),
        GATE.replace("active &&", "!active &&"),
        GATE.replace("&& owner", "&& active"),
        GATE.replace(
            "public class Rights {",
            "public class Rights { static boolean canEdit(int key){return true;}",
        ),
    ],
)
def test_ambiguous(history, gate):
    assert not compare(history, gate).findings


def test_different_operands(history):
    assert not compare(
        history, other=GATE.replace("active && owner", "owner || active")
    ).findings
