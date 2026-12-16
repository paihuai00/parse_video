# Validation

## Regression and offline checks

- Both compact field aliases reproduced the original `UNSUPPORTED_CONTENT` failure before the fix.
- After the fix, 106 targeted tests and all 514 tests passed. Ruff formatting and lint, mypy, compileall, OpenAPI JSON validation, `git diff --check`, and `docker compose config --quiet` passed. A separate code review confirmed the results.
- Commit `d083d5f835fd80f9d752a4c4b0a64a2f2e7ad5cf` was pushed to `origin/main` after local acceptance. The checked-out source and the local and VPS running containers had the same provider-module SHA-256: `b8b1d778aff980638310c23d85b252740b5f98e43cf1ff53ecc834aca4ef69e1`.

## Local Docker acceptance

The independent localhost candidate reused the existing Chromium runtime and lockfile dependencies with the updated application source. With media publication enabled, the authorized sample returned 200 with images 1 and 2 and one nested motion video at image 2. The still JPEG (44,802 bytes) and motion MP4 (239,787 bytes) downloaded in full, with matching signatures and Content-Length. Parse request `26a0fcae-a8d1-42fd-89ec-174bbfe86769`.

After switching the local Compose API, the original cURL at `127.0.0.1:8000` returned the same image arrangement with 200. Parse request `821d687a-579b-4046-bb32-995ef94d7f08`. The local rollback image is `parser-video:rollback-local-live-photo-20261204`.

## VPS deployment and public acceptance

- The VPS checkout at `/var/ai_project/parse_video` fast-forwarded to the same commit. The repo Dockerfile built the candidate image. The isolated candidate used production Compose settings and passed the live parse, still download and motion download before the formal container was switched. Candidate parse request `0ee3e721-7a1c-425e-a120-42fcee98abac`.
- The formal `api` container was recreated and reported healthy. The previous image is tagged `parser-video:rollback-before-d083d5f`. The candidate container and its temporary network were removed after public acceptance.
- Two independent public HTTPS refresh requests returned HTTP 200 with images 1 and 2 and motion only at image 2. Parse request IDs were `069fecab-34d3-4215-975f-ae3212ddd289` and `6635cd5a-7506-46d1-bea5-bc778ef92e33`.
- The public relay served the JPEG (44,802 bytes, request `a1c34e8d-24d7-467c-9c72-707afd4b860d`) and MP4 (239,787 bytes, request `0be15e4f-3b15-4c67-802e-2066674cbecb`) with HTTP 200, matching file signatures and Content-Length. Production logs recorded both transfers completed successfully with matching byte totals.
