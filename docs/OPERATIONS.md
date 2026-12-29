# Delivery and trust boundaries

Run an installed, reviewed release from a trusted directory outside the target checkout. Use a dedicated full, preferably bare, clone with trusted Git configuration, credential helper, dependencies and object database. Never run Python from a pushed revision. Avoid editable installs pointing at auto-updated code. Reviewers on different machines must coordinate to avoid simultaneous writes.

## GitHub access

Use a repository-restricted token or installation token in GITHUB_TOKEN for REST. GitHub documents Metadata read for listing and Contents read for creating [commit comments](https://docs.github.com/en/rest/commits/comments). The publisher uses neither editing nor deletion. Git HTTPS fetch separately uses your configured noninteractive Git credential helper. Tokens belong in an OS secret manager or a short-lived process environment. Never place them in Git URLs, scripts, fixtures or arguments. The author is the token owner. CommitLens marks each role with a hidden repository and SHA key. A real bot identity requires app installation credentials.

```sh
commitlens review SHA --repo PATH
commitlens review SHA --repo PATH --publish OWNER/REPO
commitlens poll OWNER/REPO --repo PATH --branch main --start PREVIOUS_SHA --limit 10
commitlens poll OWNER/REPO --repo PATH --branch main --interval 120
```

Replace uppercase placeholders. Publishing requires a matching private repository and a commit reachable through its API. Choose the exact target deliberately, particularly for shared history across forks. One summary plus up to one high-confidence inline comment. Anchors use the server's own patch, skip merge patches and missing context, and count diff rows from the first hunk. Source links pin parent evidence for removals. Pagination stops safely at 10,000 comments. A contributor can spoof a marker, so use a trusted private repository.

## Poll semantics

One poll by default. With an interval, use Ctrl+C to stop. No service installation or open network port. Choose the last reviewed SHA on the first invocation. `--start empty` explicitly includes every reachable commit, even old history. Later invocations use SQLite state in the Git directory and ignore the initial boundary. One stream per owner/repository and branch. The worker fetches that branch to a private refs/commitlens namespace and never updates the worktree or local branches. It computes the full topologically ordered difference including merged side commits. Unlike an event payload, it has no 2,048-entry membership cutoff. Listing cost and queue size still scale with history. Limit delivery to 1–100 per pass. Empty or unchanged tips produce no writes. Commits lost between polls by force pushes or deletion cannot be recovered. Non-fast-forward updates fail closed. Inspect and use a new clone with an explicit baseline to resume.

Queue insertion and cursor advancement share one transaction. Each delivery holds a SQLite writer lock until the entry is removed. A crash leaves the entry pending. Re-running lists markers before posting and can resume a missing inline comment. GET retries transient failures up to twice with bounded backoff. Long rate-limit delays, write failures and unavailable history stop the command with the queue intact. Check GitHub and resume after the limit resets. There is no API-level exactly-once guarantee across concurrent clients or an ambiguous server response. Use one publisher. Comments never update refs and cannot trigger another poll.

## Scope and removal

Only GitHub requests transmit review information by default when explicitly publishing. This includes paths, symbols, line numbers and selected test names. Keep secrets out of identifiers and file names. For [optional triage](TRIAGE.md) review the separate data policy. Git hooks, text conversion, external diff programs, lazy fetches and recursive submodules are disabled during inspection. Never trust an arbitrary .git directory. Local Git config and external credential helpers are trusted. Parsing has source budgets, not a hostile-input sandbox.

Stop the poller before removing the environment. Use `python -m pip uninstall commitlens` inside the virtual environment or discard the dedicated environment. Discard a dedicated disposable analysis clone to remove its cache, queue and fetched refs. Preserve pending work first. Removing local state does not delete existing comments. Revoke unused tokens in GitHub.
