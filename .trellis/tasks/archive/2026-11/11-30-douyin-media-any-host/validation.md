# Validation

## Local real-network smoke, 2026-11-30

Using the user-authorized Douyin short link, a local TestClient application used actual ProviderAdapter/SafeHTTP acquisition and actual signed media-route retrieval with publication enabled. Diagnostic logs and signed URLs were suppressed. No production deployment or configuration change was made.

- POST /api/v1/parse with refresh=true: HTTP 200, success=true, 2.79 seconds.
- Independent complete video GET through local media route: HTTP 200, video/mp4, 4,844,792 bytes, 1.58 seconds; MP4 magic verified; byte count matched Content-Length.
- Independent complete cover GET: HTTP 200, image/jpeg, 17,560 bytes, 0.16 seconds; JPEG magic verified; byte count matched Content-Length.
- Request/response bodies, sample token, work ID, cookies and signed media URLs are not persisted in task evidence.

## Offline checks

Implementer: 113 targeted provider/media/transport/API tests passed. Independent full-scope review found no issues. Full suite: 506 passed in 1.50 seconds, including mixed public/private DNS and existing Xiaohongshu API routes. Ruff format (57 files), Ruff lint, mypy (33 source files), compileall, OpenAPI JSON validation and git diff --check all passed.

## Limits

This proves the repaired local path against one real sample. It does not establish production deployment, VPS egress, WeChat device behavior, or broad platform success rates. Other platforms are covered by offline regression, not new live samples.
