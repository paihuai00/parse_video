# Restore Douyin parsing availability

## Goal and evidence
Restore useful local Docker parsing for the two user-authorized Douyin share samples (A: previous report; B: latest report), with complete readable media and the existing unified API contract. Real sample tokens/IDs belong only in private evidence, not tracked documents.

Sample B, including trailing ASCII space, reaches parsing and returns HTTP 502 PROVIDER_EXHAUSTED (1.53 seconds during planning); whitespace rejection is not the observed failure. Earlier tests of A also failed: /dyjx HTTP 404, /short_videos JSON code 502, /douyin no usable result/timeouts. Local ifphp credentials are absent. Unified routing uses ProviderAdapter, separate from legacy native acquisition.

## Requirements
- R1: Repair the acquisition path based on fresh provider evidence. Synthetic tests alone do not establish restoration.
- R2: Both trimmed and whitespace-padded sample B must retain correct identity and complete media. Preserve JSON envelope, auth, cache/refresh, total deadline and admission/publication behavior.
- R3: Preserve public-DNS checks, vetted-IP transport, TLS verification, checked manual redirects, SSRF prevention, secret-safe logs and complete image/motion pairing. Never report partial Live Photos as static success.
- R4: Root agent owns planning/review/final acceptance only. Independent visible Paseo worker owns implementation/self-tests/spec sync. Same cwd and workspace; no Git writes, branch changes, workspace/worktree creation, or unrelated-file changes. Preserve existing output/.
- R5: No paid credentials, new external services, cross-project runtime dependency or native fallback without an explicit reviewed scope decision. No VPS deployment.

## Acceptance criteria
- AC1: Fresh real POST requests for samples A and B against rebuilt local Docker return HTTP 200, success=true, platform=douyin and nonempty correct media. Test B with and without trailing space. Independently proven deletion/access restriction requires user review; generic upstream failure is not a pass.
- AC2: Independently GET representative returned media. For a video sample, verify a complete MP4 within the existing time/byte limits; for images/motion verify representative still and paired MP4 without losing slots. Private evidence stays under /tmp; never commit real sample IDs, cookies, keys or signed URLs.
- AC3: Meaningful offline regressions cover the demonstrated provider change/failure, failover/deadline handling and unsafe response rejection. Existing Xiaohongshu, Bilibili/generic, media publication and Live Photo regressions stay green.
- AC4: Ruff format/check, Mypy app, full pytest, compileall and OpenAPI JSON validation pass. Docker is healthy; /healthz returns 200.
- AC5: Root independently reviews the diff and real Docker HTTP results; worker fixes findings until accepted. Record modified files, evidence and limitations without Git writes.

## Out of scope
VPS deployment, WeChat release/device acceptance, login/cookies/captcha bypass, unrelated platform redesign, permanent media storage/transcoding.

## Migration evidence and proposed decision
Official legacy-site notice points to api.bugpk.cn. The official new /docs/2 documents /api/dyjx; /docs/5 documents /api/svparse. Both are labeled free but require a separate API key (X-API-Key or query key). Anonymous requests to the new dyjx endpoint for both samples returned HTTP 401 / code -1. The JSON 3.0 example places work identity at data.extra.aweme_id, so a domain-only replacement is insufficient. This establishes migration/authentication drift, not proof of media restoration.

Proposed minimum change: support the new official fixed endpoints with a server-only BUGPK_API_KEY (distinct from this application's XHS_API_KEY), adapt the documented schema conservatively, preserve optional ifphp fallback and all transport/media invariants. Do not put provider secrets in URLs or logs. Only use the header credential. The user approved adopting the authenticated new provider; a valid key is configured only in local ignored .env. No account signup or payment is authorized.

## Credential verification
The user supplied a candidate new-site key and requested verification. Both samples returned HTTP/business 200 from the new dyjx endpoint with video URLs and explicit nested work IDs matching previously resolved targets (about six seconds each). No complete media download or local application migration has passed yet. The key is not recorded here. The authenticated console reports QPS 3, daily 8,000 and monthly 150,000 calls at review time.

## Planning status
User explicitly approved the final migration plan for implementation on 2026-12-18. Root coordinates/reviews; the independent worker implements and self-tests. A valid provider key is configured only in local ignored .env.
