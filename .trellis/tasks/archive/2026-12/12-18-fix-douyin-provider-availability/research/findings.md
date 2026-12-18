# Douyin provider availability research

Research date: 2026-12-18 (Asia/Shanghai). Status: research complete; implementation is not authorized. Sample A is the earlier user-authorized share link; sample B is the latest link, also tested with one trailing ASCII space. Real links, work IDs, response bodies and source URLs are deliberately excluded from this document.

## Finding and decision needed

The configured legacy provider chain is currently unusable for both samples. The official replacement is reachable through the existing public-DNS, pinned-IP, certificate-verified transport, but requires an account API Key. Its two relevant endpoints are documented as free, **not anonymous**. Both reject missing credentials before returning any media. A URL-only migration cannot establish recovery, and credentials alone do not prove that either sample will parse.

Recommended next scope: approve a Douyin-only migration to the official keyed gateway and securely configure a user-provided, independently issued `BUGPK_API_KEY`. Do not reuse the caller's `XHS_API_KEY`, assume that an ifphp key works on the new origin, register an account, pay for access, or silently enable native acquisition. After approval and key availability, first verify real gateway results and media before claiming restoration. If the user declines credentials, report the blocked availability requirement; the present evidence supports no working anonymous replacement.

## Repository evidence

- `app/services/parse_service.py:44` assigns Douyin to `ProviderAdapter`; `DouyinAdapter` remains isolated.
- `app/parser/providers.py:26` specifies legacy `/douyin`, `/dyjx`, ifphp `/svparse`, then legacy `/short_videos`.
- `app/parser/providers.py:99` permits at most two attempts per provider within the original deadline. An early hanging endpoint can consume that entire deadline. Business error JSON currently advances providers without retry; HTTP transient failures can retry.
- `app/parser/providers.py:132` hardcodes legacy bugpk origins and a separately keyed ifphp origin. HTTP 401/403 is terminal `PROVIDER_ACCESS_DENIED`.
- `app/parser/providers.py:228` reads only top-level `aweme_id`; the new documented identity is nested under `extra`.
- `app/models.py` uses Pydantic `HttpUrl` for input. Local requests with and without B's trailing space both reach the provider chain; whitespace rejection is not the observed cause. Preserve this behavior and prove it offline instead of broadening URL validators.
- Local container configuration has no ifphp key and has media publication disabled. `/healthz` is healthy. No product files, container configuration or other projects were modified during research.

## Official discovery and contract

Discovery followed public documentation links, without guessed route enumeration:

1. The legacy [official announcement](https://api.bugpk.com/sponsor.php) identifies `https://api.bugpk.cn/` as the new system and says legacy interfaces are no longer maintained. This supports migration, rather than proving that every legacy failure has the same internal cause.
2. The new [official homepage](https://api.bugpk.cn/) links its featured Douyin API to [Douyin documentation](https://api.bugpk.cn/docs/2), which specifies `GET/POST https://api.bugpk.cn/api/dyjx` with a required `url` query parameter.
3. That homepage also links [aggregation documentation](https://api.bugpk.cn/docs/5), which specifies `GET https://api.bugpk.cn/api/svparse`, also with `url` in the query.
4. Both endpoint pages label billing as free and document either server-side `X-API-Key` or query `key` authentication. Use the header only. Conflicting header/query keys are rejected. Logged-out online testing cannot select an account key. The homepage FAQ directs users to register/sign in and create a key; account permissions and quotas still apply.
5. The new origin and `api-new.ifphp.com` returned identical homepage HTML in this snapshot. This is not evidence of credential portability or permission to rename/reuse existing secrets.

Documented success is JSON `code=200` plus object `data`; HTTP 200 alone is insufficient. Documented business failure uses non-200 code and `data=[]`. Actual unauthenticated gateway failures are HTTP 401 and a different envelope: `code=-1`, `data=null`, `error`/`message` indicating a missing API Key, and a request identifier. Continue classifying HTTP status before parsing success payloads.

Synthetic schema illustration, not a captured successful response:

```json
{
  "code": 200,
  "msg": "success",
  "data": {
    "type": "video",
    "title": "Synthetic title",
    "desc": "Synthetic description",
    "author": {"name": "Synthetic author", "id": "synthetic", "avatar": "https://media.example/avatar.jpg"},
    "cover": "https://media.example/cover.jpg",
    "url": "https://media.example/main.mp4",
    "quality": "1080p",
    "duration": 15,
    "size": 1048576,
    "size_label": "1 MB",
    "create_time": 0,
    "publish_time": "",
    "images": [],
    "live_photo": [],
    "video_backup": [],
    "music": {},
    "extra": {"aweme_id": "1000000000000000001", "statistics": {}}
  }
}
```

The documented union remains `video|image|live`. Image and live results have null main video URL; ordered image URLs and per-image motion remain separate. Preserve existing complete-slot and exact-cover pairing checks; documentation alone does not establish real motion-slot layout. Do not expose music/extra/provider payloads. Main and backup metadata must not be mixed. A backup rendition selection feature is unnecessary for the initial migration unless real evidence shows it is needed.

## Fresh bounded observations

External probes disabled environment proxies, verified TLS, capped JSON/page bodies at 1 MiB, used a 5-second connect budget and a 20-second wall-clock ceiling, and did not automatically follow redirects. A subsequent isolated probe used the application's unchanged `SafeHTTP` for both exact documented new endpoints. Public DNS resolution and pinned HTTPS connections succeeded; all four new-route/sample combinations returned the same missing-key rejection. That probe completed before the coordinator's stop instruction was processed; no new probes were started afterward.

| Target | Sample A | Sample B |
| --- | --- | --- |
| Legacy `/api/douyin` | HTTP 200, business 500, no valid remote data; 1.03 s | HTTP 200, business 500, same failure; 0.93 s |
| Legacy `/api/dyjx` | HTTP 404 HTML; 3.87 s | HTTP 404 HTML; 4.67 s |
| Legacy `/api/short_videos` | HTTP 200, business 502, third-party unavailable; 4.95 s | One 5.01 s connection timeout; no response |
| New `/api/dyjx`, no key | HTTP 401, missing API Key | HTTP 401, missing API Key |
| New `/api/svparse`, no key, existing SafeHTTP | HTTP 401, missing API Key | HTTP 401, missing API Key |
| Local Docker POST, refresh=true | HTTP 502 `PROVIDER_EXHAUSTED`; 3.61 s | HTTP 502 `PROVIDER_EXHAUSTED`; 2.66 s |

B with one trailing space also returned local HTTP 502 `PROVIDER_EXHAUSTED` in 6.41 seconds. Local `/healthz` returned HTTP 200 in approximately 5 ms. These are snapshots, not uptime statistics.

### Distinguishing causes and evidence limits

- **Migration:** established by the official announcement and new exact documented routes; old `/dyjx` is missing while the new route exists behind authentication.
- **Legacy provider acquisition failure:** established by business error envelopes on `/douyin` and A's `/short_videos`. Their internal remote service failure cannot be localized further from public responses.
- **Network:** intermittent old-origin connection failure was observed, but it cannot explain deterministic JSON failures, old-route 404s or new-route authentication rejections. New public-DNS/pinned transport works without weakening security.
- **Sample expiry/deletion:** not established. An isolated read-only use of the existing checked short-link resolver resolved both samples to video work identities. Subsequent existing native HTTP acquisition raised `INVALID_URL` for each; it yielded no usable media and was never connected to the unified route. A resolvable short link alone does not prove content availability. No generic error was relabeled deletion.
- **Media correctness/readability:** blocked. Neither new endpoint returned media without credentials, and the existing chain returned none. Therefore there are no provider-returned media URLs to match to the samples or independently read. No representative CDN read, complete MP4 proof, successful parse, or Docker restoration is claimed. Real media checks stopped at the credential gate; no large files were downloaded.
- The existing local resolver service did not expose `/openapi.json` (one read-only request failed); it was not used for parsing, changed, or made a dependency.

## Proposed minimum implementation after approval

1. Add a distinct optional server-only `BUGPK_API_KEY` setting with safe handling of empty configuration. Pass it only to fixed `api.bugpk.cn` endpoints, never in query strings, logs, errors, caller responses or legacy calls. Do not allow a caller-controlled provider/base URL. Missing credentials should skip keyed providers without futile network calls; retain the established public exhaustion/error contract.
2. Prefer the new Douyin `/api/dyjx` before any stale endpoint that could consume the total deadline. Recommended Douyin chain for plan review: new keyed `/dyjx`, existing optional ifphp `/svparse`, then new keyed `/svparse`. Remove obsolete legacy Douyin calls from that platform's chain. Keep Bilibili and unknown dispatch unchanged by using explicit provider identifiers/endpoint mapping rather than globally rewriting the bugpk origin. This exact chain is a proposed policy change for coordinator/user approval, not an implemented fact.
3. Retain current `SafeHTTP`, original total deadline/admission, bounded response read, status-before-JSON classification, terminal credential rejection and at-most-two transient attempts. New business errors must remain conservative; do not infer missing-note status from generic gateway failure. Do not add global deadline extensions or blanket retries to hide the outage.
4. Accept the new explicit `extra.aweme_id` through a narrowly typed mapping, while retaining compatible top-level identities. Reject conflicting explicit identities and requested long-link mismatches. Do not fabricate IDs from share tokens. Initially retain existing nullable metadata and established video/motion/cover policy.
5. Keep cache/publication/auth/rate behavior and API/OpenAPI shape unchanged. Preserve the original signed media string and every existing public-DNS/redirect/magic/size safeguard. Native fallback, new services and paid access remain outside this proposal.
6. Once a valid user-provided key exists, verify both gateway samples before finalizing normalization. If either still fails, capture bounded private evidence and return to planning rather than shipping a nominal domain change.

Expected implementation files: `app/config.py`, `.env.example`, `app/parser/providers.py`, `tests/test_providers.py`, and focused configuration/API tests where needed. Update `README.md`, `docs/unified-vps-media.md` and `.trellis/spec/backend/service-contract.md` for the approved provider/key contract. `compose.yaml` already loads the local env file; no deployment structure change is needed. Actual secret entry must remain local and untracked. Transport, legacy native implementation, publication schema, other projects and `output/` require no changes.

## Verification plan after implementation approval

Offline regressions should prove fixed new endpoints and exact key isolation, missing-key skipping, terminal 401/403 (including the observed gateway envelope), non-success business JSON, bounded transient retry/exhaustion and deadline cancellation without later-provider work. Cover nested identity, conflicting/malformed identity, long-link mismatch, whitespace equivalence through the real request schema, ordered images/complete Live Photos, unsafe URLs/DNS, and ambiguous-video MP4 probing. Keep Bilibili/unknown paths and the explicit no-native-fallback assertion. Add no live upstream calls to routine tests.

Required checks: Ruff format/check on app/tests/scripts; Mypy app; full Pytest; compileall app/tests/scripts; JSON validation of `docs/openapi.json`. Run meaningful focused regressions before the full suite. None of these implementation checks were run during this research-only phase.

For authorized Docker acceptance, rebuild the existing local Compose service after securely configuring the key; retain one worker and the existing sandbox. Confirm healthy `/healthz`, then fresh POSTs for A, B and B with a trailing space. Verify HTTP 200, success=true, platform=douyin, correct resolved work identity and complete media. Recheck cache/refresh and unchanged error envelope. Independently GET representative returned media with bounded time/bytes; for each video verify a complete MP4 under the configured ceiling. Do not treat a prefix or Range response as a full-file proof. If media publication is enabled for an approved local test, separately verify generated credentials and the local media route; current publication is off and was not changed. Coordinator independently reviews diff and real HTTP evidence. Deployment and device acceptance remain out of scope.

## Private evidence and handling

Private directory: `/tmp/parse-video-provider-research/` (mode 0700). It contains local/provider `.body`, `.headers`, `.summary.json` captures; `A-resolved.json` and `B-resolved.json` with real identities; `new-dyjx-doc.txt` and `new-svparse-doc.txt`; and `A/B-pinned-dyjx.body` / `A/B-pinned-svparse.body` authentication responses. Probe scripts are `/tmp/parse-video-provider-research.py`, `/tmp/parse-video-local-research.py`, `/tmp/parse-video-native-research.py`, `/tmp/parse-video-new-research.py` and `/tmp/parse-video-pinned-research.py`. Keep these private and do not copy raw captures or scripts into versioned artifacts. The pinned transport console result is retained in the agent tool trace; response bodies are on disk.

Only this task's `research/findings.md` was written in the repository. No Git write operations, task lifecycle commands, journal/archive operations, product implementation, account registration, purchase or secret configuration were performed.


## Subsequent approved implementation evidence

The initial missing-key blocker above was resolved by the user providing a key,
privately configured by the coordinator. Successful gateway results then exposed
oversized/QuickTime main renditions. Coordinator approved same-work bounded backup
selection with unchanged media validation. Worker rebuilt Docker and verified
fresh A/B/padded-B successes and complete independent MP4 files for A/B. See
`../validation.md` for sanitized results, exact checks and remaining acceptance
boundaries. This follow-up does not turn the earlier prefix reads into complete
file evidence or overwrite the initial research observations.

## Deployment follow-up: provider read timeout separation

Coordinator-reported VPS candidate evidence after deployment of the initially
accepted change identified a second environment-dependent failure: existing
SafeHTTP homepage acquisition succeeded in approximately two seconds, while
ProviderAdapter.fetch raised httpcore.ReadTimeout at approximately 5.12 seconds.
The adapter had incorrectly reused the connect timeout as the provider read idle
budget. Attempt telemetry's generic TRANSPORT_ERROR alone did not distinguish
connect/DNS/read failure; the explicit exception-type probe established this cause.

The coordinator's isolated SafeHTTP(connect=5, idle=18) experiment with an outer
19-second limit allowed sample B to return a video payload in 13.07 seconds.
Sample A initially returned PROVIDER_UNAVAILABLE after 10.8 seconds, so the budget
change is not a guarantee of provider success. A further coordinator probe found
sample A's svparse returned HTTP/business 200 with data in 4.81 seconds; its dyjx
response completed but JSON decoding failed in 10.45 seconds. Existing conservative
fetch error classification and bounded provider failover are retained. No domain,
DNS, retry strategy, total deadline or content-validation change was warranted.

The explicitly approved supplemental patch creates a separate provider_http only
for Douyin: connect budget remains settings.connect_timeout_seconds; provider
read/write idle budget uses settings.request_timeout_seconds. Fetch uses that
client. Media preflight keeps its original connect-sized idle budget, other
platform fetches remain unchanged, and an injected transport is shared exactly.
Original parse deadline still bounds all attempts, reads, normalization and media
checks together. A late provider response can leave insufficient media time.

Worker proof is offline only: actual httpcore wire tests inspect propagated
read/connect/TLS timeout values, simulate a six-second read, and block either
headers or body to prove original-deadline/caller cancellation and connection
closure without later requests. No new live requests, container rebuilds, secret
reads/changes, Git writes or deployment operations were performed by the worker
for this supplement. Coordinator owns live candidate/public acceptance.

## Deployment follow-up: prefer observed working svparse gateway

The coordinator reported that the timeout-separation build passed candidate and
production parsing for both samples, with complete independent public media GETs
matching the earlier full-file byte totals and MP4 hashes. A later refreshed padded
sample B request still exhausted the original 20-second parse budget.

Production safe telemetry repeatedly showed dyjx failing with PROVIDER_UNAVAILABLE
after approximately 10.3-10.5 seconds, followed by successful svparse acquisition
in approximately 3.3-5.8 seconds and normalization in 0.6-0.8 seconds. In the failed
request, dyjx consumed 17.752 seconds before failing; svparse then had only 2.235
seconds before deadline cancellation. This is gateway-order evidence, not grounds
to expand the total deadline, change DNS/origins or weaken media validation.

Coordinator approved the minimal static order adjustment to
`bugpk_svparse -> optional ifphp -> bugpk_dyjx`. Product change is only the Douyin
PROVIDERS tuple. All endpoint/key mappings, media-candidate ordering, explicit
identity rules, provider read-budget separation and total Deadline are unchanged.
Other platforms retain their previous order. Updated offline order/wire/telemetry
assertions prove the exact revised chain, healthy-first no extra gateway calls,
credential isolation, existing safe failure behavior and no native fallback.
Documentation/spec/README now describe the final order. Earlier observations and
initial dyjx-first design remain historical evidence, superseded by this follow-up.

The worker made no live request, container rebuild, secret/environment change, Git
mutation or deployment. The coordinator owns candidate/production/public acceptance
of this order-only patch; offline results alone do not establish that acceptance.
