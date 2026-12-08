# The Other Eyes

Automated studio for original non-human POV short films (2 stories/day, YouTube 16:9 + Facebook 9:16), 0-baht free tiers only.

- `worker/` render, sound, review and the agent pipeline (runs on GitHub Actions, `.github/workflows/produce.yml`)
- `apps_script/` control plane on Google Apps Script: approval email, reply parsing, dashboard, publishing
- `agents/` show bible + system prompts for the 10 agents
- `stories/` story and shot-list JSON
- `state/` pipeline/approval state (every change is a commit = audit trail)
- `knowledge/` the team's persistent knowledge base and learning loop output (`worker/learn.py`, `.github/workflows/learn.yml`, nightly 02:00 Bangkok, 3 agents in rotation, weekly review Monday 03:00); see `knowledge/README.md`
- `tests/` `node --test tests/*.test.js`, `python3 tests/test_sound_cues.py`, `python3 tests/test_cloudflare_path.py`, `python3 tests/test_learning.py`

Secrets: GitHub Actions secrets `CF_ACCOUNT_ID`, `CF_API_TOKEN` (optional `GEMINI_API_KEY`); Apps Script Script properties. Never in code.
Mode starts as `test` (YouTube private, Facebook DRAFT). Nothing is public without an email approval bound to the file hash.
