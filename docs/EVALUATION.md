# Fixture evaluation

## Security checks

The [transit follow-up](TRANSIT.md) reports a new paired batch, a replay of the known cases below and three separate public algorithm fixes used as negative controls.

The [paired security report](SECURITY_EVALUATION.md) covers 22 synthetic commits. The earlier build produced no findings. The revised build matched seven exact rule and location pairs, missed three regressions and produced zero extra findings. The ten clean repairs are paired with the ten faulty revisions. Keep these results separate from the earlier contract checks below.

## Final correctness pass

The [museum comparison](CORRECTNESS.md) used 20 new commits after freezing the new checks. On the same eight reproduced failures, the baseline detected one and the revised engine detected six. Precision was 1/1 and 6/6 respectively. Recall was 12.5% and 75%. No warning fired on ten clean controls. The setup and separate coverage scenario did not enter the defect counts. These numbers describe this batch only. The previous library result remains 4/7 for the earlier engine.

**Python.** PY-NULL-GUARD matches ordinary top-level functions with unchanged arguments and an earlier constant fallback for the first positional parameter. It requires an explicit None test, nullable annotation, None default or a statically matched call passing literal None. A direct first access must replace the fallback. Guards inside more complex control flow, later statements, decorators and other argument positions can be missed. Caller resolution is approximate. A medium-confidence warning asks for a focused test.

**JSON.** JSON-LOOKUP compares a literal string-key chain in an unchanged Python reader against both snapshots. JSON-REQUIRED, JSON-TYPE and JSON-EXTRA require an unchanged direct `jsonschema.validate(instance, schema)` call and the same concrete instance in both trees. The rule checks the prior instance first and reports only a newly rejected payload. Removing a property alone can remain compatible when additional keys are allowed. See [object validation](https://json-schema.org/understanding-json-schema/reference/object) and the [Draft 2020-12 validation vocabulary](https://json-schema.org/draft/2020-12/json-schema-validation).

Supported readers are undecorated, zero-argument Python functions using straight-line `json.loads(Path("file.json").read_text())` with paths relative to the repository root. The schema must declare Draft 2020-12 and an object with top-level properties, each with one simple type. Optional keywords are required and boolean additionalProperties. Nested constraints, unions, references, dynamic paths, duplicate keys and ambiguous evidence coordinates are skipped. Findings identify potential impacts on specific consumers. The analyzer never runs validation code or fetches remote schemas. The independent fixture harness used jsonschema 4.26.0 separately.

## Earlier 16-case development benchmark

Run `python -m commitlens.evaluate` with Git installed. Each synthetic case creates a real two-commit history containing one implementation and one test candidate. It measures `analyze` on the second SHA twice. The first pass starts with an empty SQLite index. The second reuses facts. Timings exclude history creation, interpreter startup, test execution and networking. The first case includes lazy imports. p95 is nearest rank, the maximum at this sample size.

The benchmark expects up to one defect per change. A match requires the expected rule, path, line and snapshot side. Extra findings are false positives. A missing expected finding is a false negative. Test labels identify the desired file, not pass/fail results. The syntax case prioritizes compilation before tests. Overload ambiguity and a comment-only edit expect abstention from test selection.

## First Windows run

Desktop CPU, Python 3.12.16, Git 2.55.0. [Raw cases](baseline.json) include six clean and ten intentionally defective or incompatible edits. Eight hits, one false alarm on an unmodified list default, and two misses on keyword renaming and a wrong sign. Precision 88.9%, recall 80%. All 13 expected test files were selected plus one extra on invalid syntax. Cold median 301.0 ms and p95 327.4 ms. Warm median 248.5 ms and p95 277.6 ms.

These are tiny, hand-labeled development cases, not historical bugs or a generalization study. Static analysis cannot infer all functional requirements.

## Optional synthetic LangSmith experiment

With explicit permission, an authorized LANGSMITH_API_KEY and the ai extra, run `python -m commitlens.evaluate --upload-synthetic-to-langsmith`. This creates a new dataset and experiment each time. Inputs are fixed fixture IDs. Labels and replay outputs contain only rule lists. The exact-match evaluator compares rule lists, while local scoring also checks coordinates. LangSmith may record SDK environment metadata. Use an isolated environment. Without the flag this command imports no tracing SDK. The client contract is tested with a fake. No live experiment, trace upload or hosted comparison was performed.

## Follow-up on the same development cases

[Second run](refined.json) after reviewing misses. Explicit keyword removal now requires a known prior parameter and a current caller. A variadic keyword receiver or decorator suppresses this check. Mutable defaults require direct mutation evidence. An unparseable module no longer counts as evidence of a removed definition. Clean Python blobs avoid unnecessary Git diff calls.

| Metric | First | Refined |
| --- | ---: | ---: |
| TP / FP / FN | 8 / 1 / 2 | 9 / 0 / 1 |
| Precision | 88.9% | 100% |
| Recall | 80% | 90% |
| Expected tests selected | 13/13 | 13/13 |
| Extra tests | 1 | 0 |
| Cold median / p95 (ms) | 301.0 / 327.4 | 268.6 / 331.1 |
| Warm median / p95 (ms) | 248.5 / 277.6 | 213.1 / 277.6 |

The remaining wrong-sign change requires an expected behavior. No inference of production accuracy or statistically reliable speedup follows from these two runs. No AI baseline was measured.
