# Runtime parse timeout extension: 20 to 45 seconds

Status: configuration proposal and offline checks complete; coordinator owns review,
private VPS configuration, service recreation and live acceptance. No product code,
defaults, real .env, proxy configuration or deployment was changed by the worker.

## Proposed runtime configuration

Set only the target service's `XHS_REQUEST_TIMEOUT_SECONDS=45`. Existing
`Settings.from_env()` supports it without a new setting or code change. The
repository default remains 20 seconds. Existing references to a 20-second deadline
record that default or earlier acceptance evidence, not a new hardcoded maximum.

| Budget | Existing default | With this override |
| --- | --- | --- |
| Total parse Deadline, all platforms | 20 s | 45 s |
| Douyin provider read/write inactivity | 20 s | 45 s |
| Provider DNS/connect/pool budget | 5 s | 5 s |
| Douyin media preflight connect/read idle | 5 s / 5 s | Unchanged |
| Bilibili/unknown provider connect/read idle | 5 s / 5 s | Unchanged |
| Full media transfer connect/read idle | 5 s / 30 s | Unchanged |
| Full media transfer total | 480 s | Unchanged |
| Media byte ceiling | 200 MiB | Unchanged |
| Parse active/waiting/queue wait | 2 / 4 / 2 s | Unchanged |

`app/config.py:117` loads the positive finite timeout; `parse_service.py:76`
creates the shared original Deadline. `providers.py:114-118` derives the separate
Douyin provider client idle budget from the same setting. All attempts, failover,
normalization and preflight still consume one original total Deadline. The
provider's 45-second idle setting does not grant 45 seconds per attempt or add time
to retries. A provider response near expiry can still leave insufficient media time.

This is a global service parse setting: Xiaohongshu (including the legacy route),
Douyin, Bilibili and unknown all receive a 45-second total parse budget. Only
Douyin provider idle follows it; their other transport policies remain unchanged.
Cache TTLs, provider order, retry count, API schema and admission limits do not change.
Slow jobs can occupy an existing parse slot longer; no extra slots are introduced.

## Target-site proxy and client acceptance plan

Coordinator should snapshot private runtime configuration, change the existing
service override to 45, and recreate the intended service using the unchanged
approved image/code and sandbox. Do not edit repository defaults or publish secrets.

For this site's parse locations only, change existing 25-second proxy read/send
settings to 60 seconds. Keep proxy connect, health, media routes, other sites and
the Cloudflare outer layer unchanged. Cover `/api/v1/parse` and, if exposed by the
same site, `/api/v1/xiaohongshu/parse`: leaving that legacy route at 25 seconds would
still truncate its newly permitted longer parse. Nginx `proxy_read_timeout` is an
inactivity timeout, not the application's total parse deadline. Validate the exact
site configuration before reload; this worker did not inspect or modify live Nginx.

Verify active runtime values without printing the environment or key: total parse
45; connect 5; Douyin provider idle 45; preflight idle 5; full download idle 30 and
total 480. Check health and unchanged runtime invariants. Run authorized fresh parse
samples serially, including padded input, with a client timeout above 60 seconds
(e.g. 70) so the acceptance harness does not retain a previous shorter cutoff.
Record HTTP status, JSON validity, request ID, duration and nested work timings.
A response after 20 seconds but before 45 can demonstrate the newly available time;
all fast successes alone do not establish that boundary. Controlled expiry should
remain structured UPSTREAM_TIMEOUT with cancellation/cleanup, not a fabricated
success. Recheck independent complete media GETs as coordinator acceptance requires.
Existing upstream HTTP 522 or invalid responses may still fail: more time is not a
provider availability guarantee. Any outer-layer non-JSON failure remains separate
evidence and requires coordinator investigation; no outer limit was assumed here.

## Offline checks performed

All checks ran with bytecode writing disabled and without real keys, real .env
access, network calls, container operations or Git mutations. In-memory configuration
tests used a cleared synthetic process environment or explicit Settings instances.

- Seven temporary in-memory unittest cases passed in 0.008 s: default remains 20;
  environment and explicit 45 configuration; provider/preflight/full-transfer budget
  separation; actual ParseService passes a near-45-second Deadline to offline
  adapters for all four platforms and releases admission/in-flight state; a fake
  clock shows remaining time after 20 seconds and UPSTREAM_TIMEOUT at 45; invalid
  zero/negative/NaN/infinite/non-numeric environment values still fail; concurrency,
  rate and queue limits remain unchanged.
- Existing `tests/test_config.py`: five cases passed in 0.01 s using
  `python -B -m pytest -q -p no:cacheprovider tests/test_config.py` with
  PYTHONDONTWRITEBYTECODE=1. The full suite was deliberately not repeated.

No configuration insufficiency or new cleanup defect was observed in these scoped
offline checks. They do not prove VPS/public 45-second operation or replace the
existing wire/cancellation regressions. Live acceptance and configuration snapshots
remain the coordinator's responsibility. This new document is the only repository
file written by the worker for this configuration-only request; earlier records
were preserved.

## Coordinator rollout and public acceptance — 2026-12-18

The authorized runtime change is applied. The reviewed 330-line deployment helper
was transferred through the restored Termius shell, verified against SHA-256
`943e6deb9623c9d35132e0bd4cb0bf0751873cdc58df4edf78da08f3b4859054`,
and launched as a detached process. Its final status is 0 / applied.

- Existing VPS private Compose configuration and `.env` now persist parse timeout
  45. The unchanged image is `parser-video:c3464b6`; the helper verified identical
  image ID, full environment equality except this one setting, and stable command,
  mount, network, sandbox and resource invariants. Post-acceptance container health
  remains healthy and `.env` mode remains 0600.
- Runtime Settings/client inspection confirms parse total 45, connect 5, Douyin
  provider idle 45, preflight idle 5, Bilibili provider idle 5, media transfer idle
  30 and total 480 seconds. Repository defaults and local `.env` remain unchanged.
- The target Nginx file resolves to `/etc/nginx/sites-available/default`; its two
  server blocks name only the authorized domain. Exactly one unified parse location
  exists there and no legacy parse location. Its unique read/send settings changed
  25 to 60 seconds. Full loaded configuration ownership/content and Nginx validity
  were checked before reload. The separate other-site configuration was not edited.
- Atomic writes, private backups, single-run lock, bounded commands and verified
  rollback paths were reviewed before execution. No build, pull, source change or
  Git write was needed for this runtime-only follow-up.

Serial public HTTPS checks used a 70-second client timeout and `refresh=true`:

| Sample | Public result | Client duration | Evidence |
| --- | --- | --- | --- |
| B with trailing ASCII space | 200 | 8.497 s | Exact identity, Douyin, one video/no images, cache miss |
| B trimmed | 200 | 13.023 s | Exact identity, Douyin, one video/no images, cache miss |
| C | Non-JSON 502, no application request ID in response | 22.894 s | Server-side matching serial request completed 502 / PROVIDER_EXHAUSTED |

Both B work traces show zero admission queue time and successful first svparse
attempts. For C, the server's terminal trace completed after 21.670 seconds:
svparse returned PROVIDER_UNAVAILABLE after 10.703 seconds, optional unconfigured
ifphp skipped immediately, and dyjx returned PROVIDER_UNAVAILABLE after 10.671
seconds. No normalization/media probe occurred in that failed work. This is a
completed provider-chain failure, not total-deadline expiry. The run exceeding
20 seconds also confirms that the old 20-second application cutoff no longer
applies; it does not exercise or prove the exact live 45-second expiry boundary.
Current aggregate telemetry does not identify the precise upstream HTTP/business
failure branch, so this C result is not labeled as another verified HTTP 522.
The public non-JSON response transformation is retained separately from the
application's recorded result; its exact proxy origin was not established here.

The successful trimmed-B response's own public media ticket was independently
downloaded: HTTP 200, video/mp4, 2,132,315 bytes equal Content-Length, complete EOF,
6.981 seconds. MP4 top-level ftyp/moov/free/mdat boxes cover the exact file length;
SHA-256 `2ffa9e5eed1d39df035ed4414644c1d8086fd25d8bef37b9ef6d63f3f256f8be`
matches prior independently validated media. Public health returned 200 and missing
caller authentication returned 401. No failed parse was automatically retried.

Deployment/configuration acceptance passes. Fresh public parsing acceptance remains
partial (two passes, one upstream-chain failure); extending the deadline does not
guarantee provider availability. No successful live response beyond 20 seconds is
claimed. Earlier 20-second observations and the worker's offline checks are retained.

Private evidence: Mac `/tmp/parse-video-public-timeout45/summary.json`, raw parse
responses and complete media; VPS
`/root/parse-video-deploy-45d3529/timeout-45-20261218T091444313904Z/`
contains status, summary, restricted configuration snapshots and
`public-acceptance-safe-logs.json` (six filtered terminal events). No credentials,
sample tokens, actual work IDs or signed media URLs are copied into this document.
