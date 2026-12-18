# VPS rollout and public acceptance record

Follow-up (2026-12-18): the separately authorized runtime timeout rollout is now
applied on the same image: parse total 45 seconds and target Nginx parse read/send
60 seconds. B fresh checks and complete public media download passed; C completed
with PROVIDER_EXHAUSTED, so public acceptance remains partial. See
[timeout-extension.md](timeout-extension.md) for the current configuration and
evidence. The 20-second deployment observations below remain historical records.

User authorized code commits/push, VPS fast-forward pull/deploy through the existing Termius session, and independent public HTTPS acceptance. The independent Paseo worker implemented; the coordinator reviewed, committed, deployed and ran acceptance.

## Final deployment state

- Pushed main commits: `45d3529` (keyed gateway and bounded same-work MP4 selection), `668bdba` (Douyin provider read budget within original total Deadline), `c3464b6` (svparse-first provider order).
- VPS checkout `/var/ai_project/parse_video` and running image `parser-video:c3464b6` are at `c3464b603590c2e81641959c6b76ba2318f5b013`; production container is healthy.
- All 34 Python source hashes in the running container match the checkout. Runtime/security/resource/port configuration invariants match the previous deployment. Provider key is configured; secret `.env` remains 0600.
- Existing remote Trellis index was backed up and restored byte-for-byte around the first fast-forward pull. Other existing remote/local task records and local `output/` were preserved. No worktree or branch switch.
- Root-private evidence/rollback directory `/root/parse-video-deploy-45d3529` remains 0700. Original deployment and pre-priority image/config/env snapshots are retained. The temporary loopback-only candidate container was removed after evidence was saved; production remains running.
- Local Docker was also rebuilt from final source and reached healthy.

## Quality and candidate acceptance

- Worker full suite: 626 passed; focused providers suite: 150 passed. Ruff formatting/check, Mypy (34 source files), compileall, OpenAPI and whitespace checks pass. Coordinator separately reviewed the source/spec diffs and reran the 12 wire/read-budget regressions.
- Final candidate: A HTTP 200 in 6.724s; B HTTP 200 in 16.838s. Both returned one video. Complete candidate relay GETs passed: A 71,393,220 bytes (3.923s), B 2,132,315 bytes (0.507s), exact Content-Length and EOF; SHA-256 matches the independently validated local media.
- These candidate results establish functional capability; they do not establish final production/public stability.

## Formal and public results: NOT fully accepted

- Final formal loopback smoke: A HTTP 200 in 17.367s; B HTTP 504 / UPSTREAM_TIMEOUT at the original 20s deadline. The smoke command exited 1; no production full-download pass is claimed for this final smoke.
- Final Mac public fresh parse: A repeatedly returned HTTP 504 with non-JSON body and no application X-Request-ID. Recorded serial A attempts include 21.109s and a last bounded attempt at 21.518s. No retries were added to product code.
- B public fresh parse: HTTP 504 in 21.440s. The subsequent padded-B fresh parse succeeded HTTP 200 in 7.831s, with the exact authorized resolved identity and one video.
- The final padded-B response's own public media ticket was downloaded completely: HTTP 200, video/mp4, 2,132,315 bytes equal Content-Length, complete EOF, MP4 boxes ftyp/moov/free/mdat exactly covering the file, SHA-256 `2ffa9e5eed1d39df035ed4414644c1d8086fd25d8bef37b9ef6d63f3f256f8be`, 5.360s.
- Public health checks returned 200 and missing caller-key checks returned 401. Thus public reachability exists, while fresh parsing remains intermittent.
- Previous 668bdba public A/B successes and both complete public downloads remain historical evidence; the padded-B 504 from that deployment is retained. They are not relabeled as final-revision acceptance.

## Current blocker and diagnostic limits

- Nested work telemetry reports parse_queue=0ms. caller phase=work_wait/attempts=[] represents waiting for the complete independent work task, not admission queue evidence. The actual provider attempts are in payload.work.attempts.
- Final formal A: svparse completed unavailable after 10.491s, optional ifphp skipped, dyjx then succeeded. Other failed work traces spent roughly 10-12s in svparse before dyjx was cancelled at the original total deadline.
- A single bounded original SafeHTTP/provider client probe inside the final VPS container, using the configured key and exact fixed svparse endpoint, returned HTTP 522 after 13.683s, with an empty body and no JSON. This is a completed upstream HTTP error, not a success schema to normalize or a local 5s ReadTimeout.
- A later local Docker probe with the same implementation/key/endpoint/sample returned HTTP 200/business 200, data object present, in 3.886s. The probes were not simultaneous and do not prove a specific geographic, DNS, routing or provider-origin root cause. VPS-to-provider availability differs in the observed runs.
- Public non-JSON 504 without an app request ID is retained as a separate proxy-layer symptom; it is not asserted to be the application's JSON error envelope. Host nginx read budgets observed include 25s for API locations; no proxy/DNS/TLS policy was changed.
- No additional source-order changes, hedging, global deadline increase, weakened media checks or credentials for a new fallback were introduced. A further availability-policy change or independent provider needs separate evidence/review; current two endpoints share one upstream operator.

## Private evidence

- VPS directory: candidate4.status / candidate4-smoke.log; switch-final-run.log; production-final.status / production-final-smoke.log; gateway-diagnostic2.log; final-safe-telemetry.json; final-rollout-summary.json. Raw private response/download evidence and rollback snapshots remain there.
- Mac directories: `/tmp/parse-video-public-c3464b6/`, `/tmp/parse-video-public-c3464b6-serial/`, `/tmp/parse-video-public-c3464b6-b-only/`, `/tmp/parse-video-public-c3464b6-final-a/`; local comparison `/tmp/parse-video-final-local-contrast.log`. Earlier media evidence remains under `/tmp/parse-video-public-45d3529/`.
- No provider key, sample token, actual note ID or signed media URL is copied into this record.

Deployment is complete; the final fresh-public parsing acceptance remains blocked by observed upstream failures. Functional local/candidate acceptance and deployment acceptance are recorded separately.
