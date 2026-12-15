# Project state (read this first)

A short map for any agent or Claude thread starting work here, so it reads only what the task needs.
It is an index, not the source of truth: check the file it points to before relying on a detail,
and update this page in the same commit when a fact below changes.

Last checked: 2026-12-08 (main @ fa580fb). Text and frame review now run on Groq with Cloudflare as fallback (PR 6, 7); check `LLM_*_PROVIDERS` in `worker/llm.py`.

## What this is
**Daily format from 2026-12-11: comic "animal watches humans" clips** (owner-approved 2026-12-10). An animal narrates a
funny observation of human behaviour, ending on one sourced real fact; comic style B drawn in code (pycairo), Chatterbox
"voice 2" (open source, free; synthetic reference `assets/voice/ref_heart.wav`), original music/SFX. 2/day, 30-45 s vertical,
same file to YouTube Shorts and Facebook Reels, same approval email. Episodes: `episodes/comic/CX-*.json` (format in its
README; 8 at launch = 4 days, series BENCH REVIEWS / FIELD NOTES / DAILY REPORT). `python worker/pipeline.py comic`
(the daily default) renders the next ones with `worker/comic_engine.py` + `worker/comic_art.py`. Add more before the library runs out.

**2026-12-10 only: animal-vision explainers** (AV-001/002 were made; the rest of `episodes/AV-*` is parked). One animal + one key fact per episode, 30-45 s vertical, English female
voice-over (Kokoro, free), real free-licence photos colour-transformed to simulate the animal's eyes, plus graphics.
2 episodes/day; the same vertical file goes to YouTube (as a Short) and Facebook (Reel). Episodes are hand-checked JSON in
`episodes/` (facts carry sources, photos are named Commons files or CC0 URLs); `python worker/pipeline.py animal` renders the
next unproduced ones (`worker/animal_vision.py`). Add new episodes to `episodes/` before the library runs out (6 at launch).
The old non-human POV story format (below) is retired; its unposted stories are marked RETIRED.

Old format, for reference: automated studio for original non-human POV short films: 2 stories/day, YouTube 16:9 + Facebook Reels 9:16,
free tiers only. Nothing goes public without an email approval bound to the file hash. `config/settings.json` `mode`
is `test` (YouTube private, Facebook draft).

## Where things run (no Claude in the daily loop)
| Part | Runs on | Source of truth |
|---|---|---|
| Production worker (research, script, visuals, render, review, final QC) | GitHub Actions `produce` | `.github/workflows/produce.yml` (cron, dispatch commands), `worker/pipeline.py` |
| Text, vision review, images | Groq / Gemini free tiers for text and review, Cloudflare Workers AI (10,000 neurons/day, resets 00:00 UTC) for images and fallback | `worker/llm.py` |
| Approval email, reply parsing, publishing, dashboard, analytics | Google Apps Script, `tick` every 10 min + `dailyAnalytics` 06:00 Bangkok | `apps_script/Code.js`, `apps_script/ApprovalCore.js` |
| State and audit trail | JSON in `state/`, every change is a commit | `state/*.json` |

Claude is used only in project chat/thread sessions. Rules for Claude scheduled tasks are in the project instructions.

## Pipeline
Stages per story: SCHEDULED > RESEARCH > SCRIPT > VISUALS > RENDER > REVIEW > QC > READY_FOR_APPROVAL,
then Apps Script: EMAIL_SENT > AWAITING_APPROVAL > APPROVED > SCHEDULED_FOR_PUBLISHING > PUBLISHED.
Side states: REVISION_REQUESTED, HOLD, APPROVAL_EXPIRED, PUBLISH_FAILED.
- Resume: each stage saves output to `work/<STORY>/` (kept by `actions/cache`) and an OK in `state/pipeline.json`;
  a re-run skips stages already OK for the current version. Do not restart a story from scratch.
- Budget: `llm._budget()` stops at 90% of the daily neurons, using the higher of `state/quota.json` and Cloudflare's
  analytics for the whole account (read at most every 10 min; falls back to the counter if unreadable).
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
- `tests/`: `node --test tests/*.test.js`, `python3 tests/test_sound_cues.py`, `python3 tests/test_final_qc.py`, `python3 tests/test_neuron_budget.py`,
  `python3 tests/test_cloudflare_path.py` (needs a local `work/STORY-001` render), `python3 tests/test_prune_work.py`.
- Storage after posting (owner, 2026-12-15): `cleanupPublished` in `apps_script/Code.js` trashes a clip's Drive previews
  24 h after it is PUBLISHED on both YouTube and Facebook (marks `previews.<ID>.cleaned`); `worker/prune_work.py` drops its `work/<ID>/` from the Actions cache.
- `/mnt/project-files/the-other-eyes/code/` is an older copy of this repo. Use the repo.

## Known issues (2026-12-08)
- 2026-12-07 used 10,109 neurons (Cloudflare analytics), over the free cap, while `state/quota.json` logged 4,164:
  the R&D workflow `rnd-ant-pov` calls FLUX outside the counter, and the counter priced an image at 57.6 instead of
  the measured 172.8. Fixed: `llm.neurons_today()` now takes the higher of the counter and Cloudflare's own figure
  for the account (`cfusage` shows it per hour and model).
- The 2026-12-08 07:05 run was refused by Cloudflare with 0 neurons used that day; cause not confirmed.
- STORY-002 to 005 are on HOLD; STORY-001 is waiting for revision.

## Working rules for Claude threads
- Read this page, then only the files the task touches. Check `git log` since "Last checked" for changes.
- Test with `pilot` (offline) or after the daily run, so tests do not use the production quota.
- Do not change cron, models, API config, secrets or publishing without the owner's approval.
