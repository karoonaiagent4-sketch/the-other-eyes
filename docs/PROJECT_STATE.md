# Project state (read this first)

A short map for any agent or Claude thread starting work here, so it reads only what the task needs.
It is an index, not the source of truth: check the file it points to before relying on a detail,
and update this page in the same commit when a fact below changes.

Last checked: 2026-12-08 (main @ 0bf2091).

## What this is
Automated studio for original non-human POV short films: 2 stories/day, YouTube 16:9 + Facebook Reels 9:16,
free tiers only. Nothing goes public without an email approval bound to the file hash. `config/settings.json` `mode`
is `test` (YouTube private, Facebook draft).

## Where things run (no Claude in the daily loop)
| Part | Runs on | Source of truth |
|---|---|---|
| Production worker (research, script, visuals, render, review, final QC) | GitHub Actions `produce` | `.github/workflows/produce.yml` (cron, dispatch commands), `worker/pipeline.py` |
| Text, vision review, images | Cloudflare Workers AI free tier, 10,000 neurons/day, resets 00:00 UTC (07:00 Bangkok) | `worker/llm.py`, models in `config/settings.json` |
| Approval email, reply parsing, publishing, dashboard, analytics | Google Apps Script, `tick` every 10 min + `dailyAnalytics` 06:00 Bangkok | `apps_script/Code.js`, `apps_script/ApprovalCore.js` |
| State and audit trail | JSON in `state/`, every change is a commit | `state/*.json` |

Claude is used only in project chat/thread sessions. Rules for Claude scheduled tasks are in the project instructions.

## Pipeline
Stages per story: SCHEDULED > RESEARCH > SCRIPT > VISUALS > RENDER > REVIEW > QC > READY_FOR_APPROVAL,
then Apps Script: EMAIL_SENT > AWAITING_APPROVAL > APPROVED > SCHEDULED_FOR_PUBLISHING > PUBLISHED.
Side states: REVISION_REQUESTED, HOLD, APPROVAL_EXPIRED, PUBLISH_FAILED.
- Resume: each stage saves output to `work/<STORY>/` (kept by `actions/cache`) and an OK in `state/pipeline.json`;
  a re-run skips stages already OK for the current version. Do not restart a story from scratch.
- Budget: `llm._budget()` stops at 90% of the daily neurons; every call is counted in `state/quota.json` (estimated
  from token usage, not Cloudflare's own figure).
- Revision: `auto_revise()` regenerates only the flagged shots. Loop limit `MAX_LOOPS` per owner.
- Final QC: rule checks (lengths, AI disclosure, Reels <= 90 s, no credit lines) always apply; the model check adds to
  them and is skipped when a rule already failed.

## Agents
Prompts in `agents/prompts.json` (`_shared` is prepended to each): head_producer, research, story_director,
visual_design, editing_sound, post_production_review, final_qc, publishing, analytics, learning.
Show rules: `agents/show_bible.md`.

## Files worth knowing
- `stories/STORY-001.json`: schema example the script agent copies.
- `state/ready.json`: what is waiting for approval. `state/approvals.json`: requests, approvals, publish log.
- `state/reviews/`: saved review + story per version.
- `tests/`: `node --test tests/*.test.js`, `python3 tests/test_sound_cues.py`, `python3 tests/test_final_qc.py`,
  `python3 tests/test_cloudflare_path.py` (needs a local `work/STORY-001` render).
- `/mnt/project-files/the-other-eyes/code/` is an older copy of this repo. Use the repo.

## Known issues (2026-12-08)
- The 07:05 run on 2026-12-08 stopped at the first call (STORY-006, STORY-007 RESEARCH ERROR): Cloudflare answered
  "used up your daily free allocation", while `state/quota.json` has no usage logged for that day. Something outside
  this counter is using the same account's neurons, or the counter is missing calls.
- `cfusage` (actual neurons per hour and model) fails with "not authorized for that account": the API token needs
  Account Analytics Read.
- STORY-002 to 005 are on HOLD; STORY-001 is waiting for revision.

## Working rules for Claude threads
- Read this page, then only the files the task touches. Check `git log` since "Last checked" for changes.
- Test with `pilot` (offline) or after the daily run, so tests do not use the production quota.
- Do not change cron, models, API config, secrets or publishing without the owner's approval.
