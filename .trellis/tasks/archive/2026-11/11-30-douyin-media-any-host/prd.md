# Douyin media without a host allowlist

## Goal
Allow third-party Douyin media on arbitrary domain names without changing Xiaohongshu behavior. The user approved the final scoped plan and implementation on 2026-11-30.

## Background
The live parse request returned MEDIA_SOURCE_FORBIDDEN. Local real-provider tracing reproduced rejection of a cover on p5-ex-gddgtc-sign.douyinpic.com after a successful video preflight. Shared media_policy.validate_media_url is called during provider normalization, credential publication, and every media retrieval redirect. Existing Douyin host patterns are also reused by unknown, so they must remain for that platform.

## Requirements
- Only platform == "douyin" skips the media-host allowlist, after public_http_parts validates the URL.
- All Douyin media roles (image, video, cover, motion, avatar) and redirect destinations use the same policy. Newly eligible avatars are retained.
- Preserve Xiaohongshu acquisition and relay policies, and existing Bilibili and unknown policies.
- Preserve URL format rules, standard ports, IP-literal rejection, public-only DNS, vetted-IP connections, TLS, per-hop checks, MIME/magic checks, budgets, and capability authentication.
- No provider reorder/addition, API schema change, deployment, or Git write operation.

## Acceptance criteria
- New arbitrary domain names pass Douyin media policy and complete synthetic provider normalization, signed publication, and media retrieval (including cross-host redirect).
- The same arbitrary domains remain forbidden for Xiaohongshu, Bilibili, unknown; Xiaohongshu valid media still work and unapproved redirect targets remain blocked.
- Malformed/private targets, private or mixed DNS, redirects to private targets, and unsupported response types remain rejected by the relevant layers.
- Existing avatar/atomic-publication tests reflect the new policy without weakening their original invariant.
- All required project checks pass; update current media-policy documentation/specs.

## Out of scope
Legacy native Douyin acquisition, changing input sharing domains, provider endpoints, partial success for invalid covers, deployment and broadening other platforms.

## Validation
Run targeted provider/media/API tests, then ruff format/check, mypy, pytest, compileall, and OpenAPI JSON validation. A bounded local real-provider parse and complete independent video/cover retrieval may use the already authorized sample without saving secrets or signed URLs into the repository. Report any live limitations separately.
