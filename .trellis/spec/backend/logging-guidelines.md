# Logging Guidelines

Application logs go to standard output. The request middleware emits one compact JSON event with request ID, method, path, status, and duration. The path never includes its query string; media paths are replaced with `/api/v1/media/:resource` to hide capability IDs.

Expected domain errors are represented by their HTTP result. Unexpected errors log only request ID and exception type.

## Never Log

- `X-API-Key`, cookies, account credentials, or browser state
- complete share URLs or query values such as `xsec_token`
- media URLs, signatures, upstream page bodies, or response bodies
- local exception messages that may contain request values

Use the request ID to correlate application and proxy logs. `/healthz` never contacts upstream.

Media completion events describe actual sent bytes/outcome and cleanup separately from header-ready request timing. Nginx access logs must omit URI/query; its normal media error log is disabled because upstream failures can print credential URLs. Keep safe request-ID telemetry; inspect outer ingress logs before release.

## Backend slow telemetry contract

### 1. Scope / trigger

Use `services/telemetry.py` for backend performance observations only. No client/API extension, mail transport, independent log file or Docker rotation change. Both stdout and stderr share the container's existing `json-file` 10m × 3 rotation; this is approximate capacity-based retention, not ten events or a fixed number of days.

### 2. Signatures

`async with Trace(settings, "parse" | "media", request_id, began=...)` owns a single watcher. `with stage(name)` aggregates elapsed time without emitting. `with attempt(provider, number)` retains at most eight attempt summaries. `emit(event)` serializes bounded JSON and isolates logging exceptions. `MediaTickets.publish(..., metadata=...)` accepts internal correlation only; public schemas are unchanged.

### 3. Contracts

| Environment | Default | Meaning |
| --- | --- | --- |
| `SLOW_PARSE_SECONDS` | 5 | Parse HTTP elapsed including result processing |
| `SLOW_FIRST_RESPONSE_SECONDS` | 5 | Media request entry to completed downstream response-start send |
| `SLOW_STALL_SECONDS` | 10 | GET post-first-chunk read/send inactivity; distinct clocks and current phase |
| `SLOW_MEDIA_SECONDS` | 30 | Media HTTP elapsed |
| `TELEMETRY_SAMPLE_RATE` | 0.01 | Normal detailed terminal sample probability |
| `TELEMETRY_TITLES` | true | Include sanitized title fragment, UTF-8 <=160 bytes |

Thresholds are finite and positive; sample rate is finite in [0,1]. They never alter business deadlines/retries. Use monotonic durations. Each parse/media HTTP trace emits at most one `slow_snapshot`, then at most one `slow_summary`; close performs a final threshold check. Slow/failure summaries bypass sampling. Existing request/media completion events remain additional events. Shared work is never independently sampled or logged: caller summaries reference `parse_work_id` with a bounded shared attempt/timing snapshot.

Caller request, shared parse work and publication caller are distinct. Never place caller identity in cached results. Ticket metadata/role aliases count toward byte capacity; duplicate (URL, kind) entries retain all applicable roles. Media records expose no new public fields and confer no additional authority.

Media measurements include queue, aggregate source open (DNS/connect/TLS/headers combined), response headers, first nonempty upstream chunk, preflight completion, accumulated read/send waits, read/sent bytes and nullable expected length. Source prefixes count once. Response-start and body sends are measured separately from upstream readiness. HEAD has no body stall. Nested stage totals overlap: do not sum them as exclusive phases. The phase elapsed field includes an in-progress wait before its aggregate timer closes.

### 4. Validation / error matrix

| Case | Behavior |
| --- | --- |
| Invalid threshold/sample rate | Reject configuration at startup |
| Null title | Empty fragment |
| URL/token-like title or Unicode controls | Redact/normalize, then truncate UTF-8 safely |
| Serialized event exceeds 4096 UTF-8 bytes including JSON escapes | Drop optional work/attempt/timing/title/role sections with `truncated=true`; bounded fallback retaining valid trigger evidence if needed |
| Logger raises | Best-effort drop; do not change response, retry or original exception |
| Cancel/failure | Cancel and await watcher, emit unsampled terminal; propagate original business exception |
| Unknown media exception | `INTERNAL_ERROR`, never default `OK` |

No raw URL, capability ID, signature, API key, upstream payload or exception message may enter diagnostic fields. Fingerprint `v1:sha256(service_input)` is for matching exact service input only; it is not reversible content identity, anonymization, or guaranteed short/long URL deduplication. Title filtering is defensive rather than a guarantee against arbitrary user-authored secrets; disable titles when unsuitable.

### 5. Good / base / bad cases

Base: fast successful request has no slow snapshot and only sampled detail. Good: a stalled request emits one snapshot while pending and later a successful terminal with all observed reasons. Bad: per-chunk progress logs, independently logged shared provider events, or a successful outcome after an unexpected stream failure.

### 6. Required tests

`tests/test_slow_telemetry.py` exercises fake-clock final threshold checks/recovery, watchdog cancellation, bounded serialization/logger failure, title safety/configuration, shared leader cancellation and cache identity, publication alias/cost atomicity, provider probe/retry aggregation, XHS mobile fallback, HEAD/GET metrics and blocked-send pull backpressure. Retain existing transport, pre-header disconnect, truncation, policy and public contract tests.

### 7. Wrong vs correct

Wrong: treat media source lifetime as upstream network time, or `await send()` completion as phone receipt. Correct: report read-wait/send-wait and stage with byte counts; downstream backpressure delays subsequent upstream reads. No background prefetch and no second receive consumer. Timer delivery is best effort: synchronous CPU work, event-loop scheduling and logging output can delay it. Docker logs do not automatically send mail.

Credential/rate failures before a media transfer produce an unsampled `media_rejected` terminal without claiming body or send measurements. Transfer error-response starts are measured, but their JSON body is not counted as media bytes. A snapshot first emitted during final checking carries `snapshot_at_terminal=true`; it is not evidence that a running timer fired on time.

## Trigger evidence and log text representations

Both `slow_snapshot` and `slow_summary` contain `reason_details`, keyed by every triggered reason. Each entry includes integer `threshold_ms` (the configured threshold), `observed_ms`, and `over_ms=max(0, observed_ms-threshold_ms)`. Compare unrounded monotonic elapsed time to the configured threshold first; round only for logging. Convert `over_ms/1000` to answer how many seconds over threshold.

| Reason | observed_ms definition |
| --- | --- |
| `parse_total` | Parse request-boundary start through this observation, including result processing |
| `first_response` | Media request-boundary start through completed downstream response-start send, frozen thereafter; elapsed-to-observation while still pending |
| `media_total` | Media request-boundary start through this observation, including queue/cleanup |
| `no_progress` | Maximum historical observed read or send idle after the first nonempty upstream chunk; never the smaller current idle after recovery |

`no_progress.idle_peaks.read` and `.send` each contain `observed_ms`, `phase`, and `at_ms` (observation time relative to request start). Peaks update during watcher checks and immediately before a new successful read/send resets its progress clock; this preserves intervals even when the watcher was delayed. `phase` is the phase at observation, not proof that the whole interval was spent in that phase, nor a network diagnosis. Snapshot evidence describes its own observation; terminal evidence can contain later, greater peaks. Existing top-level `read_idle_ms`/`send_idle_ms` are current idle at payload construction and remain distinct from these historical peaks. Unknown/HEAD/first-byte semantics remain unchanged.

Trigger evidence is core data, never an optional truncation section. If optional detail removal cannot fit an event, bounded fallback retains a valid event/request identity, kind/outcome and supported `reason_details`/`reasons` when their generated bounded representation fits its reserved budget. It does not include arbitrary oversized fields. Keep the supported four-reason evidence shape bounded so this remains within 4096 UTF-8 bytes.

Title processing performs up to three bounded rounds of log-only text normalization (percent encoding, JSON escaped slash and colon/slash Unicode escapes). It redacts URI schemes including http(s), wxfile and file plus encoded `:%2f%2f`/`%3a%2f%2f` forms, token-like values and long identifiers. Redact before decoding encoded spaces, preventing an access-value suffix from escaping the URL match. Remove format/non-whitespace controls and normalize whitespace controls; finally truncate UTF-8 safely to160 bytes. None of this normalization touches the service input, fingerprint source, business URL validators or transport. As before, arbitrary user-authored secrets cannot be identified perfectly.

Tests additionally require nondefault threshold amounts on both events, exact threshold boundaries before rounding, recovery with distinct historical read/send peaks and phase evidence, late detection without a running watcher observation, preservation of evidence/event identity under both optional clipping and fallback, and encoded/escaped/file URI title redaction including Unicode controls and serialized byte caps.
