"""Offline test of text/vision provider routing and fallback (Gemini, Groq, Cloudflare). No network.
Run: python3 tests/test_provider_routing.py"""
import json, os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "worker"))
tmp = tempfile.mkdtemp()
os.environ.update(CF_ACCOUNT_ID="acct", CF_API_TOKEN="cf", GEMINI_API_KEY="gk", GROQ_API_KEY="qk", QUOTA_FILE=os.path.join(tmp, "quota.json"))
for k in ("LLM_TEXT_PROVIDERS", "LLM_VISION_PROVIDERS", "GEMINI_MODEL", "GROQ_MODEL"):
    os.environ.pop(k, None)
import llm

calls, fail = [], set()
def who(url):
    return "gemini" if "googleapis" in url else "groq" if "groq.com" in url else "cloudflare"
def fake_req(url, body=None, headers=None, method=None, raw=False):
    p = who(url); calls.append((p, url, body, headers))
    if p in fail:
        raise llm.QuotaExhausted(f"{p} 429 on requests per day (RPD)")
    if p == "gemini":
        return {"candidates": [{"content": {"parts": [{"text": "thinking...", "thought": True}, {"text": '```json\n{"by":"gemini"}\n```'}]}}]}
    if p == "groq":
        return {"choices": [{"message": {"content": '{"by":"groq"}'}}]}
    return {"result": {"response": {"by": "cloudflare"}, "usage": {"prompt_tokens": 100, "completion_tokens": 50}}}
llm._req = fake_req

def run(text=None, vision=None):
    for k, v in (("LLM_TEXT_PROVIDERS", text), ("LLM_VISION_PROVIDERS", vision)):
        os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    calls.clear()

ok = 0
# 1. Keys alone change nothing: default chain is Cloudflare only (today's production behaviour).
run(); assert llm.chain("text") == ["cloudflare"] and llm.chain("vision") == ["cloudflare"]
assert llm.chat_json("s", "u", "{}") == {"by": "cloudflare"} and [c[0] for c in calls] == ["cloudflare"]; ok += 1
# 2. Gemini first: used, right model and auth header, thought parts and code fences ignored.
run("gemini,groq,cloudflare"); assert llm.chat_json("s", "u", "{}") == {"by": "gemini"}
p, url, body, h = calls[0]; assert "gemini-3.5-flash-lite:generateContent" in url and h["x-goog-api-key"] == "gk"; ok += 1
# 3. Gemini rate-limited -> Groq, in JSON mode with its own key and a User-Agent; fallback counted.
fail = {"gemini"}; run("gemini,groq,cloudflare"); assert llm.chat_json("s", "u", "{}") == {"by": "groq"}
p, url, body, h = calls[1]; assert p == "groq" and body["model"] == "openai/gpt-oss-120b" and body["response_format"] == {"type": "json_object"}
assert body["include_reasoning"] is False and "reasoning_format" not in body
assert h["Authorization"] == "Bearer qk" and h["User-Agent"] and "JSON" in body["messages"][1]["content"]
assert list(json.load(open(os.environ["QUOTA_FILE"])).values())[0]["fallback_gemini"] == 1; ok += 1
# 4. Both free providers down -> Cloudflare.
fail = {"gemini", "groq"}; run("gemini,groq,cloudflare"); assert llm.chat_json("s", "u", "{}") == {"by": "cloudflare"}
assert [c[0] for c in calls] == ["gemini", "groq", "cloudflare"]; ok += 1
# 5. Everything down -> the last error is raised (pipeline stops the story as before).
fail = {"gemini", "groq", "cloudflare"}; run("gemini,groq,cloudflare")
try:
    llm.chat_json("s", "u", "{}"); raise SystemExit("no error raised")
except llm.QuotaExhausted as e:
    assert "cloudflare" in str(e); ok += 1
# 6. A provider without a key, or an unknown name, is skipped.
fail = set(); os.environ.pop("GROQ_API_KEY"); run("openai,groq,gemini")
assert llm.chain("text") == ["gemini"] and llm.chat_json("s", "u") == {"by": "gemini"}; os.environ["GROQ_API_KEY"] = "qk"; ok += 1
# 7. Vision: Gemini gets the frame grid inline; Groq uses its vision model with a data URL; Cloudflare on fallback.
run(vision="gemini,groq,cloudflare"); assert llm.chain("vision") == ["gemini", "groq", "cloudflare"]
img = b"\xff\xd8fakejpeg"; assert llm.vision_json("s", "u", "{}", img) == {"by": "gemini"}
assert calls[0][2]["contents"][0]["parts"][0]["inlineData"]["mimeType"] == "image/jpeg"
fail = {"gemini"}; run(vision="gemini,groq,cloudflare"); assert llm.vision_json("s", "u", "{}", img) == {"by": "groq"}
b = calls[1][2]; assert b["model"] == "qwen/qwen3.8-27b" and b["reasoning_format"] == "hidden" and "include_reasoning" not in b and b["max_completion_tokens"] <= 1000
assert b["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
fail = {"gemini", "groq"}; run(vision="gemini,groq,cloudflare"); assert llm.vision_json("s", "u", "{}", img) == {"by": "cloudflare"}
assert calls[-1][2]["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,"); ok += 1
# 8. Cloudflare neuron guard still applies on the Cloudflare leg of a chain.
fail = {"gemini"}; run("gemini,cloudflare")
q = json.load(open(os.environ["QUOTA_FILE"])); d = list(q)[0]; q[d]["cf_neurons"] = 8999; json.dump(q, open(os.environ["QUOTA_FILE"], "w"))
try:
    llm.chat_json("s", "x" * 4000, "{}"); raise SystemExit("budget guard did not stop")
except llm.QuotaExhausted as e:
    assert "neurons" in str(e); ok += 1
# 9. Groq per-minute 429 waits the time Groq names and retries; a per-day 429 falls through at once.
fail = set(); slept = []; llm.time.sleep = slept.append; seq = []; os.remove(os.environ["QUOTA_FILE"])
TPM = 'Rate limit reached for model `openai/gpt-oss-120b` on tokens per minute (TPM): Limit 8000, Used 7900, Requested 2100. Please try again in 15.2s.'
RPD = 'Rate limit reached for model `openai/gpt-oss-120b` on requests per day (RPD): Limit 1000, Used 1000. Please try again in 2m5s.'
def groq_seq(url, body=None, headers=None, method=None, raw=False):
    calls.append((who(url), url, body, headers))
    if who(url) == "groq" and seq:
        raise llm.QuotaExhausted(seq.pop(0))
    return fake_req(url, body, headers)
llm._req = groq_seq
seq = [TPM]; run("groq,cloudflare"); assert llm.chat_json("s", "u") == {"by": "groq"} and slept == [16.2]
slept.clear(); seq = [RPD]; run("groq,cloudflare"); assert llm.chat_json("s", "u") == {"by": "cloudflare"} and slept == []
slept.clear(); seq = ["Request too large for model `qwen/qwen3.8-27b` on output tokens per minute (OTPM): Limit 1000, Requested 2500."]
run("groq,cloudflare"); assert llm.chat_json("s", "u") == {"by": "cloudflare"} and slept == []
slept.clear(); seq = [TPM, TPM, TPM]; run("groq,cloudflare"); assert llm.chat_json("s", "u") == {"by": "cloudflare"} and len(slept) == 2; ok += 1
# 10. Reasoning text before the JSON is stripped.
assert llm._parse_json('<think>maybe {"a":1}</think>\n{"b":2}') == {"b": 2}; ok += 1
print(f"provider routing: {ok}/10 passed")
