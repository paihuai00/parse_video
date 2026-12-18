# Validation record

Status: accepted by the coordinator after independent code, local Docker HTTP, complete-media and container-source review. The bounded rendition-selection extension was explicitly approved and implemented. No Git writes, task lifecycle/journal/archive actions, VPS changes or native fallback were performed. Existing `output/` was preserved.

## Implemented migration

- `app/config.py`: independent optional `BUGPK_API_KEY`, safe header-character validation, omitted from Settings repr.
- `app/parser/providers.py`: fixed Douyin new dyjx -> optional ifphp -> new svparse mapping, isolated headers, missing-key skip, typed nested/top-level identity and conflict checks before media I/O, and reviewed same-work MP4 selection (main plus at most the first two original backups, unchanged preflight and total deadline). Legacy Bilibili/unknown origins preserved.
- `.env.example`, `README.md`, `docs/unified-vps-media.md`, backend index/service contract: configuration and gateway contract synchronization.
- `tests/test_providers.py`, new `tests/test_config.py`, `tests/test_slow_telemetry.py`: migration, header isolation, absent credentials, terminal auth envelopes, bounded retries/deadlines, identity, whitespace/cache and existing media/telemetry regression coverage.

## Completed offline checks

Using project `.venv`:

| Check | Result |
| --- | --- |
| Focused providers/config/slow telemetry | 139 passed after rendition refinement |
| Ruff format --check app tests scripts | 60 files formatted |
| Ruff check app tests scripts | Passed |
| Mypy app | 34 source files passed |
| Pytest -q | 614 passed in 1.64 s after rendition refinement |
| Python compileall -q app tests scripts | Passed |
| Python json.tool docs/openapi.json | Passed |
| git diff --check (read-only) | Passed |

## Initial Docker failure and resolved source evidence

`docker compose build api` and `docker compose up -d --no-deps api` succeeded. Existing container was recreated with the approved locally configured key, publication remaining disabled. GET `/healthz` returned HTTP 200.

First fresh POST for sample A returned HTTP 502 `PROVIDER_EXHAUSTED` after 9.22 s. Safe telemetry identifies successful new gateway acquisition followed by `MEDIA_UPSTREAM_BAD_RESPONSE` during media probing for both dyjx and svparse. This initial acceptance failure triggered the separately reviewed rendition-selection refinement below. It was not treated as a passing result.

Read-only diagnosis of the coordinator's earlier successful provider payloads established:

| Source | Sample A | Sample B |
| --- | --- | --- |
| Main declared/actual Content-Length | 338,372,615 | 23,172,601 |
| Configured media ceiling | 209,715,200 | 209,715,200 |
| Main HTTP/type | 200 / video/mp4 | 200 / video/mp4 |
| Main ftyp major brand | QuickTime `qt  ` | QuickTime `qt  ` |
| Existing policy result | Size limit rejection; signature also unsupported | Unsupported media signature |
| First backup HTTP/type | 200 / video/mp4 | 200 / video/mp4 |
| First backup Content-Length | 71,393,220 | 2,132,315 |
| Existing first-backup preflight | Accepted `isom` MP4 | Accepted `isom` MP4 |

Both old provider payload identities match the independently resolved sample identities. The backup candidates come from those same payload objects. Prefix reads establish preflight only, not complete media retrieval. No large main file was downloaded, no rejected type was relabeled MP4, and no existing byte/type/SSRF/TLS check was relaxed.

Private evidence: `/tmp/parse-video-key-validation/A-dyjx.json` and `B-dyjx.json` (coordinator captures); `/tmp/parse-video-worker-validation/A-parse.json`, `A/B-source-preflight.json`, `A/B-source-prefix.bin`, and `backup-preflight-summary.json`; prior identity references in `/tmp/parse-video-provider-research/A-resolved.json` and `B-resolved.json`. Build log is `/tmp/parse-video-docker-build.log`. Private scripts reside only in `/tmp`. They must not be copied into versioned fixtures or logs. No secret values, real sample URLs/IDs or signed media URLs appear here.

## Reviewed refinement and successful local worker acceptance

Coordinator approved the technical refinement and clarified that identity errors are
terminal within candidate selection, while provider-level `PARSE_FAILED` retains
ordinary bounded failover. Implementation follows that distinction. No public
schema, media source sniffing, SSRF/TLS/redirect policy, byte ceiling or concurrency
was changed. `app/services/media_source.py` and `safe_http.py` were not modified.

Every ordinary Douyin video candidate, even a `.mp4` path, is actually preflighted.
Only reconciled explicit work identity permits same-payload backup use. Main stays
first, followed by at most original backup positions zero and one. Recoverable
source failures alone advance candidates; safety errors, 429 and cancellation
propagate. The caller's total parse Deadline is shared, and optional rendition
metadata remains None. Synthetic tests exercise actual `open_media_source` with
explicit offline response streams, including QuickTime, over-limit, HTML/206/403,
network/timeout, invalid destination, bounded positions/provider exhaustion and
cancellation cleanup; they do not replace preflight with an always-success stub.

Rebuilt and recreated the existing Compose `api` again after the final product
change. Container is healthy, GET `/healthz` is HTTP 200, and publication stays
false. Fresh sequential requests stayed below the observed provider QPS limit.

| Fresh local POST | HTTP / success | Identity | Media | Elapsed |
| --- | --- | --- | --- | --- |
| A, refresh=true | 200 / true | Exact authorized resolved identity | One video, zero images | 7.287 s |
| B, refresh=true | 200 / true | Exact authorized resolved identity | One video, zero images | 14.693 s |
| B with trailing ASCII space, refresh=true | 200 / true | Exact authorized resolved identity | One video, zero images | 13.010 s |

Subsequent B with refresh omitted returned HTTP 200 with cache hit, without another
provider request. Missing caller authentication returned HTTP 401 `UNAUTHORIZED`;
a private-address URL returned HTTP 400 `INVALID_URL` in the established envelope.

Independent source GETs used unchanged `SafeHTTP` and `open_media_source`, without
Range, under configured 480-second total/30-second idle and 209,715,200-byte limits.
Both reached end of body with HTTP 200 and `video/mp4`, process exit status zero.
The files remain private in `/tmp`; no full main/QuickTime file was downloaded.

| Full download | Received bytes | Content-Length | Exact length | MP4 magic | Complete top-level boxes | Elapsed |
| --- | --- | --- | --- | --- | --- | --- |
| A | 71,393,220 | 71,393,220 | Yes | Accepted isom | ftyp/moov/free/mdat, exact EOF coverage | 8.099 s |
| B | 2,132,315 | 2,132,315 | Yes | Accepted isom | ftyp/moov/free/mdat, exact EOF coverage | 0.330 s |

MP4 checks independently walked every top-level box to the exact file boundary,
requiring ftyp, moov and mdat with legal lengths. This supplements complete HTTP
length/EOF proof; no prefix or Range response was treated as a full file. No device
playback, Photos save, transcoding or full decode claim is made.

Final private evidence directory `/tmp/parse-video-worker-validation/` contains
`A-parse.json`, `B-parse.json`, `B-space-parse.json`, `B-cache.json`,
`parse-summary.json`, `A.mp4`, `B.mp4`, per-sample download summaries,
`download-summary.json` and `mp4-structure-summary.json`. Parse/download orchestration
is `/tmp/parse-video-worker-validation.py`; focused/full check outputs are
`/tmp/parse-video-focused-check.log` and `/tmp/parse-video-full-check.log`.
The coordinator may use these for independent comparison; do not copy raw responses
into versioned artifacts. Secrets are read privately from the running container's
environment; no key is saved in the evidence or printed. Local `.env` remains
ignored and mode 0600, as configured by the coordinator.

## Review and remaining limits

Worker self-validation passes for the two authorized local video samples and B's
trailing-space form. Coordinator independent diff/HTTP/media review is still pending.
Provider reliability/quotas and signed source lifetimes remain external. No live
XHS, Bilibili, unknown or Live Photo acceptance was requested; their existing offline
regressions pass. Publication-enabled local relay/device/VPS behavior was not newly
live-tested because publication remained off. Runtime media metadata still says
`verification=not_checked`; this task's private independent evidence does not change
the outward schema or promise future source availability. No registrations, payments,
new services/dependencies, native fallback, Git writes or unrelated-file changes.


## Coordinator independent final acceptance

The coordinator reviewed the complete implementation/test/spec diff without modifying product implementation. No blocking findings remain. Independently executed /tmp/parse-video-coordinator-acceptance.py against rebuilt localhost:8000: sample A HTTP 200 in 3.905 s, sample B HTTP 200 in 2.664 s, padded B HTTP 200 in 3.098 s. Each fresh response was a cache miss with exact previously resolved identity, platform douyin and one video. Subsequent B was a cache hit; health was 200 and missing caller key was 401.

Independent complete source downloads used unchanged SafeHTTP/open_media_source: A 71,393,220 bytes in 25.65 s; B 2,132,315 bytes in 0.86 s. Each equals declared Content-Length, has video/mp4 and reached EOF. A separate full-file top-level MP4 box walk verified ftyp/moov/free/mdat with exact EOF coverage for both. Results and raw evidence remain private under /tmp/parse-video-coordinator-acceptance/.

All 34 container Python source hashes match the work directory. Reviewed worker full-check evidence reports 614 tests passed; Ruff, Mypy, compileall, OpenAPI and whitespace checks passed. Secret scan of changed/task files found no provider key; local .env is ignored and permission 0600. Unrelated output/ is retained. No Git writes or VPS deployment were performed. Acceptance criteria AC1-AC5 pass for the agreed local repair; external provider reliability, quotas, future signed-URL lifetime and VPS/device/publication-enabled live verification remain outside this acceptance.

## Supplemental patch: VPS provider read budget (worker self-check)

Coordinator confirmed the VPS gateway can respond after the existing five-second
provider read limit. The same container's homepage worked, while actual fetch
raised httpcore.ReadTimeout in 5.12 seconds. A controlled longer-idle probe retrieved
sample B in 13.07 seconds; subsequent sample A svparse success and dyjx malformed
JSON demonstrate ongoing upstream variability. These observations were supplied
by the coordinator; the worker did not replay them or inspect credentials.

Approved change in `app/parser/providers.py` is nine diff lines: construct a
Douyin-only provider_http with the existing connect budget and configured parse
budget as read/write idle timeout; fetch uses it. Media http retains its original
budget. Bilibili/unknown fetches use their unchanged http client. Explicit injected
http is the exact object for both clients. Parse Deadline, retries, admission,
concurrency, environment, SafeHTTP implementation and all media checks are unchanged.
No extra budget is granted: all stages still share the original 20-second total
by default, and slow provider success may leave no remaining media time.

`tests/test_providers.py` adds twelve offline cases covering actual httpcore timeout
propagation at default and non-default configuration, six-second logical reads,
unchanged vetted-IP connect/TLS and media/other-platform budgets, injected client
sharing, and blocked headers/body cleanup under both caller cancellation and the
original total Deadline. Blocking cases prove no later provider/media request is
started. These tests exercise unchanged SafeHTTP wire handling, not a stubbed
successful provider or preflight. Documentation and backend service contract were
synchronized with these guarantees and limits.

| Supplement check | Result |
| --- | --- |
| Focused providers + SafeHTTP wire + slow telemetry | 150 passed in 1.15 s |
| Full pytest | 626 passed in 2.14 s |
| Ruff format --check app tests scripts | 60 files formatted |
| Ruff check app tests scripts | Passed |
| Mypy app | 34 source files passed |
| Compileall app/tests/scripts | Passed |
| OpenAPI JSON validation | Passed |
| Read-only git diff --check | Passed |

Private command outputs: `/tmp/parse-video-provider-timeout-focused.log` and
`/tmp/parse-video-provider-timeout-full.log`. No real URLs, work IDs, signatures,
keys or provider response bodies were introduced into tests or these documents.
Worker edits are limited to providers.py, test_providers.py, unified-vps-media.md,
backend service-contract.md and appendices in this archived task's research and
validation files. Existing workspace journal/index and output changes belong to
the coordinator and were preserved. No .env read/write, Git mutation, container
rebuild, live request or deployment was performed for this supplement.

Status: supplemental worker checks pass; coordinator review, commit and live
VPS/public acceptance remain pending. Earlier local acceptance above applies to
the earlier build and must not be represented as live validation of this patch.

## Supplemental patch: svparse-first static gateway order

Coordinator-reported public deployment evidence after the read-budget separation
showed both authorized samples returning HTTP 200, with complete media GETs of
71,393,220 and 2,132,315 bytes and full MP4/hash matches. However, a later refreshed
padded sample B request timed out. Production telemetry repeatedly attributed
approximately 10.3-10.5 seconds to failing dyjx acquisition before svparse succeeded
in approximately 3.3-5.8 seconds with another 0.6-0.8 seconds of normalization.
The timed-out request spent 17.752 seconds on dyjx failure and left only 2.235
seconds for svparse. These are coordinator observations, not worker live probes.

The explicitly reviewed correction changes exactly one product line:
Douyin order is now `bugpk_svparse`, optional `ifphp`, `bugpk_dyjx`. Other platform
orders, fixed endpoint/key isolation, media source selection, timeouts, retries,
identity validation, public schema and security controls remain unchanged.

Updated tests assert the complete three-provider order and headers, absent-ifphp
exhaustion order, healthy first-source/cache behavior without false failover,
unsafe-source termination, bounded candidate/provider exhaustion, timeout wire
request path and first-provider telemetry labels. Existing no-native and
other-platform regressions remain green. README, unified media documentation and
the backend service contract were synchronized. No new test fixture contains live
sample URLs, identities, signatures or credentials.

| Order-only patch check | Result |
| --- | --- |
| Focused providers + SafeHTTP wire + slow telemetry | 150 passed in 1.08 s |
| Full pytest | 626 passed in 2.13 s |
| Ruff format --check app tests scripts | 60 files formatted |
| Ruff check app tests scripts | Passed |
| Mypy app | 34 source files passed |
| Compileall app/tests/scripts | Passed |
| OpenAPI JSON validation | Passed |
| Read-only git diff --check | Passed |

Private outputs are `/tmp/parse-video-provider-order-focused.log` and
`/tmp/parse-video-provider-order-full.log`. Worker touched only the authorized
product tuple, corresponding tests/documentation/spec and these archived research/
validation appendices. Existing workspace journal/index and output changes were
preserved. No Git writes, .env operations, container rebuilds, live requests or
deployment actions were performed. Coordinator review, commit and renewed public
three-form parse/two-video complete GET acceptance of this order patch are pending;
previous successful media proofs are retained as evidence for the earlier build.


## Coordinator final deployment review

Code commits 45d3529, 668bdba and c3464b6 were explicitly authorized and pushed. Final local Docker and VPS production are healthy at final source; 626 offline tests pass. Final candidate A/B and full relay downloads pass, but final formal and public fresh acceptance is NOT fully passed: repeated A/B timeouts, one padded-B public parse/full download succeeds, and bounded VPS provider probe observes HTTP 522/empty body. Later local same-implementation contrast succeeds. See deployment.md for exact results, limitations, preserved failures and private evidence locations. Original local-only completion is not rewritten into a claim of public stability.

## Runtime follow-up and Trellis closeout

The later authorized configuration-only rollout and live checks are recorded in
[timeout-extension.md](timeout-extension.md): parse total 45 seconds and target
Nginx parse read/send 60 seconds applied on the unchanged image; runtime invariants
and health passed. Latest public fresh B padded/trimmed and complete media GET
passed; C completed with PROVIDER_EXHAUSTED after 21.670 seconds, so public
acceptance remains partial. This does not replace the historical results above.

Closeout review confirmed the original local repair AC1–AC5 passed, the task was
already archived, and no active task or uncommitted implementation remained.
Existing service-contract documentation covers the configurable shared Deadline,
separate provider/media budgets and cancellation contract; the runtime-specific
override and outcomes belong in timeout-extension.md. No new code-spec contract
was introduced by closeout. Existing checks remain applicable; no repeat live
traffic or full test run was needed for these record-only changes. Trellis
session_auto_commit is explicitly false; journal recording uses --no-commit and
--commit '-'. Existing output/ and unrelated changes remain preserved.
