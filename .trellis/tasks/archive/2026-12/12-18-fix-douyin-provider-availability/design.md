# Douyin keyed gateway migration design

## Evidence and chosen proposal
The legacy gateway is no longer maintained. Both authorized video samples now succeed against the official api.bugpk.cn /api/dyjx using the user-provided header key: HTTP 200, business code 200, nonempty video URL, nested explicit identity matching the independently resolved work. This verifies gateway parsing, not complete-media retrieval or application restoration. Captures are private under /tmp/parse-video-key-validation; no secrets or real sample identifiers belong in tracked files.

The user's authenticated console shows QPS 3, 8,000 daily and 150,000 monthly calls. Keep probe concurrency/rate within that limit and account for retries; do not interpret legacy minute/hour display zeros as forbidden calls. The console announcement says minute/hour caps and the former separate daily Douyin cap were removed. Quotas are observations, not hardcoded permanent guarantees.

## Boundaries and flow
- Change only Douyin provider dispatch: fixed new dyjx -> existing optional ifphp -> fixed new svparse. Remove obsolete legacy Douyin calls. Preserve Bilibili/unknown endpoint mappings exactly.
- Add optional server-only BUGPK_API_KEY independent of XHS_API_KEY and IFPHP_API_KEY. Send it only as X-API-Key to the fixed new origin, never query args. Missing key skips new keyed sources without network; preserve optional ifphp and public exhaustion semantics. A bad supplied credential remains terminal PROVIDER_ACCESS_DENIED, consistent with existing policy.
- Settings.from_env and .env.example document the new field. Configure the approved key only in local ignored .env without printing it; compose already loads that file. Never add a valid default or put the secret into task metadata, fixtures, logs, command output or documentation.
- Preserve SafeHTTP public-DNS checks, pinned TCP with original TLS identity, exact request target and checked source redirects. No caller-selected provider/base URL, automatic redirects, proxy changes or TLS exceptions.
- Decode the documented code=200/object-data envelope. Normalize extra.aweme_id with compatible top-level identity support. Type-check explicit identities; reject conflicts and requested long-link mismatch. Retain unknown identity as nullable rather than fabricating one from a share token.
- Preserve image/motion slot order and exact-cover pairing, main rendition consistency, MP4 validation, raw signed media URLs, author/cover treatment and existing outward schema. A separately reviewed bounded ordinary-video source selection is specified below.
- All attempts share the original total deadline and admission. Keep bounded body bytes, existing transient retry bound and cancellation cleanup. Never retry provider acquisition after publication errors.

## Scope and compatibility
No native fallback, new service, account creation/payment, cross-project dependency, VPS deployment or schema change. No Git writes, branches, worktrees or workspace creation. Root reviews and accepts; independent worker implements and self-tests in the shared checkout. Preserve unrelated output/.

Expected changes: app/config.py, app/parser/providers.py, .env.example, tests/test_providers.py and focused API/config regressions; README.md, docs/unified-vps-media.md and backend spec synchronization. Transport and historical native modules should not need modification. Any expansion needs coordinator review.

## Operational considerations
Rebuild/recreate only the existing local API service after code/config changes; keep one worker, sandbox, read-only filesystem and existing limits. Existing publication mode stays unchanged. Verify source URLs separately from published URLs when publication is disabled. Account quotas can change; 429 must retain bounded handling rather than burst retries or global timeout extension. No recovery claim until real rebuilt-container requests and independent complete media downloads pass.

## Review status
Final plan explicitly approved by the user on 2026-12-18. Implementation and local Docker acceptance are authorized; no VPS deployment or Git writes.

## Reviewed refinement: same-work readable MP4 selection
Real local acceptance exposed a source failure after the gateway migration: main sources carry QuickTime ftyp branding; one also exceeds the existing 200 MiB ceiling. Both first official backup renditions pass unchanged MP4 preflight and fit the ceiling. Coordinator reviewed and approved this necessary technical refinement on 2026-12-18; it changes no public contract, security boundary or user scope.

For Douyin ordinary video with no images or motion, validate payload identity and requested identity before media I/O. Keep main first; only with a valid explicit work identity may a recoverable media preflight failure select the first two entries of the same payload's original video_backup list (at most three total candidates). Every candidate uses unchanged open_media_source even for .mp4 suffixes. Do not scan past those two entries or introduce per-candidate retries. Candidate metadata remains absent unless taken wholly from that candidate; never copy main rendition metadata to a backup.

Recoverable candidate outcomes are MEDIA_UPSTREAM_BAD_RESPONSE, MEDIA_UPSTREAM_REJECTED, MEDIA_UPSTREAM_TIMEOUT and httpcore network/protocol/timeouts. Unsafe URL/DNS errors and caller cancellation remain terminal; identity errors stop this payload before media I/O while retaining existing bounded provider failover; 429 does not trigger candidate switching. All work shares the original parse deadline. Exhaustion returns through the existing bounded provider chain. Do not change source sniffing, accepted formats, transport validation or size limits. Prove both complete video downloads after rebuilding again.

## VPS finding and coordinator-approved follow-up
During authorized VPS candidate rollout, original provider.fetch repeatedly raised ReadTimeout around 5.12 seconds. Container homepage fetch succeeds, while a bounded unchanged SafeHTTP diagnostic using a longer read budget returned sample B video data after 13.07 seconds. The adapter accidentally reused the 5-second connect setting as provider response idle budget. Coordinator approved a Douyin-only separate provider client: preserve connect timeout, use request_timeout_seconds for provider read/write idle, and retain the outer original parse Deadline across fetch, normalization and media. Media probing and other platforms retain existing client budgets. No new setting, transport change, retry, concurrency or global-timeout extension. Deterministic wire/deadline regressions and another full candidate/public acceptance are required. Sample A returned provider-unavailable in that diagnostic; do not describe source reliability as established.

## VPS source-priority refinement
After 668bdba, candidate and production loopback A/B parsing and complete relay downloads pass. Mac public A/B parsing passes, and both complete public video downloads match source lengths and SHA-256. However a fresh padded-B request hits the strict 20s deadline. Safe server traces show repeated dyjx business/unparseable failures after about 10.3-10.5s before svparse successfully returns in 3.3-5.8s; the failed case spent 17.752s on dyjx, leaving only 2.235s for svparse. Coordinator approved the minimum server-owned fixed-priority adjustment: Douyin bugpk_svparse -> optional ifphp -> bugpk_dyjx. This keeps the same fixed official endpoints, header-key isolation, identity/media semantics, original total deadline, retries and other-platform routing. Regression/spec sync and another candidate/production/public acceptance are required.
