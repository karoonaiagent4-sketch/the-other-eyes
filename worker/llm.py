"""Free-tier model clients. Images always use Cloudflare Workers AI (FLUX.1 schnell, one free
account, 10,000 neurons/day). Text agents and frame-grid vision review go through a provider
chain set by LLM_TEXT_PROVIDERS / LLM_VISION_PROVIDERS (comma list, tried in order, a failed or
rate-limited provider falls through to the next). Both default to "cloudflare" (Llama 4 Scout),
so adding a key alone changes nothing. Providers: cloudflare, gemini (free tier, GEMINI_MODEL),
groq (free plan, GROQ_MODEL for text, GROQ_VISION_MODEL for the frame grid); vision also accepts
gemini_video (uploads the whole mp4).
Keys come from environment variables set by GitHub Actions secrets; nothing is stored in code.
Every call is counted in state/quota.json."""
import base64, json, os, time, urllib.request, urllib.error

# gemini-2.5-flash is closed to new free projects; Flash-Lite has the larger free daily quota
# (about 500 requests/day, unofficial readings, Google publishes no number). Checked 2026-12-08.
GEMINI_MODEL = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
GROQ_MODEL = os.environ.get("GROQ_MODEL") or "openai/gpt-oss-120b"   # Groq free plan: 30 RPM, 1K RPD, 8K TPM (checked 2026-12-08)
GROQ_VISION_MODEL = os.environ.get("GROQ_VISION_MODEL") or "qwen/qwen3.8-27b"   # the only free Groq model with image input (max 3 images)
GROQ_VISION_MAX_OUT = 950   # free plan caps qwen3.8-27b at 1,000 output tokens/minute; a larger max_tokens is refused (seen 2026-12-08)
KEYS = {"cloudflare": "CF_API_TOKEN", "gemini": "GEMINI_API_KEY", "gemini_video": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}
GBASE = "https://generativelanguage.googleapis.com"
QUOTA_FILE = os.environ.get("QUOTA_FILE", "state/quota.json")


CF_TEXT_MODEL = os.environ.get("CF_TEXT_MODEL", "@cf/meta/llama-4-scout-17b-16e-instruct")
# Neurons per 1M tokens / per image, from developers.cloudflare.com/workers-ai/platform/pricing (checked 2026-12-06)
NEURON_RATES = {"@cf/meta/llama-4-scout-17b-16e-instruct": (24545, 77273),
                "@cf/meta/llama-3.1-8b-instruct-fp8-fast": (4119, 34868),
                "@cf/meta/llama-3.2-11b-vision-instruct": (4410, 61493)}
NEURONS_PER_IMAGE = 172.8         # FLUX.1 schnell, 4 steps: measured by Cloudflare analytics 2026-12-07 (9 images = 1,555.2); the price page's 57.6 under-counted 3x
DAILY_NEURONS = int(os.environ.get("CF_DAILY_NEURONS", "10000"))
RESERVE = 0.10                    # stop before the free cap so a run never hits it mid-story


class QuotaExhausted(Exception):
    pass


def chain(kind="text"):
    """Configured providers that have a key, in order. kind: text | vision."""
    raw = os.environ.get("LLM_TEXT_PROVIDERS" if kind == "text" else "LLM_VISION_PROVIDERS") or "cloudflare"
    ok = ("cloudflare", "gemini", "groq") if kind == "text" else ("cloudflare", "gemini", "groq", "gemini_video")
    return [p for p in (x.strip() for x in raw.split(",")) if p in ok and os.environ.get(KEYS[p])]


def provider():
    c = chain("text")
    return c[0] if c else None


def _first_ok(kind, calls):
    """Try each provider in the chain; on any error fall through to the next, re-raise the last."""
    c = [p for p in chain(kind) if p in calls]
    if not c:
        raise RuntimeError(f"no {kind} provider has a key (LLM_{kind.upper()}_PROVIDERS)")
    for i, p in enumerate(c):
        try:
            return calls[p]()
        except Exception as e:
            if i == len(c) - 1:
                raise
            print(f"llm: {kind} via {p} failed ({type(e).__name__}: {str(e)[:160]}), trying {c[i + 1]}")
            _count(f"fallback_{p}")


def _counted_today():
    q = json.load(open(QUOTA_FILE)) if os.path.exists(QUOTA_FILE) else {}
    return q.get(time.strftime("%Y-%m-%d", time.gmtime()), {}).get("cf_neurons", 0)


ACTUAL_TTL_S = 600   # re-read Cloudflare's own figure at most every 10 min
_actual = {"at": 0, "day": None, "neurons": None, "counted": 0}


def cf_actual_today():
    """Neurons the whole Cloudflare account used today (UTC) per its analytics, or None if it can't be read
    (token without Account Analytics Read, network error). Sees usage this run's counter can't: R&D workflows,
    other scripts on the same account. Analytics can lag a few minutes."""
    import urllib.request
    day = time.strftime("%Y-%m-%d", time.gmtime())
    q = {"query": """query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){
          aiInferenceAdaptiveGroups(limit:500,filter:{datetime_geq:$s,datetime_leq:$e}){sum{totalNeurons} dimensions{datetimeHour}}}}}""",
         "variables": {"a": os.environ["CF_ACCOUNT_ID"], "s": day + "T00:00:00Z", "e": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}
    try:
        req = urllib.request.Request("https://api.cloudflare.com/client/v4/graphql", data=json.dumps(q).encode(),
                                     headers={"Authorization": "Bearer " + os.environ["CF_API_TOKEN"], "Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(req, timeout=30))
        rows = r["data"]["viewer"]["accounts"][0]["aiInferenceAdaptiveGroups"]
        return round(sum(x["sum"]["totalNeurons"] for x in rows), 1)
    except Exception as e:
        print(f"llm: Cloudflare analytics not readable ({type(e).__name__}: {str(e)[:120]}), using the local counter only")
        return None


def neurons_today():
    """The higher of this repo's own counter and Cloudflare's figure for the account (plus what we counted since reading it)."""
    counted = _counted_today()
    if not (os.environ.get("CF_ACCOUNT_ID") and os.environ.get("CF_API_TOKEN")):
        return counted
    day = time.strftime("%Y-%m-%d", time.gmtime())
    if _actual["day"] != day or time.time() - _actual["at"] > ACTUAL_TTL_S:
        _actual.update(at=time.time(), day=day, neurons=cf_actual_today(), counted=counted)
    if _actual["neurons"] is None:
        return counted
    return max(counted, _actual["neurons"] + counted - _actual["counted"])


def _budget(need):
    if neurons_today() + need > DAILY_NEURONS * (1 - RESERVE):
        raise QuotaExhausted(f"Cloudflare neurons today {neurons_today():.0f}+{need:.0f} would pass {DAILY_NEURONS*(1-RESERVE):.0f}")


def _count(kind, n=1):
    q = json.load(open(QUOTA_FILE)) if os.path.exists(QUOTA_FILE) else {}
    day = time.strftime("%Y-%m-%d", time.gmtime())
    d = q.setdefault(day, {})
    d[kind] = d.get(kind, 0) + n
    os.makedirs(os.path.dirname(QUOTA_FILE), exist_ok=True)
    json.dump(q, open(QUOTA_FILE, "w"), indent=2)


def _req(url, body=None, headers=None, method=None, raw=False):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    r = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"), headers={"Content-Type": "application/json", **(headers or {})})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(r, timeout=300) as resp:
                b = resp.read()
                return (b, resp.headers) if raw else json.loads(b)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise QuotaExhausted(e.read()[:600].decode('utf-8', 'replace'))
            if e.code >= 500 and attempt < 2:
                time.sleep(5 * (attempt + 1)); continue
            raise RuntimeError(f"HTTP {e.code} from {url.split('?')[0][-80:]}: {e.read()[:400].decode('utf-8', 'replace')}") from None


def _parse_json(txt):
    txt = txt.strip()
    if "</think>" in txt:
        txt = txt.rsplit("</think>", 1)[1].strip()
    if txt.startswith("```"):
        txt = txt.split("\n", 1)[1].rsplit("```", 1)[0]
    a, b = txt.find("{"), txt.rfind("}")
    return json.loads(txt[a:b + 1])


def cf_chat_json(system, user, schema_hint=None, images=None, model=None, max_tokens=2500):
    """Workers AI chat. images: list of JPEG/PNG bytes, sent as data URLs (OpenAI-style content parts)."""
    acct, tok = os.environ["CF_ACCOUNT_ID"], os.environ["CF_API_TOKEN"]
    model = model or CF_TEXT_MODEL
    rin, rout = NEURON_RATES.get(model, (32000, 80000))
    _budget((len(system) + len(user)) / 3.5 * rin / 1e6 + max_tokens * rout / 1e6 + 2500 * len(images or []) * rin / 1e6)
    text = user + (("\n\nReturn ONLY valid JSON of this shape: " + schema_hint) if schema_hint else "")
    content = text if not images else [{"type": "text", "text": text}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b).decode()}} for b in images]
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
            "max_tokens": max_tokens, "temperature": 0.7}
    out = _req(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}", body, {"Authorization": f"Bearer {tok}"})
    r = out["result"]
    u = r.get("usage") or {}
    _count("cf_neurons", round(u.get("prompt_tokens", 0) * rin / 1e6 + u.get("completion_tokens", 0) * rout / 1e6, 1))
    _count("cf_llm_requests")
    resp = r.get("response")
    return resp if isinstance(resp, dict) else _parse_json(resp)


def groq_json(system, user, schema_hint=None, max_tokens=4000, images=None, model=None):
    """Groq OpenAI-compatible chat in JSON mode. A named User-Agent is sent because Groq's edge
    rejects the default Python-urllib one. The free plan allows only 8K tokens per minute, so a
    per-minute 429 waits (Groq says how long) and retries twice; a per-day 429 raises at once."""
    import re
    model = model or (GROQ_VISION_MODEL if images else GROQ_MODEL)
    text = user + "\n\nReturn ONLY valid JSON" + ((" of this shape: " + schema_hint) if schema_hint else ".")
    content = text if not images else [{"type": "text", "text": text}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b).decode()}} for b in images]
    body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
            "max_completion_tokens": max_tokens, "temperature": 0.7, "response_format": {"type": "json_object"}}
    # JSON mode needs reasoning kept out of the content: gpt-oss uses include_reasoning, other models reasoning_format.
    body.update({"include_reasoning": False} if "gpt-oss" in model else {"reasoning_format": "hidden"})
    for attempt in range(3):
        try:
            out = _req("https://api.groq.com/openai/v1/chat/completions", body,
                       {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}", "User-Agent": "the-other-eyes/1.0"})
            break
        except QuotaExhausted as e:
            msg = str(e)
            if attempt == 2 or "per day" in msg or "(RPD)" in msg or "(TPD)" in msg or "too large" in msg:
                raise
            m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", msg)
            wait = (int(m.group(1) or 0) * 60 + float(m.group(2)) + 1) if m else 30
            if wait > 90:
                raise
            print(f"llm: groq per-minute limit, waiting {wait:.0f} s"); time.sleep(wait)
    _count("groq_requests")
    u = out.get("usage") or {}
    _count("groq_tokens", u.get("total_tokens", 0))
    return _parse_json(out["choices"][0]["message"]["content"])


def chat_json(system, user, schema_hint=None):
    return _first_ok("text", {"cloudflare": lambda: cf_chat_json(system, user, schema_hint),
                              "gemini": lambda: gemini_json(system, user, schema_hint),
                              "groq": lambda: groq_json(system, user, schema_hint)})


def vision_json(system, user, schema_hint, image, max_tokens=2500):
    """One still image (JPEG bytes) + prompt -> JSON, through the vision chain."""
    part = [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(image).decode()}}]
    return _first_ok("vision", {"cloudflare": lambda: cf_chat_json(system, user, schema_hint, images=[image], max_tokens=max_tokens),
                                "gemini": lambda: gemini_json(system, user, schema_hint, parts=part),
                                "groq": lambda: groq_json(system, user, schema_hint, max_tokens=min(max_tokens, GROQ_VISION_MAX_OUT), images=[image])})


def frame_grid(path, aspect, every_s=2.5, cols=None):
    """One JPEG contact sheet with a burned-in timecode per tile, so a still-image model can
    check framing, continuity, AI artefacts and readability across the whole cut."""
    import subprocess, tempfile
    cols = cols or (8 if aspect == "9x16" else 5)
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).decode())
    n = int(dur // every_s) + 1; rows = -(-n // cols)
    w = 1400 // cols
    out = tempfile.mktemp(suffix=".jpg")
    vf = (f"fps=1/{every_s},scale={w}:-2,drawtext=text='%{{pts\\:hms}}':x=4:y=4:fontsize={max(12, w // 12)}:"
          f"fontcolor=yellow:box=1:boxcolor=black@0.6,tile={cols}x{rows}")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vf", vf, "-frames:v", "1", "-q:v", "4", out], check=True)
    b = open(out, "rb").read(); os.remove(out)
    return b, every_s


def gemini_json(system, user, schema_hint=None, parts=None):
    key = os.environ["GEMINI_API_KEY"]
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": (parts or []) + [{"text": user + (("\n\nReturn JSON: " + schema_hint) if schema_hint else "")}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.8}}
    out = _req(f"{GBASE}/v1beta/models/{GEMINI_MODEL}:generateContent", body, {"x-goog-api-key": key})
    _count("gemini_requests")
    txt = "".join(p.get("text", "") for p in out["candidates"][0]["content"]["parts"] if not p.get("thought"))
    return _parse_json(txt)


def gemini_upload(path, mime="video/mp4"):
    key = os.environ["GEMINI_API_KEY"]; size = os.path.getsize(path)
    _, h = _req(f"{GBASE}/upload/v1beta/files", {"file": {"display_name": os.path.basename(path)}},
                {"x-goog-api-key": key, "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
                 "X-Goog-Upload-Header-Content-Length": str(size), "X-Goog-Upload-Header-Content-Type": mime}, raw=True)
    up = h["X-Goog-Upload-URL"]
    b, _ = _req(up, open(path, "rb").read(), {"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize", "Content-Type": mime}, raw=True)
    f = json.loads(b)["file"]
    while f.get("state") == "PROCESSING":
        time.sleep(5); f = _req(f"{GBASE}/v1beta/{f['name']}", headers={"x-goog-api-key": key})
    return f


def review_video(path, aspect, story):
    if chain("vision")[:1] == ["gemini_video"]:
        try:
            return review_video_gemini(path, aspect, story)
        except Exception as e:
            if len(chain("vision")) == 1:
                raise
            print(f"llm: vision via gemini_video failed ({type(e).__name__}: {str(e)[:160]}), using frame grid")
            _count("fallback_gemini_video")
    return review_frames(path, aspect, story)


def review_frames(path, aspect, story):
    prompts = json.load(open(os.path.join(os.path.dirname(__file__), "..", "agents", "prompts.json")))
    grid, step = frame_grid(path, aspect)
    user = (f"File: {os.path.basename(path)} ({aspect}). The image is a contact sheet: one frame every {step} s, left to right, "
            f"top to bottom, timecode in yellow on each tile. Story: {story['title']}. Central question: {story['central_question']} "
            f"Answer: {story['answer']}. Shot list: {json.dumps([{k: s.get(k) for k in ('id', 'duration', 'action')} for s in story['shots']])}. "
            "Sound and motion smoothness are checked by other tools; you check what a still frame shows: is each beat readable "
            "with sound off, are the protagonist and key objects visible and large enough on a phone, continuity of shape, colour, "
            "size and light between shots, AI artefacts (wrong anatomy, warped objects, melted text), and text overlapping key action.")
    out = vision_json(prompts["_shared"] + "\n\n" + prompts["post_production_review"]["system"], user,
                      '{"issues":[{"timecode":"mm:ss","problem":"","viewer_impact":"","fix":"","owner":"Visual Design|Editing & Sound|Story Director","severity":"REVISE|NOTE"}],"muted_comprehension":"yes|partial|no"}',
                      grid)
    _count("frame_reviews")
    issues = out.get("issues", [])
    if out.get("muted_comprehension") == "no":
        issues.append({"timecode": "all", "problem": "Story not followable muted", "viewer_impact": "Loses feed viewers who scroll muted", "fix": "Show every beat visually", "owner": "Story Director", "severity": "REVISE"})
    return issues


def review_video_gemini(path, aspect, story):
    prompts = json.load(open(os.path.join(os.path.dirname(__file__), "..", "agents", "prompts.json")))
    f = gemini_upload(path)
    user = (f"File: {os.path.basename(path)} ({aspect}). Story: {story['title']} — central question: {story['central_question']} "
            f"Answer: {story['answer']}. Shot list: {json.dumps([{k: s.get(k) for k in ('id', 'duration', 'action')} for s in story['shots']])}. "
            "Review this rendered file. Pass 1 with sound, pass 2 problem shots, pass 3 imagine muted.")
    out = gemini_json(prompts["_shared"] + "\n\n" + prompts["post_production_review"]["system"], user,
                      '{"issues":[{"timecode":"mm:ss.ss","problem":"","viewer_impact":"","fix":"","owner":"Visual Design|Editing & Sound|Story Director","severity":"REVISE|NOTE"}],"muted_comprehension":"yes|partial|no"}',
                      parts=[{"fileData": {"mimeType": "video/mp4", "fileUri": f["uri"]}}])
    _count("gemini_video_reviews")
    issues = out.get("issues", [])
    if out.get("muted_comprehension") == "no":
        issues.append({"timecode": "all", "problem": "Story not followable muted", "viewer_impact": "Loses feed viewers who scroll muted", "fix": "Show every beat visually", "owner": "Story Director", "severity": "REVISE"})
    return issues


def cf_image(prompt, out_path, seed=None, model=None):
    acct, tok = os.environ["CF_ACCOUNT_ID"], os.environ["CF_API_TOKEN"]
    _budget(NEURONS_PER_IMAGE)
    model = model or os.environ.get("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
    body = {"prompt": prompt, "steps": 4}   # FLUX.1 schnell on Workers AI rejects a "seed" field (error 5006, seen 2026-12-07)
    out = _req(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}", body, {"Authorization": f"Bearer {tok}"})
    _count("cf_images"); _count("cf_neurons", NEURONS_PER_IMAGE)
    open(out_path, "wb").write(base64.b64decode(out["result"]["image"]))
    return {"model": model, "licence": "Apache-2.0 (FLUX.1 [schnell])" if "schnell" in model else "see model card", "prompt": prompt, "seed": None}
