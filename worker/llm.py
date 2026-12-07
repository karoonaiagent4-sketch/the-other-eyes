"""Free-tier model clients. Default provider is Cloudflare Workers AI only (one free
account, 10,000 neurons/day): Llama 4 Scout for every agent and for frame-grid vision
review, FLUX.1 schnell for images. If GEMINI_API_KEY is ever added, text and full-video
review switch to Gemini automatically. Keys come from environment variables set by GitHub
Actions secrets; nothing is stored in code. Every call is counted in state/quota.json."""
import base64, json, os, time, urllib.request, urllib.error

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
GBASE = "https://generativelanguage.googleapis.com"
QUOTA_FILE = os.environ.get("QUOTA_FILE", "state/quota.json")


CF_TEXT_MODEL = os.environ.get("CF_TEXT_MODEL", "@cf/meta/llama-4-scout-17b-16e-instruct")
# Neurons per 1M tokens / per image, from developers.cloudflare.com/workers-ai/platform/pricing (checked 2026-12-06)
NEURON_RATES = {"@cf/meta/llama-4-scout-17b-16e-instruct": (24545, 77273),
                "@cf/meta/llama-3.1-8b-instruct-fp8-fast": (4119, 34868),
                "@cf/meta/llama-3.2-11b-vision-instruct": (4410, 61493)}
NEURONS_PER_IMAGE = 57.6          # FLUX.1 schnell 1024x1024, 4 steps
DAILY_NEURONS = int(os.environ.get("CF_DAILY_NEURONS", "10000"))
RESERVE = 0.10                    # stop before the free cap so a run never hits it mid-story


class QuotaExhausted(Exception):
    pass


def provider():
    return "gemini" if os.environ.get("GEMINI_API_KEY") else ("cloudflare" if os.environ.get("CF_API_TOKEN") else None)


def neurons_today():
    q = json.load(open(QUOTA_FILE)) if os.path.exists(QUOTA_FILE) else {}
    return q.get(time.strftime("%Y-%m-%d", time.gmtime()), {}).get("cf_neurons", 0)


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
                raise QuotaExhausted(e.read()[:300])
            if e.code >= 500 and attempt < 2:
                time.sleep(5 * (attempt + 1)); continue
            raise


def _parse_json(txt):
    txt = txt.strip()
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


def chat_json(system, user, schema_hint=None):
    if provider() == "gemini":
        return gemini_json(system, user, schema_hint)
    return cf_chat_json(system, user, schema_hint)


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
    txt = out["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(txt)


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
    if provider() == "gemini":
        return review_video_gemini(path, aspect, story)
    return review_frames_cf(path, aspect, story)


def review_frames_cf(path, aspect, story):
    prompts = json.load(open(os.path.join(os.path.dirname(__file__), "..", "agents", "prompts.json")))
    grid, step = frame_grid(path, aspect)
    user = (f"File: {os.path.basename(path)} ({aspect}). The image is a contact sheet: one frame every {step} s, left to right, "
            f"top to bottom, timecode in yellow on each tile. Story: {story['title']}. Central question: {story['central_question']} "
            f"Answer: {story['answer']}. Shot list: {json.dumps([{k: s.get(k) for k in ('id', 'duration', 'action')} for s in story['shots']])}. "
            "Sound and motion smoothness are checked by other tools; you check what a still frame shows: is each beat readable "
            "with sound off, are the protagonist and key objects visible and large enough on a phone, continuity of shape, colour, "
            "size and light between shots, AI artefacts (wrong anatomy, warped objects, melted text), and text overlapping key action.")
    out = cf_chat_json(prompts["_shared"] + "\n\n" + prompts["post_production_review"]["system"], user,
                       '{"issues":[{"timecode":"mm:ss","problem":"","viewer_impact":"","fix":"","owner":"Visual Design|Editing & Sound|Story Director","severity":"REVISE|NOTE"}],"muted_comprehension":"yes|partial|no"}',
                       images=[grid])
    _count("cf_frame_reviews")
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
    body = {"prompt": prompt, "steps": 4}
    # FLUX.1 [schnell] on Workers AI rejects a seed (error 5006 "Additional properties '/seed' not allowed"),
    # so only send it to models whose schema has one. The returned seed is None when it was not applied.
    if seed is not None and "flux-1-schnell" not in model:
        body["seed"] = seed
    else:
        seed = None
    out = _req(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}", body, {"Authorization": f"Bearer {tok}"})
    _count("cf_images"); _count("cf_neurons", NEURONS_PER_IMAGE)
    open(out_path, "wb").write(base64.b64decode(out["result"]["image"]))
    return {"model": model, "licence": "Apache-2.0 (FLUX.1 [schnell])" if "schnell" in model else "see model card", "prompt": prompt, "seed": seed}
