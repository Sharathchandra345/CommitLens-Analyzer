# Optional hosted prioritization

Install `python -m pip install '.[ai]'`. Only after authorizing a paid OpenAI request, supply OPENAI_API_KEY through the process environment and run `commitlens review HEAD --allow-hosted-triage MODEL` with a structured-output chat model ID. No command in the offline demo needs credentials. The poller stays offline for analysis.

LangGraph passes state through risk inventory, call/test investigation, selection and verification. A read-only LangChain tool retrieves linked tests and caller counts for one candidate. It cannot open files or dispatch commands. The model receives a fresh random ticket, rule IDs, confidence, parent flags, capped counts and anonymous candidate/test IDs. It cannot see source, paths, symbols, SHA, commit messages, raw risk strings or test contents. Even this metadata can reveal defect patterns. Never use the flag without consent.

A single request is bounded to eight candidates, twelve tests, 4,096 characters of JSON context, 256 output tokens, 20-second SDK timeout and zero SDK retries. An allowlist maps each rule to a test strategy. The verifier checks the ticket, snapshot pair, immutable finding (including exact line and path), compatible strategy and direct test association. Text comes exclusively from local templates. A refusal, failed call or invalid selection preserves the offline review. Prioritization cannot add findings or improve detection recall.

Tracing is explicitly disabled around triage. No arbitrary tool calls, free-form model output, live credentials or sample secrets are needed by tests. The mock transport exercises SDK serialization and parsing. It provides no evidence of provider availability, accuracy or cost.
