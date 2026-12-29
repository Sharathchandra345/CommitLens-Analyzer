# CommitLens

CommitLens reviews each Git commit against its parent, follows changed Python and Java APIs to likely callers, and recommends tests. It runs offline and can publish directly on a private GitHub commit. No PR, server, Docker or model key is required.

[Milestones and snapshot checks](CHANGELOG.md) · This AI-assisted reconstruction presents selected development milestones. Historical author and committer dates are inherited verbatim from the corresponding original revisions. The selected snapshots were reconstructed later; the publication commit is dated when prepared.

![Rendered result of the offline synthetic demo: evidence, impact, fix and regression test](docs/screenshots/offline-review.png)

The image is a presentation of actual offline demo output, not a GitHub screenshot. Try the offline demo below to reproduce the synthetic finding.

## Security reviews

The cross-file review follows a declared untrusted input from the caller to a decoder. The permission review links the deleted check in the parent to the remaining operation. Each gives the condition for harm, a fix and a targeted regression test. Severity describes possible impact. Confidence describes the static evidence.

CommitLens now follows conditional logging across modules, compares transaction order and links a Java gate to its guarded call.

On a [fresh synthetic batch](docs/TRANSIT.md), the revised engine matched **8 of 9** regressions, up from zero. Neither version flagged any of the ten controls. A three-input Java policy change was missed. The [earlier batch](docs/SECURITY_EVALUATION.md) improved from 7/10 to 10/10 on replay. Some checks require [explicit trust annotations](docs/SAFEGUARDS.md). Only analyze code you are authorized to review.

## Run it

Use Git and Python 3.11+ in a trusted clone. Initial installation needs a package index or cached wheels. The installer creates .venv and runs the offline demo.

**Windows PowerShell**

```powershell
./install.ps1
./.venv/Scripts/commitlens.exe demo
./.venv/Scripts/commitlens.exe review HEAD --json
```

If Python is outside PATH, use `./install.ps1 -Python 'C:\path\to\python.exe'`.

**Linux**

```sh
sh install.sh
. .venv/bin/activate
commitlens demo
commitlens review HEAD --json
```

`demo` creates a temporary two-commit repository. It flags a zero divisor on line 2 without executing the fixture. Run the HEAD examples only inside a trusted Git repository with commits. Use `--repo PATH` for a separate trusted clone.

With the environment activated, run `python -m pytest -q` for tests and `python -m commitlens.evaluate` for the [fixture benchmark](docs/EVALUATION.md). Install `python -m pip install '.[test,ai]'` to include the optional provider tests. Reinstall after changing the trusted package.

## How it works

```mermaid
flowchart TD
    A[Local SHA] --> C[Read commit and first parent]
    B[Private branch poll] --> Q[Queue new SHAs in Git order]
    Q --> C
    C --> D[Changed lines and Python rules]
    C --> E[Python AST and Java Tree-sitter]
    E <--> F[(SQLite blob facts)]
    E --> G[Resolve calls and select tests]
    D --> H[Typed review]
    G --> H
    H --> I[Markdown or JSON]
    H -->|Explicit consent and no security findings| J[Anonymous triage choices]
    J --> K[Verify or abstain]
    K --> I
    I -->|Publish| L[Check SHA markers and server patch]
    L --> M[GitHub commit comments]
```

The [operator guide](docs/OPERATIONS.md) covers private authentication, polling, retries, trust boundaries and uninstall. [Hosted triage](docs/TRIAGE.md) is optional. It can prioritize verified findings. The publication worker uses offline analysis only.

## Evidence and limits

| Signal | Evidence |
| --- | --- |
| Python permission guard or HTTPS verification change | Parent guard and remaining operation, or a literal verification override |
| Sensitive logging, SQL construction, file reads or deserialization | Recognized source and operation with up to one imported call |
| Python syntax, zero divisor, shared default mutation, swallowed exception | Source location, enclosing symbol, confidence and suggested check |
| Broken local imports | Explicit Python import with no binding in a statically enumerable local module |
| Lost Python null fallback | Matching function signature, prior guard and newly exposed first access |
| JSON contract break | Unchanged literal reader or validator and a concrete payload accepted by the previous schema |
| Java null guard or array bound | Short-circuit condition and receiver, or a simple counted loop and matching array read |
| Removed API, incompatible positional range or removed Python keyword | Current or parent declaration and current call site |
| Likely test impact | Explicit import and call candidates, reverse file edges up to three hops and Python filename matches |

The index handles top-level Python functions, explicit imports and single Java method declarations with class-qualified or same-class calls. Generated code, reflection, shadowing, overloads and dynamic receivers remain outside reliable coverage. JSON checks support a [limited object schema and literal lookups](docs/EVALUATION.md). File moves look like deletion and addition. Only regular UTF-8 source blobs are analyzed. Mode-only changes, submodules and symlinks are outside the report.

Limits include 256,000 bytes per source, 8 MB and 800 entries per analysis pass, and 500 impact candidates in the JSON report. Tree enumeration and reachability still scale with repository history. A partial or clean report offers no guarantee. The analyzer never runs the recommended tests.

## Historical correctness checks

The [case tables](docs/CORRECTNESS.md) separate three batches. In the museum batch the revised reviewer found six of eight reproduced defects, up from one. Neither version flagged any of the ten clean changes. Both missed a separate test coverage gap.

These synthetic results are separate from the [earlier 16-case development benchmark](docs/EVALUATION.md). No live model accuracy was measured.

## Design decisions

Read Git objects directly from a complete trusted clone. Compare the root with an empty tree, ordinary commits with their parent and merges with parent one. A merge review can overlap its branch reviews. Ignore the working tree. Never run code from an analyzed revision.

Use a Python CLI, Python's AST, Tree-sitter Java and a local SQLite cache of per-blob facts. Resolve edges per snapshot so deleted definitions remain visible in the parent. Prefer a small set of explainable checks to an opaque score. Keep model dependencies optional.

Publish one Markdown summary at the exact SHA. Use immutable source links and at most one high-confidence inline finding when the server patch maps unambiguously. Deduplicate by repository, SHA and comment role. Serialize publishers. No PR, web server or tracking commits.

## Research notes

- [Commit comments](https://docs.github.com/en/rest/commits/comments) documents POST /repos/{owner}/{repo}/commits/{commit_sha}/comments with Contents read for creation and Metadata read for listing. Use path and diff position. The file line parameter is being retired. Verify returned anchors on a controlled commit.
- [Push triggers](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#push) identify the updated tip. [Payload limits](https://docs.github.com/en/webhooks/webhook-events-and-payloads#push) cap the commit list at 2,048. Derive membership from Git reachability, with a trusted initial boundary for a new ref. A local branch poller avoids inbound webhooks and running pushed workflows.
- [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) supports explicit state transitions. Bound retrieval and require independent deterministic verification. [Evaluation guidance](https://docs.langchain.com/oss/python/langchain/test/evals) motivates testing the trajectory as well as the answer. No private source to hosted services by default.

## License

Original project code is MIT-licensed; installed third-party dependencies retain their own licenses. See [LICENSE](LICENSE).
