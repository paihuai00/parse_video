# Execution and validation

1. Read specs/research, preserve unrelated changes; approved planning artifacts and real context manifests before start.
2. Add bounded safe telemetry and validated observation settings.
3. Instrument caller/shared parse work, providers/XHS attempts, publication metadata and media lifetime without transport policy changes.
4. Add deterministic offline tests for threshold completion/cancellation, safe size limits, association and transport invariants.
5. Run ruff format/check, mypy app, pytest -q, compileall, OpenAPI JSON validation; fix and record exact outcomes.
6. Sync logging spec and validation record, notify primary session. No archive, Git writes or VPS changes before independent review.

## Local completion

Steps1–5 complete; spec and validation record synchronized. Full suite539 passed; see validation.md for exact checks, ownership and limits. Await primary independent review before Git or VPS operations. Task stays in_progress; no archive or journal.

## Independent review corrections

Completed required threshold/overage and encoded-title corrections, expanded focused tests25→43; final full suite557 passed. Logging spec definitions now distinguish current idle from historical peaks and preserve bounded trigger evidence under clipping. See validation.md. No Git writes or deployment; await independent re-review.
