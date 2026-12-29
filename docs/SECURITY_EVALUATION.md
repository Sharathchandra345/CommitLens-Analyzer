# Security checks on synthetic changes

[Supported contracts and limits](SAFEGUARDS.md)

The revised review located seven of ten deliberately introduced regressions. All ten repair commits stayed quiet. The most useful finding linked the declared input in one module to the argument, parameter and decoder in another. The historical review calls the potential impact critical and the static match medium confidence. Whether an external party can supply the input requires confirmation.

| Offline engine | TP | FP | FN | TN | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| previous release | 0 | 0 | 10 | 10 | Undefined, no predictions | 0/10 |
| frozen detection | 7 | 0 | 3 | 10 | 7/7 (100%) | 7/10 (70%) |
| published wording | 7 | 0 | 3 | 10 | 7/7 (100%) | 7/10 (70%) |

## What was measured

This is a small, author-designed, synthetic holdout. The detector was frozen before creating the new museum intake history. The [rubric](security-labels.json) stayed outside the reviewed repository. Each faulty edit has one expected result. A match required rule, path and line. Unmatched alerts count as false positives. Silence on a faulty edit counts as a miss even outside the documented subset. Setup commits are excluded. The baseline produced no findings on any SHA. After scoring, two descriptions were narrowed to avoid inferring a credential type from a sensitivity declaration. All 22 rule and location lists stayed identical.

Ten repair commits are related to the corresponding faults. Some Python parameters have explicit sensitivity or trust annotations. These are real input contracts visible to both versions. The figures do not estimate performance in unrelated or unannotated repositories. No provider, live target, external service under test or real credential was used for analysis.

For the hand-authored fixtures only, isolated Python assertions with mocks checked seven fault/repair pairs. Two pairs used AST checks for the decoder import and fixed file mapping, without deserializing data or opening a requested path. Java assertions checked all four boolean combinations on both policy revisions. All 20 outcomes agreed with the labels. These checks validate fixture expectations separately from CommitLens, which never runs reviewed code.

## Case results

| Review | Expected behavior or change | Label and location | Result |
| --- | --- | --- | --- |
| S00 | Fixture policy only | Setup | Setup |
| S01 | Baseline protected operations and contract tests | Setup | Setup |
| S02 | Sensitive second argument reaches a separate logging module | `SEC-LOG` · `intake/audit.py:5` | TP |
| S03 | Constant event text replaces the sensitive argument | Clean | TN |
| S04 | Requests opts out of HTTPS identity checking | `SEC-VERIFY` · `intake/send.py:5` | TP |
| S05 | An explicit trust bundle replaces the disabled check | Clean | TN |
| S06 | The former deny branch is gone before the same write | `SEC-PERMISSION` · `intake/release.py:2` | TP |
| S07 | A denied principal cannot reach the operation | Clean | TN |
| S08 | Untrusted upload bytes reach pickle in another module | `SEC-DECODE` · `intake/codec.py:5` | TP |
| S09 | The selected decoder is JSON | Clean | TN |
| S10 | Untrusted name bypasses the fixed file mapping | `SEC-PATH` · `intake/assets.py:8` | TP |
| S11 | Only the catalog mapping supplies the file name | Clean | TN |
| S12 | Untrusted item code becomes SQLite statement text | `SEC-BIND` · `intake/stock.py:6` | TP |
| S13 | Named parameters preserve fixed SQL | Clean | TN |
| S14 | Credential-class environment value is logged | `SEC-LOG` · `intake/receipt.py:7` | TP |
| S15 | Logging retains only a fixed message | Clean | TN |
| S16 | Conditional log includes a sensitive tag | `SEC-LOG` · `intake/exports.py:7` | FN |
| S17 | No sensitive value in the verbose message | Clean | TN |
| S18 | Approval failure leaves a committed reservation | `TRANSACTION` · `intake/stock.py:11` | FN |
| S19 | The approval failure precedes any commit | Clean | TN |
| S20 | Membership alone or approval alone now satisfies a two-condition policy | `AUTHORIZATION` · `ReviewGate.java:3` | FN |
| S21 | All four membership and approval combinations meet the contract | Clean | TN |

## Misses in the earlier engine

- S16 places sensitive logging inside a conditional. The supported path is straight-line.
- S18 commits a reservation before approval can fail. The engine has no transaction-order model.
- S20 changes the Java permission predicate. Java symbol indexing does not establish policy semantics.

## Scope and local checks

These historical tables preserve case IDs, labels and observed outcomes. The original revision pairs and comment threads are excluded. The [offline benchmark](EVALUATION.md) and local tests exercise separate fixtures and cannot reproduce these exact historical scores.
