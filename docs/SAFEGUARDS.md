# Defensive review of changed code

Only inspect repositories you are authorized to review. Use a trusted installation outside the inspected clone. The reader uses immutable Git objects. It does not import the revision, connect to a target, validate credentials, probe endpoints or run payloads.

Run `commitlens review SHA --repo PATH`. Add `--json` for all typed records, including evidence locations and test advice. The [private publisher](OPERATIONS.md) uses the same offline pipeline. Review the consent and data-handling rules below first.

## Reading a finding

Each security finding separates a source-level observation from its possible runtime consequence. Severity describes potential harm if the stated prerequisites hold. Confidence describes the static match. A high-confidence literal option is observable in source. A medium-confidence link across imported functions still needs confirmation of runtime binding. The reviewer makes no claim that a system was compromised.

The summary ranks by severity, prioritizes security within a tier and shows up to three distinct locations. It includes a direct remedy and a benign regression check. Source, argument, parameter and operation links refer to the exact SHA. A removed permission guard links its parent. An optional inline action uses an added row in GitHub's patch. All checks are static.

## Conditional paths and policy comparisons

**SEC-LOG** can follow a parameter truth test, its negation, an early exit, and a conditional expression assigned to a name. Then and Else describe the true and false edges, including fall-through. Each branch gets separate bindings. Repeated tests of the same parameter must agree. A constant replacement removes the original flow. An unknown transformation ends propagation without certifying that it sanitized anything. A separate unmasked path still counts.

The walk visits up to seven forks per function. It stops on unsupported control flow, reassigned predicates or opaque tests. One imported positional call of at most 16 arguments can link two functions. Known literal arguments rule out inconsistent callee branches. Unknown argument relationships, mutable conditions and runtime dispatch can invalidate a possible route. Some routes can be missed when the budget is reached.

**SEC-ORDER** compares three top-level calls on one parameter. An explicit commit must move from last to second with both remaining calls unchanged and a shared input. The two operations must be recognized write and related method names or literal write statements on an annotated SQLite connection. Method names suggest intent. Confirm transaction boundaries and persistence before treating this as a partial update.

**SEC-GATE** compares a single direct Java return of two distinct primitive Boolean parameters in order. A unique static permission-style method must change AND to OR. A cross-file link requires an unchanged class-qualified caller with distinct Boolean arguments, a direct positive condition and an immediate guarded call. A gate or policy class without such a caller gets a medium-severity truth-table observation only. Operators with more operands, overloads, dynamic dispatch and policy intent remain unresolved. See the [paired results](TRANSIT.md).

## Supported Python contracts

| Rule | Required evidence | Important abstention |
| --- | --- | --- |
| SEC-PERMISSION | A leading negative permission predicate raising PermissionError disappears. Signature and remaining AST match. | Changed business logic or a replacement guard |
| SEC-VERIFY | A recognized Requests method explicitly sets verification to false | No inference from runtime config |
| SEC-LOG | A recognized credential environment read or sensitive parameter reaches a module logging call | Unknown formatting functions or redaction helpers |
| SEC-BIND | An untrusted value becomes part of a single-interpolation statement passed to execute on an annotated SQLite cursor or connection | Bound values, dynamically selected database adapters |
| SEC-PATH | An untrusted segment is joined to a Path and read directly | Indirect paths or transformed input |
| SEC-DECODE | Untrusted input reaches pickle.loads | Other decoders, unknown provenance |

Use the standard Python typing contract `Annotated[str, "untrusted"]` or `Annotated[bytes, "untrusted"]` for data crossing a trust boundary, and `Annotated[str, "sensitive"]` for values requiring confidentiality. These labels are explicit developer declarations, not a security decision. Unknown provenance is never treated as trusted. The analyzer abstains when it cannot establish the required facts.

The analysis handles ordinary undecorated top-level functions with simple positional parameters. It does not resolve closures, runtime authorization middleware, transaction isolation or races. Configuration and environment reads can have deployment-specific meaning. The permission rule recognizes has_permission, has_perm and is_authorized. A comparable pattern already present in the parent is suppressed by qualified function, rule and source function. More than one occurrence of the same pattern in that context can be collapsed or missed. Repositories with partial parse or size coverage need manual review.

## Data handling

The security extractor stores symbolic locations and structural fingerprints. It never evaluates a credential or copies its literal value into a finding. CommitLens does not upload blobs to a hosted reviewer. Hosted triage is skipped for a review containing any security finding, even if explicitly enabled. The existing graph remains optional for other review types. Ordinary code identifiers, paths, test names and revision IDs can appear in reports and the local cache. Keep secrets out of names. This feature does not remove secrets already committed, detect every hardcoded value or replace secret management.

## References

- [Requests verification behavior](https://requests.readthedocs.io/en/latest/user/advanced/#ssl-cert-verification)
- [SQLite parameter binding](https://docs.python.org/3/library/sqlite3.html#how-to-use-placeholders-to-bind-values-in-sql-queries)
- [Python serialization trust boundary](https://docs.python.org/3/library/pickle.html)
- [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) and [authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)
