"""Learning loop tests, offline: network and model calls are replaced by fakes.
Run: python3 tests/test_learning.py"""
import importlib, json, os, shutil, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "worker"))
TMP = tempfile.mkdtemp()
KB = os.path.join(TMP, "knowledge")
os.makedirs(KB)
for f in ("roster.json", "sources.json"):
    shutil.copy(os.path.join(ROOT, "knowledge", f), KB)
os.environ["KB_DIR"] = KB
import learn, pipeline
importlib.reload(learn)

FAKE_ITEMS = [
    {"title": "Ducking ambience under key sound effects improves clarity", "url": "https://example.org/paper-ducking", "published": "2026-11-20",
     "summary": "Study of sound mix and audio masking in film: ducking ambience makes key sound cues audible.", "tier": "peer_reviewed", "extra": {"cited_by": 60}},
    {"title": "Hook design and curiosity in short story openings", "url": "https://example.org/hook", "published": "2026-10-01",
     "summary": "Narrative hook, curiosity gap and suspense in the first seconds of a story.", "tier": "peer_reviewed"},
    {"title": "Kuleshov effect", "url": "https://en.wikipedia.org/wiki/Kuleshov_effect", "published": "",
     "summary": "A film editing effect: viewers derive meaning from the cut between two shots.", "tier": "reference", "extra": {"evergreen": True}},
] + [{"title": f"Composition and lighting for image generation consistency {n}", "url": f"https://example.org/visual-{n}", "published": "2026-12-01",
      "summary": "Character consistency, colour and composition in diffusion image generation.", "tier": "preprint"} for n in range(4)]


def fake_fetch(sid, src, day_index):
    return [dict(i, source_id=sid, tier=i["tier"]) for i in FAKE_ITEMS]


calls = []


def fake_llm(system, user, schema, est=250):
    calls.append(user[:40])
    if "Story ID EXP" in user:   # offline A/B script generation
        story = json.load(open(os.path.join(ROOT, "stories", "STORY-001.json")))
        if "Lesson under test" in system:
            return story
        story["shots"] = story["shots"][:4]   # the 'without' arm writes a short script
        return story
    return {"findings": [
        {"ref": "C1", "key_point_th": "ลดเสียงพื้นหลังเมื่อเสียงสำคัญดัง", "application_th": "ใช้ ducking", "lesson_en": "Duck the ambience 6 dB under every key sound cue.",
         "addresses_problem": "P1", "evidence_type": "fact", "confidence": "high", "share_with": ["post_production_review", "nonexistent_role"], "risk": ""},
        {"ref": "C99", "key_point_th": "แหล่งที่ไม่มีจริง", "lesson_en": "x"}],
        "experiment": {"hypothesis": "Ducking reduces failed key cues", "factor": "ducking", "baseline": "none", "variant": "-6 dB", "metric": "key_sound_fail_rate", "min_n": 4},
        "proposal": {"lesson_en": "Open with the protagonist's own sound inside the first 3 seconds.", "target": "prompt_note", "why_th": "hook", "based_on": ["C2"]},
        "next_objective_th": "ศึกษาเรื่อง sidechain"}


learn.fetch_source = fake_fetch
learn.llm_call = fake_llm
ok = 0


def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1


# deterministic checklist
s1 = json.load(open(os.path.join(ROOT, "stories", "STORY-001.json")))
lint = learn.story_lint(s1)
check(lint["checks"]["runtime_60_90s"] and lint["score"] >= 80, f"STORY-001 should pass most checks: {lint}")
short = dict(s1, shots=s1["shots"][:4])
check(not learn.story_lint(short)["checks"]["runtime_60_90s"], "a 4-shot cut must fail runtime")

# recurring problems from the real review files
rec = learn.recurring_problems(learn.review_files())
check(any(p["role"] == "editing_sound" and "audible" in p["example"] for p in rec), "key-sound problem should recur")

# rotation: 3 agents per night, oldest first
check(learn.rotation(learn.jload("roster.json", {}), {}, 3) == ["head_producer", "research", "story_director"], "first night rotation")
st = {r: {"last": "2026-12-08"} for r in ["head_producer", "research", "story_director"]}
check(learn.rotation(learn.jload("roster.json", {}), st, 3) == ["visual_design", "editing_sound", "post_production_review"], "second night rotation")

# a daily run
learn.daily(["editing_sound", "story_director"])
ents = learn.entries()
check(len(ents) == 2, f"one validated finding per agent, fabricated C99 dropped: {len(ents)}")
e = ents[0]
for k in ("date", "agent", "topic", "source", "reliability", "key_point_th", "application_th", "experiment_result", "status", "risks"):
    check(k in e, f"entry field {k}")
check(e["source"]["url"] == "https://example.org/paper-ducking" and e["reliability"] == "high", "source and reliability come from the fetched item, not the model")
check("nonexistent_role" not in e["shared_with"], "unknown roles are filtered from sharing")
props = learn.jload("proposals.json", {})["items"]
check(len(props) == 2 and all(p["status"] == "pending" for p in props), "proposals wait for the owner")
exps = learn.jload("experiments.json", {})["items"]
check(any(x["type"] == "offline_script_ab" and x["status"] == "running" for x in exps), "story director proposal starts an offline A/B")
check(os.path.exists(os.path.join(KB, "reports", "daily", learn.today() + ".md")), "daily report written")
status = learn.jload("status.json", {})
check(status["agents"]["editing_sound"]["mode"] == "learned" and status["kb_total"] == 2, "dashboard status")

# a second run the same day does not re-learn the same URLs
learn.daily(["editing_sound"])
check(len(learn.entries()) == 3, "second run picks an unseen source")  # C1 now points at the next unseen item

# offline A/B: run pairs until min_n, then judge
for x in learn.jload("experiments.json", {})["items"]:
    if x["type"] == "offline_script_ab":
        x["min_n"] = 2; x["pairs"] = [learn.script_ab(x), learn.script_ab(x)]
        check(learn.judge_experiment(x) == "supported", f"lesson arm scores higher: {x.get('result')}")

# discover-only when the model is unavailable: nothing is stored as knowledge
def boom(*a, **k):
    raise RuntimeError("no model credentials")
learn.llm_call = boom
n = len(learn.entries())
learn.daily(["visual_design"])
check(len(learn.entries()) == n and learn.jload("status.json", {})["agents"]["visual_design"]["mode"] == "discover_only", "no model, no knowledge")

# approve > apply > production prompt > rollback
pid = props[0]["id"]
learn.decide(pid, "approved", "owner-test")
learn.daily([])   # approved proposals are applied by the nightly run
pb = learn.playbook()
check(pb["version"] == 1 and pb["lessons"], "applied lesson bumps the playbook version")
pipeline.ROOT, old = TMP, pipeline.ROOT
role = props[0]["role"]
check(props[0]["lesson_en"] in pipeline.playbook_notes(role), "production prompt carries the approved lesson")
learn.rollback(0, "owner-test")
check(pipeline.playbook_notes(role) == "", "rollback removes it from production")
check(next(p for p in learn.jload("proposals.json", {})["items"] if p["id"] == pid)["status"] == "rolled_back", "proposal marked rolled back")
pipeline.ROOT = old

# weekly review and post-video reviews
w = learn.weekly()
check("summary_th" in w and set(w["agents"]) == set(learn.jload("roster.json", {})["roles"]), "weekly covers every agent")
vr = learn.jload("video_reviews.json", {})["items"]
check("STORY-004_v2" in vr and vr["STORY-004_v2"]["dragging_parts"], "post-video review flags frozen picture as dragging")

shutil.rmtree(TMP)
print(f"learning tests: {ok} checks passed")
