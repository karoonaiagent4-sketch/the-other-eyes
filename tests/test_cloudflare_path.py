"""Offline test of the Cloudflare-only path: agents, frame-grid review, neuron budget. Run: python3 tests/test_cloudflare_path.py"""
import json, os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "worker"))
tmp = tempfile.mkdtemp(); os.environ.update(CF_ACCOUNT_ID="acct", CF_API_TOKEN="tok", QUOTA_FILE=os.path.join(tmp, "quota.json"))
os.environ.pop("GEMINI_API_KEY", None)
import llm
calls = []
def fake_req(url, body=None, headers=None, method=None, raw=False):
    calls.append((url, body))
    assert headers["Authorization"] == "Bearer tok"
    c = body["messages"][1]["content"]
    if isinstance(c, list):
        assert c[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        return {"result": {"response": '```json\n{"issues":[{"timecode":"00:50","problem":"sock tiny","viewer_impact":"x","fix":"push in","owner":"Story Director","severity":"NOTE"}],"muted_comprehension":"yes"}\n```',
                           "usage": {"prompt_tokens": 3000, "completion_tokens": 300}}}
    return {"result": {"response": {"ok": True}, "usage": {"prompt_tokens": 1000, "completion_tokens": 200}}}
llm._req = fake_req
ok = 0
assert llm.provider() == "cloudflare"; ok += 1
assert llm.chat_json("sys", "hi", "{}") == {"ok": True}; ok += 1
story = json.load(open(os.path.join(ROOT, "work/STORY-001/story_v2.json")))
grid, step = llm.frame_grid(os.path.join(ROOT, "work/STORY-001/STORY-001_9x16_v2.mp4"), "9x16")
assert grid[:2] == b"\xff\xd8" and len(grid) < 1_500_000, len(grid); ok += 1
open(os.path.join(tmp, "grid.jpg"), "wb").write(grid)
issues = llm.review_video(os.path.join(ROOT, "work/STORY-001/STORY-001_9x16_v2.mp4"), "9x16", story)
assert issues and issues[0]["timecode"] == "00:50"; ok += 1
q = json.load(open(os.environ["QUOTA_FILE"]))
day = list(q.values())[0]
exp = round(1000*24545/1e6 + 200*77273/1e6, 1) + round(3000*24545/1e6 + 300*77273/1e6, 1)
assert abs(day["cf_neurons"] - exp) < 0.2, (day, exp); ok += 1
day["cf_neurons"] = 8990; json.dump({list(q)[0]: day}, open(os.environ["QUOTA_FILE"], "w"))
try:
    llm.chat_json("sys", "x" * 4000, "{}"); raise SystemExit("budget guard did not stop")
except llm.QuotaExhausted:
    ok += 1
print(f"cloudflare path: {ok}/6 passed; grid {len(grid)//1024} KB at {os.path.join(tmp,'grid.jpg')}")
