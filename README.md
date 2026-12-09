# The Other Eyes

Automated studio for original non-human POV short films (2 stories/day, YouTube 16:9 + Facebook 9:16), 0-baht free tiers only.

- `worker/` render, sound, review and the agent pipeline (runs on GitHub Actions, `.github/workflows/produce.yml`)
- `apps_script/` control plane on Google Apps Script: approval email, reply parsing, dashboard, publishing
- `agents/` show bible + system prompts for the 10 agents
- `stories/` story and shot-list JSON
- `state/` pipeline/approval state (every change is a commit = audit trail)
- `knowledge/` the team's persistent knowledge base and learning loop output (`worker/learn.py`, `.github/workflows/learn.yml`, nightly 01:47 Bangkok, 3 agents in rotation, weekly review Monday 02:53); see `knowledge/README.md`
- `docs/SCHEDULE.md` schedule of every job (Bangkok time) and the rules for Claude scheduled tasks (shared Claude quota with 3 other projects)
- `tests/` `node --test tests/*.test.js`, `python3 tests/test_sound_cues.py`, `python3 tests/test_cloudflare_path.py`, `python3 tests/test_provider_routing.py`, `python3 tests/test_learning.py`

Secrets: GitHub Actions secrets `CF_ACCOUNT_ID`, `CF_API_TOKEN` (optional free `GEMINI_API_KEY`, `GROQ_API_KEY`); Apps Script Script properties. Never in code.
AI providers: images always use Cloudflare. Text agents and frame review follow the repo variables `LLM_TEXT_PROVIDERS` / `LLM_VISION_PROVIDERS` (comma list, tried in order); the workflow defaults both to `groq,cloudflare`, and a variable set to `cloudflare` goes back to Cloudflare only. Before switching, run the workflow with command `llmcompare` and read `state/llm_compare.json`.
Mode starts as `test` (YouTube private, Facebook DRAFT). Nothing is public without an email approval bound to the file hash.
