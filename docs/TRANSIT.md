# Branches, transaction order and Java gates

[Rule boundaries](SAFEGUARDS.md)

## Paired offline results

| Batch | Engine | TP | FP | FN | TN | Precision | Recall |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| New transit cases | Baseline | 0 | 0 | 9 | 10 | Undefined | 0/9 |
| New transit cases | Revised | 8 | 0 | 1 | 10 | 8/8 | 8/9 (88.9%) |
| Earlier museum cases | Baseline | 7 | 0 | 3 | 10 | 7/7 | 7/10 |
| Earlier museum cases | Revised | 10 | 0 | 0 | 10 | 10/10 | 10/10 |

The museum batch was known during development. Its original [scoring summary](SECURITY_EVALUATION.md) records the initial misses. S16 now links the conditional log. S18 reports a changed call order and a possible partial update. S20 proves two changed Boolean outcomes, with no linked caller. Those last two findings do not establish runtime harm.

The new batch is an author-designed synthetic holdout. The same author created the examples and implementation. The cases and [external scoring labels](transit-labels.json) were frozen before implementation, outside the snapshots. Neither corpus is representative of production incidence. The nine paired repairs share context with the faults. The tenth control changes an unrelated selection predicate.

A hit requires the expected rule and current file and line at the operation or in its explicit evidence. F03 changes the calling argument in a separate file from the logger. Extra findings count as false positives. Setup is excluded. Earlier rubric categories TRANSACTION and AUTHORIZATION map to SEC-ORDER and SEC-GATE. Both engines ran on the same immutable pairs without hosted calls.

**Miss F17.** The three-input inspection predicate includes negation and mixed operators. The reviewer abstains outside two simple inputs. The separate truth table confirmed the change. The rules were left frozen after scoring.

## Contract checks

For these pinned, self-authored fixtures only, separate checks used synthetic markers on both logging paths, doubles that fail on the second transaction step and Java truth tables with a harmless callback. All nine faulty versions violated their fixture contracts. All ten controls satisfied theirs. CommitLens itself reads Git data only.

| Case | Independent label | Revised result |
| --- | --- | --- |
| F00 | Setup | Setup |
| F01 | Debug path retains the full pass number | TP · `SEC-LOG` |
| F02 | Overwrite both branches with public status text | TN |
| F03 | Return path sends the private serial to another module | TP · `SEC-LOG` |
| F04 | Use a fixed status for the receipt | TN |
| F05 | Audit branch emits full tag | TP · `SEC-LOG` |
| F06 | Replace audit detail with a constant | TN |
| F07 | Conditional expression forwards the private code | TP · `SEC-LOG` |
| F08 | Keep retirement status independent of the pass code | TN |
| F09 | Pending entry can survive a failed delete | TP · `SEC-ORDER` |
| F10 | Keep shift and queue writes together | TN |
| F11 | History failure leaves an update committed | TP · `SEC-ORDER` |
| F12 | Restore history before commit | TN |
| F13 | A validation failure can follow a committed reservation | TP · `SEC-ORDER` |
| F14 | Validate the exchange before persistence | TN |
| F15 | Either prerequisite now admits printing | TP · `SEC-GATE` |
| F16 | Require both conditions before issuing | TN |
| F17 | Inspection accepts unassigned on-duty staff | FN |
| F18 | Reinstate inspection duty and assignment requirements | TN |
| F19 | Unrelated UI state has no policy role | TN |

## Public history, negative controls only

Three documented, unrelated algorithm fixes from TheAlgorithms/Python were checked in the actual parent-to-fix direction. Each changed one Python file. Both versions produced **0 alerts across 3 fixes**. These are negative controls for unrelated alerts. There are no positive security labels here, so they contribute no security recall or precision estimate. They do not establish absence of other defects.

| Published fix | Parent | License at fix |
| --- | --- | --- |
| [Wiggle sort negative indexing](https://github.com/TheAlgorithms/Python/commit/b0e607a1b27c480cbb694be63282ab765811a490) | [e7015a7](https://github.com/TheAlgorithms/Python/commit/e7015a7ca13e20e6313862555ce4be0d2ebf24ec) | [MIT](https://github.com/TheAlgorithms/Python/blob/b0e607a1b27c480cbb694be63282ab765811a490/LICENSE.md) |
| [Boyer–Moore search shifts](https://github.com/TheAlgorithms/Python/commit/7a924bb5fc2d80b673962712876117af2cff04cb) | [3206395](https://github.com/TheAlgorithms/Python/commit/3206395daf62db8e2eb9a223e0e71440c97bdec2) | [MIT](https://github.com/TheAlgorithms/Python/blob/7a924bb5fc2d80b673962712876117af2cff04cb/LICENSE.md) |
| [Trailing zeros for zero input](https://github.com/TheAlgorithms/Python/commit/683856c3b7a381403b0ad33df89516b3b0dcd67a) | [0946da0](https://github.com/TheAlgorithms/Python/commit/0946da011904ede7492d0d83b6d8127a21ff91a4) | [MIT](https://github.com/TheAlgorithms/Python/blob/683856c3b7a381403b0ad33df89516b3b0dcd67a/LICENSE.md) |

Only the corresponding before and after file blobs were read. Their Git object IDs matched the upstream metadata. Each pair was materialized as two local Git trees in a bare scratch repository preserving the path. This omits unchanged modules and repository-wide call context. No upstream checkout, execution, probing, comment or push took place.

## Scope and local checks

These historical tables preserve case IDs, labels and observed outcomes. The original revision pairs and comment threads are excluded. The [offline benchmark](EVALUATION.md) and local tests exercise separate fixtures and cannot reproduce these exact historical scores.
