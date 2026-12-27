from commitlens.presentation import inline_text
from commitlens.review import Finding, Review, render


def test_focus_and_dedupe():
    f = Finding(
        "API-ARITY",
        "math.py",
        6,
        "sum",
        "The original two arguments no longer fit.",
        "Run.",
        caller="cost.py",
        call_line=22,
    )
    r = Review("a" * 40, "b" * 40, ["math.py"], [f, f])
    text = render(r, "a/b")
    assert text.count("API-ARITY") == 1 and "high confidence" in text
    assert "Fix" in text and "Regression test" in text
    assert "math.py#L6" in text and "cost.py#L22" in text
    assert "No matching test" not in text
    assert "Evidence and regression check" in inline_text(
        f, "https://github.com/example"
    )


def test_non_source_summary():
    text = render(Review("a" * 40, None, ["README.md"]))
    assert "No supported source changes" in text and "test" not in text.lower()
