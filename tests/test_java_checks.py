import pytest

from commitlens.review import analyze


@pytest.mark.parametrize(
    "expr,alert",
    [
        ("value == null && !value.isEmpty()", True),
        ("null != value || value.length() > 0", True),
        ("value != null && value.isBlank()", False),
        ("null == value || value.isEmpty()", False),
        ("value == null && other.isEmpty()", False),
        ("value == null && other != null", False),
    ],
)
def test_null(history, expr, alert):
    repo, commit = history
    commit(
        **{
            "Check.java": "class Check { boolean valid(String value, String other){\nreturn "
            + expr
            + ";\n} }"
        }
    )
    r = analyze(repo)
    assert [(f.rule, f.line) for f in r.findings] == (
        [("JAVA-NULL", 2)] if alert else []
    )


@pytest.mark.parametrize(
    "bound,update,body,alert",
    [
        ("<= data.length", "pos++", "n += data[pos];", True),
        ("<= data.length", "++pos", "{n += data[pos];}", True),
        ("< data.length", "++pos", "n += data[pos];", False),
        ("<= data.length - 1", "++pos", "n += data[pos];", False),
        ("<= data.length", "pos+=2", "n += data[pos];", False),
        ("<= data.length", "++pos", "if(pos < data.length) n += data[pos];", False),
        ("<= data.length", "++pos", "n += other[pos];", False),
    ],
)
def test_end(history, bound, update, body, alert):
    repo, commit = history
    source = (
        "class Stats { int sum(int[] data,int[] other){ int n=0;\nfor(int pos=0;pos "
        + bound
        + ";"
        + update
        + ")\n"
        + body
        + "\nreturn n;} }"
    )
    commit(**{"Stats.java": source})
    assert [(f.rule, f.line) for f in analyze(repo).findings] == (
        [("JAVA-BOUND", 2)] if alert else []
    )
    commit(**{"Stats.java": source.replace("return n;", "return n+1;")})
    assert not analyze(repo).findings
