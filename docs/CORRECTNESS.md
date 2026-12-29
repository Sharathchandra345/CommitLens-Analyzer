# Correctness checks · 26 December 2026

## Museum loans · final paired check

**Six of eight reproduced defects caught, up from one on the same 20 commits.** Both versions left all ten clean controls unflagged. One setup change and one missing-test scenario are separate from defect counts. Neither reviewer identified the missing distance-rate assertion. Selecting a test file does not prove that a branch is covered.

| Reviewer | True positives | False positives | False negatives | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline | 1 | 0 | 7 | 1/1 | 1/8 (12.5%) |
| Frozen | 6 | 0 | 2 | 6/6 | 6/8 (75%) |

Both reviewers found the Java argument mismatch. The five additional detections were the donor guard deletion, a new required owner, a narrowed weight type, a removed insurance property in a closed object, and a nested JSON lookup against a scalar. H9 is an important control. Removing a property with extra keys allowed kept the request valid. H14 needs a business rule for closing time. H16 dereferences a nullable value after another statement, outside the entry check. No detector was changed after these results.

The analyzer was frozen before authoring this small, synthetic batch. [External probe labels](H-truth.json) were recorded before review, outside the fixture checkout. The same author designed the cases and rules. This is a targeted check of supported and unsupported patterns, not an external benchmark. Each defect was confirmed by a Python exception, Java compiler error or failed assertion. Schema cases used an isolated `jsonschema==4.26.0` oracle. The engine itself uses only local syntax and JSON data. No hosted service ran.

| Case | Expected | Baseline | Frozen engine | Suggested tests |
| --- | --- | --- | --- | --- |
| H0 | **setup** · Museum request passes original loan contract | — | — | GalleryTest.java, test_museum.py |
| H1 | **bug** · Missing donor now reaches strip (AttributeError) | Miss | PY-NULL-GUARD `studio/printout.py:2` | test_museum.py |
| H2 | **clean** · Replacement default handles missing donors | Clear | Clear | test_museum.py |
| H3 | **bug** · Current payload has no newly mandatory owner (ValidationError) | Miss | JSON-REQUIRED `studio/loan.schema.json:18` | test_museum.py |
| H4 | **clean** · Owner and origin both optional | Clear | Clear | — |
| H5 | **bug** · Fractional weight fails narrowed integer type (ValidationError) | Miss | JSON-TYPE `studio/loan.schema.json:8` | test_museum.py |
| H6 | **clean** · Decimal weights permitted again | Clear | Clear | — |
| H7 | **bug** · Request still supplies insured in closed object (ValidationError) | Miss | JSON-EXTRA `studio/loan.schema.json:11` (parent) | test_museum.py |
| H8 | **clean** · Open object accepts legacy insurance field | Clear | Clear | — |
| H9 | **clean** · Open object still accepts weight despite property removal | Clear | Clear | — |
| H10 | **bug** · Duration reader still indexes storage.days (TypeError) | Miss | JSON-LOOKUP `studio/hours.json:1` (parent) | test_museum.py |
| H11 | **clean** · Reader migrated with expected duration | Clear | Clear | test_museum.py |
| H12 | **bug** · Existing one-argument packing caller no longer compiles (cannot be applied) | API-ARITY `Gallery.java:6` | API-ARITY `Gallery.java:6` | GalleryTest.java |
| H13 | **clean** · Packing test passes explicit capacity | Clear | Clear | GalleryTest.java |
| H14 | **bug** · Gallery rejects valid closing-hour return (AssertionError) | Miss | Miss | GalleryTest.java |
| H15 | **clean** · Closing hour accepted again | Clear | Clear | GalleryTest.java |
| H16 | **bug** · After formatting setup the absent slot now reaches upper (AttributeError) | Miss | Miss | test_museum.py |
| H17 | **clean** · Missing shelf returns a dash | Clear | Clear | test_museum.py |
| H18 | **gap** · New distance rate has no assertion beyond ten km | Gap missed | Gap missed | test_museum.py |
| H19 | **clean** · New assertion covers the distance branch | Clear | Clear | test_museum.py |

## Earlier acceptance phase · first 37 commits

**The revised engine caught four of seven defects in the fresh library history.** It missed a Python null-handling regression, an incompatible JSON change and a due-date boundary. The original engine caught one of the same seven and raised a false alarm on a copied list. Neither version recognized the missing archive test.

The [parcel](B-truth.json) and [library](F-truth.json) labels were recorded outside the fixture history before each review.

### Earlier paired comparison

| History | Reviewer | TP / FP / FN | Defect recall | Precision | Clean commits flagged | Coverage gaps flagged |
| --- | --- | --- | --- | --- | --- | --- |
| Parcel desk · baseline | Original | 2 / 1 / 5 | 2/7 | 2/3 | 1/8 | 0/1 |
| Parcel desk · development rerun | Revised | 6 / 0 / 1 | 6/7 | 6/6 | 0/8 | 0/1 |
| Library · fresh comparison | Original | 1 / 1 / 6 | 1/7 | 1/2 | 1/9 | 0/1 |
| Library · fresh comparison | Revised | 4 / 0 / 3 | 4/7 | 4/4 | 0/9 | 0/1 |

Count a hit only for the correct regression and source location. A relevant test suggestion alone scores no hit. The three setup commits and two coverage gaps are separate from functional defects and clean controls. Both versions suggested a test file on each gap without identifying the missing assertion. A clear result means no rule fired. Clean means the intended change passed its focused probe, not that every behavior was proven correct.

The parcel rerun used known cases. Library examples were written after the reviewer was frozen.

## B · Parcel desk

The first two hits linked the required arguments to `quote.py:5` and `DeskTest.java:5`. B14 and B15 show why the original warning was misleading. A copied list was safe. Removing the copy exposed an unchanged write. The revised analysis handles direct rebindings and compares the parent's default usage. Branch-sensitive alias analysis remains unsupported.

| Case | Expected | Original | Revised | Suggested tests |
| --- | --- | --- | --- | --- |
| B0 | **setup** · Empty root | — | — | — |
| B1 | **setup** · Runnable parcel desk and test harness | — | — | DeskTest.java, test_parcel.py |
| B2 | **bug** · Required fuel argument breaks quote.py:5 (TypeError) | Hit · API-ARITY `rates.py:5` | Hit · API-ARITY `rates.py:5` | test_parcel.py |
| B3 | **clean** · Default preserves one-argument caller | Clear | Clear | test_parcel.py |
| B4 | **bug** · Dispatch.accepts now needs two arguments at DeskTest.java:5 (cannot be applied) | Hit · API-ARITY `Dispatch.java:2` | Hit · API-ARITY `Dispatch.java:2` | DeskTest.java |
| B5 | **clean** · Overload keeps existing caller valid | Clear | Clear | — |
| B6 | **bug** · Null recipient now reaches isBlank (NullPointerException) | Miss | Hit · JAVA-NULL `Labels.java:3` | DeskTest.java |
| B7 | **clean** · Early return protects second condition | Clear | Clear | DeskTest.java |
| B8 | **bug** · No tier export in local rates module (ImportError) | Miss | Hit · PY-IMPORT `summary.py:1` | — |
| B9 | **clean** · Actual band export is aliased locally | Clear | Clear | test_parcel.py |
| B10 | **bug** · Index reaches counts.length (ArrayIndexOutOfBoundsException) | Miss | Hit · JAVA-BOUND `Bins.java:4` | DeskTest.java |
| B11 | **clean** · Enhanced loop covers each bin once | Clear | Clear | DeskTest.java |
| B12 | **bug** · Unmigrated settings reader still requires max_weight (KeyError) | Miss | Miss | — |
| B13 | **clean** · Compatibility key restores lookup | Clear | Clear | — |
| B14 | **clean** · Copy before mutation keeps calls independent | False alarm · PY-DEFAULT `notes.py:1` | Clear | — |
| B15 | **bug** · Repeated calls leak earlier tags after copy removed (AssertionError) | Miss | Hit · PY-DEFAULT `notes.py:1` | — |
| B16 | **clean** · Fresh local list per invocation | Clear | Clear | — |
| B17 | **gap** · New heavy rate lacks a test at weight 26 | Gap missed | Gap missed | test_parcel.py |
| B18 | **clean** · Covers the new heavy price | Clear | Clear | test_parcel.py |

## F · Library catalogue

F1 links a removed keyword to `shelf.py:5`. F3 identifies the right side of an OR that executes on null. F5 traces a missing constant to its surviving relative import. F7 identifies a counted loop that reaches array length. The revised checks deliberately skip unknown module exports, dynamic runtime dispatch and complex loops. F9 and F13 still suggested useful tests despite missing the defect. F11 received no targeted test.

| Case | Expected | Original | Revised | Suggested tests |
| --- | --- | --- | --- | --- |
| F0 | **setup** · Reading room contract and initial tests | — | — | LoanTest.java, test_reading.py |
| F1 | **bug** · shelf.row passes removed keyword title (TypeError) | Hit · KEYWORD-RENAME `catalog/cards.py:4` | Hit · KEYWORD-RENAME `catalog/cards.py:4` | test_reading.py |
| F2 | **clean** · Caller migrated to new keyword | Clear | Clear | test_reading.py |
| F3 | **bug** · Null token reaches length through OR (NullPointerException) | Miss | Hit · JAVA-NULL `Loan.java:3` | LoanTest.java |
| F4 | **clean** · Null short-circuits before isEmpty | Clear | Clear | LoanTest.java |
| F5 | **bug** · Relative import still asks for deleted constant (ImportError) | Miss | Hit · PY-IMPORT `catalog/cards.py:1` | test_reading.py |
| F6 | **clean** · Alias for replacement constant resolves | Clear | Clear | — |
| F7 | **bug** · One past final payment index (ArrayIndexOutOfBoundsException) | Miss | Hit · JAVA-BOUND `Balance.java:4` | LoanTest.java |
| F8 | **clean** · Inclusive limit is final valid index | Clear | Clear | LoanTest.java |
| F9 | **bug** · Missing author reaches strip (AttributeError) | Miss | Miss | test_reading.py |
| F10 | **clean** · Missing author now normalized | Clear | Clear | test_reading.py |
| F11 | **bug** · Nested loan.days changed to scalar (TypeError) | Miss | Miss | — |
| F12 | **clean** · Reader accepts old and new shapes | Clear | Clear | — |
| F13 | **bug** · Day 14 incorrectly treated as overdue (AssertionError) | Miss | Miss | LoanTest.java |
| F14 | **clean** · Includes day 14 again | Clear | Clear | LoanTest.java |
| F15 | **clean** · Copy constructor prevents cross-call leakage | False alarm · PY-DEFAULT `catalog/cards.py:8` | Clear | test_reading.py |
| F16 | **gap** · Archive-only duration has no dedicated assertion | Gap missed | Gap missed | test_reading.py |
| F17 | **clean** · New archive assertion covers the added branch | Clear | Clear | test_reading.py |

## Scope and local checks

These historical tables preserve case IDs, labels and observed outcomes. The original revision pairs and comment threads are excluded. The [offline benchmark](EVALUATION.md) and local tests exercise separate fixtures and cannot reproduce these exact historical scores.
