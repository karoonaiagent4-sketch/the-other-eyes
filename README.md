# The Other Eyes

Automated studio for original non-human POV short films (2 stories/day, YouTube 16:9 + Facebook 9:16), 0-baht free tiers only.

- `worker/` render, sound, review and the agent pipeline (runs on GitHub Actions, `.github/workflows/produce.yml`)
- `apps_script/` control plane on Google Apps Script: approval email, reply parsing, dashboard, publishing
- `agents/` show bible + system prompts for the 10 agents
- `stories/` story and shot-list JSON
- `state/` pipeline/approval state (every change is a commit = audit trail)
- `tests/` `node --test tests/*.test.js`, `python3 tests/test_sound_cues.py`, `python3 tests/test_cloudflare_path.py`

Secrets: GitHub Actions secrets `CF_ACCOUNT_ID`, `CF_API_TOKEN` (optional `GEMINI_API_KEY`); Apps Script Script properties. Never in code.
Mode starts as `test` (YouTube private, Facebook DRAFT). Nothing is public without an email approval bound to the file hash.

## Agent office page (iPhone home screen)

`apps_script/Office.html` is an isometric "AI office" view of the agents: one desk per agent, floor cables that pulse when a step runs, incoming tasks, an activity log, and "posted today X / `stories_per_day`". It is served by the same Apps Script web app at `<WEBAPP_URL>?view=office` and reads live data through `getOfficeData()` (state/*.json and config/settings.json from this repo) on every press of Refresh, and every 2 minutes while open. Open that URL in Safari while signed in to the owner's Google account, then Share > Add to Home Screen.
