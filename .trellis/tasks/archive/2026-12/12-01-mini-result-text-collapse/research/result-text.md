# Result text collapse — analysis

## Evidence scope

Read-only investigation of `/Users/didi/ai_project/video_download_mini` on 2026-12-01. Paths below are relative to that target. No runtime, simulator, device or automated tests were executed. The supplied screenshot is a visual reference, not an API fixture.

| Evidence | Current behavior |
| --- | --- |
| `utils/parser.js:72`–`:75` | Retains string title and desc as separate fields. |
| `utils/media.js:120`, `:132`–`:133` | Normalization preserves title and desc. |
| `pages/index/index.wxml:55` | Home passes currentVideo and independent save props into video-card. |
| `components/video-card/video-card.wxml:3` | One full title node with 分享内容 fallback; no separate hashtag block. |
| `components/video-card/video-card.wxml:4` | Optional separate description. |
| `components/video-card/video-card.wxss:6` | Title: 32rpx, line-height 1.55, weight 600, unrestricted height. |
| `components/video-card/video-card.wxss:7` | Description: 24rpx, line-height 1.6, max-height 78rpx, overflow hidden. |
| `components/video-card/video-card.js:29` | Local component state is available for presentation flags. |
| `components/video-card/video-card.js:75` | video observer currently resets gallery and save feedback. |
| `components/video-card/video-card.js:106` | Swiper navigation updates gallery state locally. |
| `app.json:16` | Skyline renderer; glass-easel framework. |

Bold unrestricted title styling matches the screenshot. Treat heading and hashtags as one field unless actual data establishes separate structure. Splitting on the first # can misclassify normal prose and adds unnecessary parsing for basic folding.

## Approved approach — two-line title

The user specified two default lines with an ellipsis on overflow and approved the generated collapsed/expanded comparison image, then explicitly requested implementation. Use local expanded and overflow state, keep source data intact, clamp the whole title to two visual lines with an ellipsis, and add an adjacent 展开 / 收起 control. Short titles have neither an ellipsis nor a toggle. No new dependency, server field, shared component or persistent preference is needed for this small change.

Detect actual rendered overflow rather than counting characters. Screen width, Chinese/Latin glyph widths, emoji and newlines alter wrapping. A possible implementation uses a separate noninteractive measurement node with matching width and typography, measured after layout against the collapsed height. This is a candidate only: validate Skyline text-clamping and measurable hidden-node behavior before choosing exact APIs/styles. Do not assume browser -webkit-line-clamp works unchanged. Measurement content must not duplicate visible or accessible text.

Associate asynchronous measurements with the current text and discard stale callbacks. Re-measure on text or relevant width changes without observer loops. Reset for genuinely changed content; preserve state for gallery navigation and independent save props. Inspect same-content media refresh before choosing identity comparison: a new object reference alone does not establish a new result.

Start without height animation. Match the card's visual tokens and make the control clearly clickable. Apply the shared card behavior consistently across platforms. Keep the independent desc field unchanged: the requested screenshot area is the title/hashtag block.

## Expected change surface

- `components/video-card/video-card.wxml`: title wrapper and toggle control.
- `components/video-card/video-card.wxss`: collapsed/expanded styles and control spacing.
- `components/video-card/video-card.js`: toggle, reset and overflow measurement lifecycle if needed.
- Update the target component guideline only if implementation reveals a reusable renderer constraint.

## Later validation

Existing `tests/mini-program/guidedUi.test.js:100` and `buttonMotion.test.js:1` load Component definitions with lightweight mocks. Reuse the pattern for meaningful toggle/reset/stale-measurement transitions if tests are needed. Static template assertions cannot establish actual wrapping.

Candidate regression command, run from target after implementation:

```bash
node --test tests/mini-program/*.test.js
```

Manually check long/short/exact-boundary titles, fallback, mixed scripts, emoji, newlines, continuous hashtags, narrow/wide screens, new-result reset, and same-result download/gallery state. Exercise preview and saving while expanded. Record simulator and real-device results separately; none is claimed here.

## Repository constraints

- Current parse_video frontend index is inactive. Target AGENTS.md and `.trellis/spec/frontend/component-guidelines.md` govern future code.
- Target status initially contains an untracked `.trellis/tasks/12-01-download-pipeline-optimization/`; preserve it.
- Target `.trellis/business-memory.md` requires approval for every memory integration write. The user explicitly chose to skip business-memory and proceed. No run, binding, skip marker or durable business document is written.
- Revised PRD scopes folding to the whole title, defaults to two lines with overflow ellipsis, and leaves desc unchanged. Planning and visual review are approved.

## Implementation preflight findings

- Local Skyline skills document native `<text max-lines="2" overflow="ellipsis">`; expanded text omits max-lines. Source: `/Users/didi/.codex/skills/skyline-components/references/media/text.md` and `skyline-wxss/references/text.md`. Official WeChat text documentation fetch failed, so no claim of live official-page verification is made.
- DevTools is installed and target project already open with the six-item capybara gallery. Its visible renderer label is WebView despite app.json declaring Skyline; renderer-specific evidence must remain separate.
- DevTools CLI automation could not initialize because the IDE service port is disabled. No security settings were changed. Native CUA interaction remains available for manual simulator inspection.
- Target now has concurrent download-pipeline edits to card JS/WXML, Home, history, recovery/downloader, tests and specs. Preserve them; this task owns only title presentation changes and dedicated title tests/spec notes.
