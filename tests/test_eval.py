from types import SimpleNamespace

from commitlens.evaluate import CASES, measure, summarize, upload_fixture_results


def test_measure():
    rows = [measure(CASES[i]) for i in (0, 5, 7, 10)]
    stats = summarize(rows)
    assert (stats["tp"], stats["fp"], stats["fn"]) == (3, 0, 0)
    assert stats["test_hits"] == 4


def test_langsmith_contract():
    class Fake:
        def create_dataset(self, **kw):
            return SimpleNamespace(id=12)

        def create_examples(self, dataset_id, examples):
            self.examples = examples

        def evaluate(self, fn, data, evaluators, **kw):
            assert data == 12
            return [
                evaluators[0](fn(r["inputs"]), r["outputs"])["score"]
                for r in self.examples
            ]

    assert upload_fixture_results(
        Fake(),
        [
            {"name": "a", "reported": ["rule"], "expected": "rule"},
            {"name": "b", "reported": [], "expected": "miss"},
        ],
    ) == [1, 0]
