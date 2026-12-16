# Validation

## Local real-network smoke, 2026-11-30

Using the user-authorized Douyin short link, a local TestClient application used actual ProviderAdapter/SafeHTTP acquisition and actual signed media-route retrieval with publication enabled. Diagnostic logs and signed URLs were suppressed. No production deployment or configuration change was made.

- POST /api/v1/parse with refresh=true: HTTP 200, success=true, 2.79 seconds.
- Independent complete video GET through local media route: HTTP 200, video/mp4, 4,844,792 bytes, 1.58 seconds; MP4 magic verified; byte count matched Content-Length.
- Independent complete cover GET: HTTP 200, image/jpeg, 17,560 bytes, 0.16 seconds; JPEG magic verified; byte count matched Content-Length.
- Request/response bodies, sample token, work ID, cookies and signed media URLs are not persisted in task evidence.

## Offline checks

Implementer: 113 targeted provider/media/transport/API tests passed. Independent full-scope review found no issues. Full suite: 506 passed in 1.50 seconds, including mixed public/private DNS and existing Xiaohongshu API routes. Ruff format (57 files), Ruff lint, mypy (33 source files), compileall, OpenAPI JSON validation and git diff --check all passed.

## VPS deployment and local public-domain acceptance, 2026-11-30

The user subsequently authorized Git commit/push, VPS pull/deployment and tests from the local machine. Commit `eafa17de2188ae17840da39d823aecdd674c5f49` was pushed to origin/main and pulled on the VPS. Docker Compose rebuilt and recreated only api; final container status was running/healthy. Local, VPS checkout and container media_policy.py SHA-256 matched (`244addbe68fed4981fa67688950a39f88e78a7823d7f7b52474f04300a6bf24c`).

From the local machine against https://xiguahong.dpdns.org with normal TLS verification:

| Check | Result |
| --- | --- |
| Health | HTTP 200, status=ok |
| Missing API key | HTTP 401, UNAUTHORIZED |
| Fresh parse | HTTP 200, success=true, cache miss, 1.70 seconds |
| Complete video GET | HTTP 200, video/mp4, 4,844,792 bytes, 4.20 seconds |
| Complete cover GET | HTTP 200, image/jpeg, 17,560 bytes, 1.20 seconds |
| Complete avatar GET | HTTP 200, image/webp, 1,456 bytes, 0.52 seconds |
| Video/cover/avatar HEAD | All HTTP 200 with matching MIME and length |
| Repeated parse | HTTP 200, cache hit, 0.22 seconds |

All downloaded files passed magic/type and complete Content-Length checks; every media URL used the configured public relay origin. VPS request and media-completion logs confirmed OK with matching byte totals. Runtime policy checks admitted an arbitrary domain for Douyin and rejected it for Xiaohongshu, Bilibili and unknown.

The earlier pull was blocked only by existing Trellis config/journals and an untracked task archive. All originals were backed up; the original VPS journal remains separately preserved. Durable deployment/config/history backup: `/var/backups/parse-video/parse-video-douyin-nps_o0t2`. Previous image remains tagged `parser-video:rollback-parse-video-douyin-nps_o0t2`. No original records were discarded.

## Limits

The authorized sample passed both local and deployed public-network acceptance. WeChat device behavior and broad platform success rates remain outside this verification. Other platforms retain their original policy, verified by regression tests and runtime policy checks; no new live Xiaohongshu sample was requested. The user reported no apparent problem after deployment and authorized final archival cleanup.
