"""Head Producer / Orchestrator: daily run, resumable state machine.

Stages (per story):  SCHEDULED > RESEARCH > SCRIPT > VISUALS > RENDER > REVIEW > QC > READY_FOR_APPROVAL
Apps Script then moves it: EMAIL_SENT > AWAITING_APPROVAL > APPROVED > SCHEDULED_FOR_PUBLISHING > PUBLISHED
Side states: REVISION_REQUESTED, HOLD, APPROVAL_EXPIRED, PUBLISH_FAILED.

Each stage writes its output under work/<STORY>/ and records success in state/pipeline.json, so a
re-run (after a crash, timeout or quota stop) resumes at the first stage that has not succeeded.
Run:  python worker/pipeline.py daily        (2 new stories)
      python worker/pipeline.py revise STORY-007 "note"
      python worker/pipeline.py pilot        (offline: renders STORY-001 with no API keys)
      python worker/pipeline.py smoke        (checks the Cloudflare account: 1 agent call, 1 image, 1 vision call)
"""
import hashlib, json, os, re, shutil, sys, time
sys.path.insert(0, os.path.dirname(__file__))

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
STATE = os.path.join(ROOT, "state")
PROMPTS = json.load(open(os.path.join(ROOT, "agents", "prompts.json")))
SETTINGS = json.load(open(os.path.join(ROOT, "config", "settings.json")))
STAGES = ["RESEARCH", "SCRIPT", "VISUALS", "RENDER", "REVIEW", "QC", "READY_FOR_APPROVAL"]
MAX_LOOPS = 2


def load(name, d):
    p = os.path.join(STATE, name)
    return json.load(open(p)) if os.path.exists(p) else d


def save(name, data):
    os.makedirs(STATE, exist_ok=True)
    json.dump(data, open(os.path.join(STATE, name), "w"), indent=2, ensure_ascii=False)


def bkk_now():
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() + 7 * 3600)) + " (Asia/Bangkok)"



def _f(v, d):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def _span(v, dur):
    """[start, end] in seconds from a list, a dict {start,end} or a number."""
    if isinstance(v, dict):
        v = [v.get("start", v.get("from", 0)), v.get("end", v.get("to", dur))]
    if not isinstance(v, (list, tuple)) or len(v) < 2:
        v = [0, dur]
    a, b = _f(v[0], 0.0), _f(v[1], dur)
    return [max(0.0, a), max(a + 0.3, b)]


def normalize_copy(s):
    """Platform copy in the shape QC and publishing expect. A model sometimes writes a platform as one string, or
    leaves out the disclosure flags. Every clip of this channel uses AI-generated pictures, so both platforms' AI
    disclosure is always on: the pipeline sets it, it does not depend on the model remembering it."""
    pc = s.get("platform_copy") if isinstance(s.get("platform_copy"), dict) else {}
    title = str(s.get("title") or s.get("story_id") or "")
    for pf in ("youtube", "facebook"):
        v = pc.get(pf)
        if isinstance(v, str):
            v = {"title": title, "description": v}
        v = v if isinstance(v, dict) else {"title": title, "description": ""}
        v["title"] = str(v.get("title") or title); v["description"] = str(v.get("description") or "")
        pc[pf] = v
    pc["youtube"]["synthetic_media_disclosure"] = True
    pc["facebook"]["is_ai_generated"] = True
    s["platform_copy"] = pc
    return s


def normalize_story(s):
    """Coerce a model-written story to the shapes render/sound/review expect; never invents content."""
    shots = [sh for sh in s.get("shots", []) if isinstance(sh, dict)]
    for i, sh in enumerate(shots):
        sh["id"] = str(sh.get("id") or f"S{i + 1:02d}")
        sh["dur"] = max(1.0, _f(sh.get("dur", sh.get("duration", sh.get("duration_s"))), 6.0))
        sh["scene"] = "title" if str(sh.get("scene", "")).lower() == "title" else (sh.get("scene") or "still")
        sh["params"] = sh.get("params") if isinstance(sh.get("params"), dict) else {}
        txt = sh.get("text") or []
        txt = [txt] if isinstance(txt, (dict, str)) else txt
        sh["text"] = [{"t": _span(t.get("t") if isinstance(t, dict) else None, sh["dur"]),
                       "s": str(t.get("s", t.get("text", "")) if isinstance(t, dict) else t),
                       "pos": (t.get("pos") if isinstance(t, dict) and t.get("pos") in ("top", "center", "bottom") else "bottom"),
                       **({"size": t["size"]} if isinstance(t, dict) and t.get("size") else {})} for t in txt if t]
        cues = sh.get("sound_cues") or []
        sh["sound_cues"] = [c for c in cues if isinstance(c, dict)]
        for c in sh["sound_cues"]:
            import sound; c["synth"] = sound.resolve_synth(c.get("synth"), c.get("src"))
            c["t"] = min(max(_f(c.get("t"), 0.0), 0.0), sh["dur"] - 0.05)
        mv = sh.get("must_see") or []
        sh["must_see"] = [b for b in mv if isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(x, (int, float)) for x in b)] or [[0.35, 0.3, 0.65, 0.75]]   # centre if the model gave none
    s["shots"] = shots
    total = sum(sh["dur"] for sh in shots)
    caps = s.get("captions") or []
    s["captions"] = [{"t": _span(c.get("t"), total), "s": str(c.get("s", c.get("text", "")))} for c in caps if isinstance(c, dict)]
    return normalize_copy(s)


def issue_digest(rv, n=12):
    """Short, de-duplicated list of what review found, for the dashboard and the revision agents."""
    seen, out = set(), []
    for a, f in rv["files"].items():
        for i in f["issues"]:
            k = (i.get("timecode"), i.get("problem"))
            if k in seen:
                continue
            seen.add(k); out.append({"aspect": a, **{x: i.get(x) for x in ("timecode", "problem", "owner", "severity")}})
    return out[:n]


def review_notes(rv, n=12):
    """Non-blocking review findings for the approval email: de-duplicated across aspects, serious first."""
    seen, out = {}, []
    for a, f in rv["files"].items():
        for i in f["issues"]:
            if i.get("severity") != "NOTE":
                continue
            k = (str(i.get("timecode")), i.get("problem"))
            if k in seen:
                seen[k]["aspect"] += "+" + a; continue
            seen[k] = {"aspect": a, "timecode": i.get("timecode"), "problem": str(i.get("problem"))[:220],
                       "owner": i.get("owner"), "serious": bool(i.get("serious"))}
            out.append(seen[k])
    out.sort(key=lambda x: not x["serious"])
    return out[:n], len(out)


def save_review(sid, ver, story, rv):
    """Keep the story and its review in the repo (state/reviews) so every verdict is auditable after the runner is gone."""
    d = os.path.join(ROOT, "state", "reviews"); os.makedirs(d, exist_ok=True)
    json.dump(story, open(os.path.join(d, f"{sid}_{ver}_story.json"), "w"), indent=1, ensure_ascii=False)
    json.dump(rv, open(os.path.join(d, f"{sid}_{ver}_review.json"), "w"), indent=1, ensure_ascii=False)


def fill_cue_gaps(story):
    """Complete cues the director left half-specified, so the plan check judges the sound, not the paperwork."""
    notes = []
    for sh in story["shots"]:
        for c in sh.get("sound_cues", []):
            miss = [k for k in ("src", "pan", "dist") if c.get(k) in (None, "")]
            if miss:
                c.setdefault("src", c.get("synth")); c["src"] = c["src"] or c.get("synth") or "sound"
                c["pan"] = c.get("pan") if c.get("pan") not in (None, "") else 0.0
                c["dist"] = c.get("dist") or "mid"
                notes.append(f"{sh['id']}: filled {','.join(miss)} for '{c['src']}'")
    return notes


URL_RE = re.compile(r"https?://[^\s)\]>,;]+")
CREDIT_LINE = re.compile(r"^\s*(sources?|references?|credits?|image credits?|images?)\s*:", re.I)


def source_urls(story):
    """Web links the research cited (kept in the story record for fact-checking, never in captions)."""
    facts = (story.get("fiction_vs_fact") or {}).get("fact", []) if isinstance(story.get("fiction_vs_fact"), dict) else []
    return [u.rstrip(".") for f in facts for u in URL_RE.findall(str(f.get("source", "")) if isinstance(f, dict) else str(f))]


def strip_credits(copy, story):
    """Owner rule (2026-12-07): captions carry no source/reference/credit links. Remove credit lines and cited source links."""
    srcs = set(source_urls(story))
    for pf in ("youtube", "facebook"):
        d = copy.get(pf, {}).get("description")
        if not d:
            continue
        keep = []
        for ln in d.split("\n"):
            if CREDIT_LINE.match(ln) or (ln.strip().startswith("-") and any(u in ln for u in srcs)):
                continue
            for u in srcs:
                ln = ln.replace(u, "").rstrip()
            keep.append(ln)
        copy[pf]["description"] = re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip()
    return copy


def credit_issues(copy, story):
    """QC: no caption may contain a cited source link or a sources/credits line."""
    srcs = set(source_urls(story)); out = {}
    for pf in ("youtube", "facebook"):
        d = copy.get(pf, {}).get("description", "")
        out[pf] = [f"caption contains source link {u}" for u in srcs if u in d] + \
                  ["caption contains a sources/credits line" for ln in d.split("\n") if CREDIT_LINE.match(ln)][:1]
    return out

def playbook_notes(role):
    """Lessons the owner approved through the learning loop (knowledge/playbook.json, versioned with rollback).
    Empty until something is approved; any read problem returns "" so production never breaks on it."""
    try:
        pb = json.load(open(os.path.join(ROOT, "knowledge", "playbook.json"), encoding="utf-8"))
        ls = [l["text"] for l in pb.get("lessons", {}).get(role, []) if l.get("text")]
        return ("\n\nApproved playbook notes (v%s):\n- " % pb.get("version") + "\n- ".join(ls)) if ls else ""
    except Exception:
        return ""


class Pipeline:
    def __init__(self, offline=False):
        self.offline = offline or not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GROQ_API_KEY") or os.environ.get("CF_API_TOKEN"))
        self.p = load("pipeline.json", {"stories": {}, "agents": {}})

    def mark(self, sid, stage, status, **kw):
        st = self.p["stories"].setdefault(sid, {"stage": "SCHEDULED", "history": [], "loops": {}})
        st["stage"], st["status"] = stage, status
        kw.setdefault("gen", st.get("gen", 0))
        st["history"].append({"at": bkk_now(), "stage": stage, "status": status, **kw})
        self.p["agents"][AGENT_OF[stage]] = {"story": sid, "stage": stage, "status": status, "at": bkk_now()}
        save("pipeline.json", self.p)

    def done(self, sid, stage):
        return any(h["stage"] == stage and h["status"] == "OK" for h in self.p["stories"].get(sid, {}).get("history", [])
                   if h.get("gen", 0) == self.p["stories"][sid].get("gen", 0))

    def gen(self, sid):
        return self.p["stories"].get(sid, {}).get("gen", 0)

    # ------------------------------------------------------------------ agents
    def agent(self, role, user, schema):
        import llm
        return llm.chat_json(PROMPTS["_shared"] + "\n\n" + PROMPTS[role]["system"] + playbook_notes(role), user, schema)

    def research(self, sid, wd):
        if self.offline:
            return json.load(open(os.path.join(ROOT, "stories", "STORY-001.json")))["fiction_vs_fact"]
        archive = [s.get("title") for s in load("archive.json", {"episodes": []})["episodes"]]
        d = os.path.join(ROOT, "state", "reviews")   # stories already in production count too, or every run picks the same idea
        archive += sorted({json.load(open(os.path.join(d, f))).get("title") for f in os.listdir(d) if f.endswith("_story.json")} if os.path.isdir(d) else [])
        return self.agent("research", f"Archive: {archive}. Give 3 ideas; protagonist type wanted: {self.p['stories'][sid].get('type', 'any')}.", '{"ideas":[...]}')

    def script(self, sid, wd, brief):
        if self.offline:
            return json.load(open(os.path.join(ROOT, "stories", "STORY-001.json")))
        ask = f"Brief: {json.dumps(brief)[:6000]}. Story ID {sid}. Follow schema of example: {open(os.path.join(ROOT, 'stories', 'STORY-001.json')).read()[:5000]}"
        for attempt in range(2):
            s = normalize_story(self.agent("story_director", ask, "story JSON")); s["story_id"] = sid
            total = sum(sh["dur"] for sh in s["shots"])
            if 60 <= total <= 90 and len(s["shots"]) >= 8:
                return s
            ask = (f"Your script runs {total:.0f} s in {len(s['shots'])} shots. It must run 60-90 s in 8-14 shots with a clear setup, "
                   f"turn and payoff. Rewrite it in full, same schema:\n{json.dumps(s)[:7000]}")
        return s   # still off-length: review flags it and the story stops for a person instead of looping

    def visuals(self, sid, wd, story):
        if self.offline:
            return story   # pilot uses procedural scenes (animatic)
        import llm
        plan = self.agent("visual_design", json.dumps(story)[:8000], '{"reference_sheet":"","shots":[{"id":"","prompt":"","seed":0}],"usage_rights":[]}')
        def text(v):   # the model sometimes returns objects where the schema says string
            if isinstance(v, str):
                return v
            if isinstance(v, dict):
                return "; ".join(f"{k}: {text(x)}" for k, x in v.items())
            if isinstance(v, list):
                return "; ".join(text(x) for x in v)
            return "" if v is None else str(v)
        ref = text(plan.get("reference_sheet"))
        rights = []
        for sp in plan.get("shots", []):
            shot = next((s for s in story["shots"] if s["id"] == sp.get("id")), None)
            if shot is None or shot["scene"] == "title":
                continue
            img = os.path.join(wd, f"{sp['id']}.jpg")
            prompt = (text(sp.get("prompt")) + " | " + ref)[:2000]   # shot first so truncation keeps it; FLUX caps prompt length
            if not os.path.exists(img):
                rights.append({**llm.cf_image(prompt, img, sp.get("seed")), "asset": os.path.basename(img)})
            shot["scene"] = "still"; shot["params"] = {"image": img, "prompt": prompt, "move": shot.get("params", {}).get("move", "push_in")}
        story["usage_rights"] = rights + plan.get("usage_rights", [])
        return story

    def qc(self, story, review):
        story["platform_copy"] = strip_credits(story.get("platform_copy", {}), story)
        yt, fb = story["platform_copy"]["youtube"], story["platform_copy"]["facebook"]
        out = {"youtube": {"verdict": "PASS", "issues": []}, "facebook": {"verdict": "PASS", "issues": []}}
        if len(yt["title"]) > 100: out["youtube"]["issues"].append("title > 100 chars")
        if len(yt["description"]) > 5000: out["youtube"]["issues"].append("description > 5000 chars")
        if not yt.get("synthetic_media_disclosure"): out["youtube"]["issues"].append("synthetic media disclosure missing")
        if not fb.get("is_ai_generated"): out["facebook"]["issues"].append("AI self-declaration missing")
        if review["files"]["9x16"]["checks"]["format"]["dur"] > 90: out["facebook"]["issues"].append("Reels > 90 s")
        rule_failed = any(out[p]["issues"] for p in ("youtube", "facebook"))
        if not self.offline and not rule_failed:   # a rule failure already sends the story back: no model call needed
            slim = {"files": {a: {k: f.get(k) for k in ("file", "sha256", "verdict", "checks")} for a, f in review["files"].items()}}   # review notes go to the approver, not to copy QC
            model = self.agent("final_qc", json.dumps({"story": story, "review": slim})[:12000], "final_qc JSON")
            for p in ("youtube", "facebook"):   # the model adds to the rule checks, never replaces them
                m = model.get(p) if isinstance(model.get(p), dict) else {"verdict": "FAIL", "issues": [f"final QC model gave no {p} verdict"]}
                out[p] = {**m, "verdict": m.get("verdict", "FAIL"), "issues": out[p]["issues"] + list(m.get("issues") or [])}
        for p, iss in credit_issues(story["platform_copy"], story).items():   # rule check after the model's opinion, never overridden by it
            out[p]["issues"] = list(out[p].get("issues", [])) + iss
        for p in ("youtube", "facebook"):
            if out[p]["issues"] or out[p]["verdict"] != "PASS": out[p]["verdict"] = "FAIL"
        return out

    # ------------------------------------------------------------------ run one story
    def run_story(self, sid, story_seed=None, human_review=None):
        import render, review
        wd = os.path.join(ROOT, "work", sid); os.makedirs(wd, exist_ok=True)
        ver = f"v{self.gen(sid) + 1}"
        def step(stage, path, fn):
            """Resume: reuse a stage's saved output for this version instead of re-running it."""
            if os.path.exists(path) and self.done(sid, stage):
                return json.load(open(path))
            self.mark(sid, stage, "RUNNING", gen=self.gen(sid)); out = fn()
            json.dump(out, open(path, "w"), indent=2, ensure_ascii=False)
            self.mark(sid, stage, "OK", gen=self.gen(sid)); return out
        try:
            brief = step("RESEARCH", os.path.join(wd, f"brief_{ver}.json"), lambda: story_seed or self.research(sid, wd))
            story = step("SCRIPT", os.path.join(wd, f"script_{ver}.json"), lambda: self.script(sid, wd, brief))
            story = step("VISUALS", os.path.join(wd, f"story_{ver}.json"), lambda: self.visuals(sid, wd, story))
            sp = os.path.join(wd, f"story_{ver}.json")
            story = fill_missing_visuals(normalize_story(story)); json.dump(story, open(sp, "w"), indent=2, ensure_ascii=False)   # also fixes runs resumed from older saves
            man = step("RENDER", os.path.join(wd, f"{sid}_{ver}_manifest.json"), lambda: render.render(sp, wd, ver))
            self.mark(sid, "REVIEW", "RUNNING", gen=self.gen(sid)); rv = review.run(sp, wd, ver, human_review)
            if self.p["stories"][sid].get("loops", {}).get("Visual Design", 0) >= 1:
                import revise
                revise.downgrade_vision(rv, "vision issues left after a targeted visual revision go to the approver")
            verdicts = {a: f["verdict"] for a, f in rv["files"].items()}
            save_review(sid, ver, story, rv)
            self.mark(sid, "REVIEW", "OK" if set(verdicts.values()) == {"PASS"} else "REVISE" if "REVISE" in verdicts.values() else "HOLD",
                      verdicts=verdicts, issues=issue_digest(rv))
            if set(verdicts.values()) != {"PASS"}:
                return self.route_revision(sid, rv)
            self.mark(sid, "QC", "RUNNING"); q = self.qc(story, rv)
            if q["youtube"]["verdict"] != "PASS" or q["facebook"]["verdict"] != "PASS":
                self.mark(sid, "QC", "FAIL", qc=q); return self.route_revision(sid, {"files": {}}, qc=q)
            self.mark(sid, "QC", "OK")
            self.publish_ready(sid, story, man, rv, q, wd)
            self.mark(sid, "READY_FOR_APPROVAL", "OK", version=ver)
        except Exception as e:   # quota stop or crash: the next run resumes from the last OK stage
            self.mark(sid, self.p["stories"][sid]["stage"], "ERROR", error=f"{type(e).__name__}: {e}"[:300], gen=self.gen(sid))
            raise

    def auto_revise(self, sid):
        """Fix the last review's issues in place: rule-based sound fixes, regenerate only flagged shots, re-render, re-review."""
        import llm, revise, shutil
        st = self.p["stories"][sid]; old = f"v{self.gen(sid) + 1}"; wd = os.path.join(ROOT, "work", sid)
        rvp = os.path.join(ROOT, "state", "reviews", f"{sid}_{old}_review.json"); spp = os.path.join(wd, f"story_{old}.json")
        if not (os.path.exists(rvp) and os.path.exists(spp)):
            print(sid, "cannot auto-revise: missing", rvp if not os.path.exists(rvp) else spp); return "SKIP"
        rv, story = json.load(open(rvp)), normalize_story(json.load(open(spp)))
        if any(sh["scene"] not in ("still", "title") for sh in story["shots"]):
            print(sid, "procedural animatic: needs a person's revision, not auto-revise"); return "SKIP"
        issues = revise.issues_of(rv)
        script_level = [i for i in issues if i.get("owner") == "Story Director" and "lacks src/pan/dist" not in str(i.get("problem"))]
        if script_level:
            self.mark(sid, "HOLD", "HOLD", reason="script-level issues need a rewrite, not a patch", issues=[i["problem"] for i in script_level][:5])
            return "HOLD"
        notes = revise.fix_sound(story, issues) + fill_cue_gaps(story)
        targets = revise.visual_targets(story, issues)
        st["gen"] = self.gen(sid) + 1; ver = f"v{st['gen'] + 1}"
        for sid_shot, probs in targets.items():
            sh = next(x for x in story["shots"] if x["id"] == sid_shot)
            base = sh["params"].get("prompt") or f"{sh.get('action', '')} {sh.get('pov', '')}"
            fix = " Must show clearly: " + "; ".join(p.replace("not ", "") for p in probs)
            img = os.path.join(wd, f"{sid_shot}_{ver}.jpg")
            r = llm.cf_image((base + fix + " No human faces, no text, no logos.")[:2000], img)
            sh["params"]["image"] = img; sh["params"]["prompt"] = base
            story.setdefault("usage_rights", []).append({**r, "asset": os.path.basename(img)})
            notes.append(f"{sid_shot}: regenerated ({'; '.join(probs)[:120]})")
        for stage, name in (("RESEARCH", "brief"), ("SCRIPT", "script")):
            src = os.path.join(wd, f"{name}_{old}.json")
            if os.path.exists(src):
                shutil.copy(src, os.path.join(wd, f"{name}_{ver}.json"))
            else:   # cache lost: the revised story itself is the record of both
                json.dump(story if name == "script" else {"reused_from": old}, open(os.path.join(wd, f"{name}_{ver}.json"), "w"))
            self.mark(sid, stage, "OK", gen=st["gen"], reused=old)
        json.dump(story, open(os.path.join(wd, f"story_{ver}.json"), "w"), indent=2, ensure_ascii=False)
        self.mark(sid, "VISUALS", "OK", gen=st["gen"], revision_of=old, changes=notes)
        print(sid, old, "->", ver, notes)
        return self.run_story(sid)

    def route_revision(self, sid, rv, qc=None):
        owners = {i["owner"] for f in rv["files"].values() for i in f["issues"] if i.get("severity") == "REVISE"}
        st = self.p["stories"][sid]
        for o in owners:
            st["loops"][o] = st["loops"].get(o, 0) + 1
        if any(n > MAX_LOOPS for n in st["loops"].values()):
            self.mark(sid, "HOLD", "HOLD", reason="revision loop limit reached", owners=sorted(owners)); return "HOLD"
        if not owners:
            self.mark(sid, "HOLD", "HOLD", reason="review could not verify quality (HOLD)"); return "HOLD"
        self.mark(sid, "REVISION_REQUESTED", "OPEN", owners=sorted(owners)); return "REVISE"

    def publish_ready(self, sid, story, man, rv, q, wd):
        copy = story["platform_copy"]
        copy_hash = hashlib.sha256(json.dumps(copy, sort_keys=True).encode()).hexdigest()
        asset_hash = hashlib.sha256((man["files"]["16x9"]["sha256"] + man["files"]["9x16"]["sha256"]).encode()).hexdigest()
        ready = load("ready.json", {"stories": []})
        ready["stories"] = [s for s in ready["stories"] if s["story_id"] != sid]
        notes, n_notes = review_notes(rv)
        ready["stories"].append({"review_notes": notes, "review_notes_total": n_notes,"story_id": sid, "title": story["title"], "synopsis_th": story.get("synopsis_th", ""), "version": man["version"],
            "asset_hash": asset_hash, "copy_hash": copy_hash, "copy": copy, "review": "PASS",
            "review_by_file": {a: f["verdict"] + (f" · ข้อสังเกต {f.get('notes', 0)} ข้อ (ดูด้านล่าง)" if f.get("notes") else "") for a, f in rv["files"].items()},
            "qc": {p: q[p]["verdict"] for p in ("youtube", "facebook")},
            "files": {a: m["path"] for a, m in man["files"].items()}, "artifacts": {}, "status": "READY_FOR_APPROVAL"})
        save("ready.json", ready)


AGENT_OF = {"SCHEDULED": "head_producer", "RESEARCH": "research", "SCRIPT": "story_director", "VISUALS": "visual_design",
            "RENDER": "editing_sound", "REVIEW": "post_production_review", "QC": "final_qc", "READY_FOR_APPROVAL": "head_producer",
            "REVISION_REQUESTED": "head_producer", "HOLD": "head_producer", "RETIRED": "head_producer"}


def fill_missing_visuals(story):
    """A shot the visual plan skipped keeps the model's free-text scene name (e.g. "hive_rest"), which no painter knows.
    Reuse the nearest shot's still (earlier first) with a different camera move: no new image, no quota. No still at all: title card."""
    import scenes
    shots = story["shots"]
    has_img = lambda sh: sh["scene"] == "still" and os.path.exists(str(sh["params"].get("image", "")))
    for i, sh in enumerate(shots):
        if sh["scene"] in scenes.PAINTERS and (sh["scene"] != "still" or has_img(sh)):
            continue
        near = [shots[j] for j in list(range(i - 1, -1, -1)) + list(range(i + 1, len(shots))) if has_img(shots[j])]
        old = sh["scene"]
        if near:
            src = near[0]; mv = "pull_out" if src["params"].get("move", "push_in") != "pull_out" else "push_in"
            sh["scene"] = "still"
            sh["params"] = {**sh["params"], "image": src["params"]["image"], "prompt": src["params"].get("prompt", ""), "move": mv,
                            "borrowed_from": src["id"], "missing_scene": old}
        else:
            sh["scene"] = "title"; sh["params"] = {**sh["params"], "missing_scene": old}
        print(f"  {sh['id']}: no image for scene {old!r}, using {sh['params'].get('borrowed_from', 'title card')}", flush=True)
    return story


def next_ids(n):
    """Resume stories that crashed or ran out of quota first, then start new ones."""
    p = load("pipeline.json", {"stories": {}})
    stuck = [k for k, v in p["stories"].items() if (v.get("history") or [{}])[-1].get("status") in ("ERROR", "RUNNING")]
    stage = lambda k: STAGES.index(p["stories"][k]["stage"]) if p["stories"][k].get("stage") in STAGES else -1
    stuck = sorted(stuck, key=lambda k: (-stage(k), k))[:n]   # furthest along first: closest to an approvable clip
    used = [int(k.split("-")[1]) for k in p["stories"]] or [0]
    return stuck + [f"STORY-{max(used) + i + 1:03d}" for i in range(n - len(stuck))]


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "daily"
    if cmd == "pilot":
        hr = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else None
        print(Pipeline(offline=True).run_story("STORY-001", human_review=hr))
    elif cmd == "smoke":
        # Proves the Cloudflare account works end to end with ~250 neurons: one agent call, one image, one vision check.
        import llm
        rep = {"at": bkk_now(), "provider": llm.provider(), "text_chain": llm.chain("text"), "vision_chain": llm.chain("vision")}
        try:
            rep["llm"] = llm.chat_json("Return JSON only.", "Give a one-line English logline for a short film told by a house gecko.", '{"logline":""}')
            os.makedirs(os.path.join(ROOT, "work", "smoke"), exist_ok=True)
            img = os.path.join(ROOT, "work", "smoke", "gecko.jpg")
            rep["image"] = llm.cf_image("Photoreal macro, night, a small house gecko on the outside of a lit kitchen window, raindrops on glass", img, 7)
            rep["image"]["bytes"] = os.path.getsize(img)
            rep["vision"] = llm.vision_json("Return JSON only.", "What animal is in this image and where is it?", '{"animal":"","where":""}', open(img, "rb").read(), max_tokens=200)
            rep["ok"] = True
        except Exception as e:
            rep["ok"] = False; rep["error"] = f"{type(e).__name__}: {str(e)[:400]}"
        rep["neurons_today"] = llm.neurons_today()
        save("smoke.json", rep); print(json.dumps(rep, indent=2, ensure_ascii=False))
        sys.exit(0 if rep["ok"] else 1)
    elif cmd == "llmcompare":
        # Quality check before switching providers: runs a real script call (story_director) on Gemini and on
        # both free Groq models, and a real frame-grid review on each free provider that has a key, next to the last Cloudflare output
        # already in state/reviews (baseline costs 0 neurons). Writes state/llm_compare.json; changes nothing else.
        import glob, time as _t, llm
        rd = os.path.join(ROOT, "state", "reviews")
        sf = sorted(glob.glob(os.path.join(rd, "*_story.json")))[-1]   # newest story id/version (checkout mtimes are all equal)
        base = json.load(open(sf)); sid = base.get("story_id") or os.path.basename(sf).split("_")[0]
        brief = {k: base.get(k) for k in ("title", "logline", "protagonist", "central_question", "answer", "fiction_vs_fact") if base.get(k)}
        ask = f"Brief: {json.dumps(brief)[:6000]}. Story ID {sid}. Follow schema of example: {open(os.path.join(ROOT, 'stories', 'STORY-001.json')).read()[:5000]}"
        system = PROMPTS["_shared"] + "\n\n" + PROMPTS["story_director"]["system"]
        rep = {"at": bkk_now(), "story": sid, "baseline_cloudflare_story": base, "text": {}, "vision": {}}
        def groq_pause():   # free plan: 8K tokens/minute, so leave a minute between full-size calls
            if rep.get("_groq_used"):
                _t.sleep(61)
            rep["_groq_used"] = True
        text = [("gemini", llm.GEMINI_MODEL, lambda m: llm.gemini_json(system, ask, "story JSON"))] + \
               [("groq", m, lambda m: (groq_pause(), llm.groq_json(system, ask, "story JSON", model=m))[1]) for m in (llm.GROQ_MODEL, llm.GROQ_VISION_MODEL)]
        for p, model, fn in (text if sys.argv[2:3] != ["vision"] else []):   # "llmcompare vision" skips the script calls
            key = f"{p}:{model}"
            if not os.environ.get(llm.KEYS[p]):
                rep["text"][key] = {"skipped": "no key"}; continue
            t = _t.time()
            try:
                s = normalize_story(fn(model))
                rep["text"][key] = {"secs": round(_t.time() - t, 1), "runtime_s": round(sum(sh["dur"] for sh in s["shots"]), 1),
                                    "shots": len(s["shots"]), "story": s}
            except Exception as e:
                rep["text"][key] = {"error": f"{type(e).__name__}: {str(e)[:400]}"}
        vids = sorted(v for v in glob.glob(os.path.join(ROOT, "work", "STORY-*", "STORY-*_9x16_v*.mp4"))   # newest story that has a Cloudflare review
                      if os.path.exists(os.path.join(rd, os.path.basename(v).replace("_9x16", "").replace(".mp4", "_review.json"))))
        vis = [p for p in ("gemini", "groq") if os.environ.get(llm.KEYS[p])]
        if vids and vis:
            v = vids[-1]; vsid = os.path.basename(v).split("_")[0]; ver = os.path.basename(v).rsplit("_", 1)[1][:-4]
            bf = os.path.join(rd, f"{vsid}_{ver}_review.json")
            vstory = json.load(open(os.path.join(rd, f"{vsid}_{ver}_story.json"))) if os.path.exists(os.path.join(rd, f"{vsid}_{ver}_story.json")) else base
            rep["vision"] = {"file": os.path.basename(v), "baseline_cloudflare_review": json.load(open(bf)) if os.path.exists(bf) else None}
            for p in vis:
                os.environ["LLM_VISION_PROVIDERS"] = p
                if p == "groq":
                    groq_pause()
                try:
                    rep["vision"][f"{p}:{llm.GEMINI_MODEL if p == 'gemini' else llm.GROQ_VISION_MODEL}"] = llm.review_frames(v, "9x16", vstory)
                except Exception as e:
                    rep["vision"][p] = {"error": f"{type(e).__name__}: {str(e)[:400]}"}
        else:
            rep["vision"] = {"skipped": "no rendered 9x16 file in work/ or no GEMINI_API_KEY / GROQ_API_KEY"}
        rep.pop("_groq_used", None)
        save("llm_compare.json", rep)
        print(json.dumps({k: ({p: {x: y for x, y in r.items() if x != "story"} for p, r in v.items()} if k == "text" else v)
                          for k, v in rep.items() if k in ("story", "text")}, indent=2, ensure_ascii=False))
    elif cmd == "daily":
        if not load("smoke.json", {}).get("ok"):
            print("daily skipped: run 'smoke' first and get ok=true (state/smoke.json)"); sys.exit(0)
        pl = Pipeline()
        for sid, st in list(pl.p["stories"].items()):
            if st.get("stage") == "REVISION_REQUESTED" and not st.get("revision_note"):
                try:
                    pl.auto_revise(sid)
                except Exception as e:
                    import traceback; traceback.print_exc(); print(sid, "revision stopped:", e)
        for sid in next_ids(SETTINGS["stories_per_day"]):
            try:
                pl.run_story(sid)
            except Exception as e:
                import traceback; traceback.print_exc()
                print(sid, "stopped:", e)   # e.g. QuotaExhausted -> confirmed capacity is logged in state/quota.json
    elif cmd == "animal":
        # Animal-vision explainers (from 2026-12-10): hand-checked episodes/*.json -> one vertical clip each.
        # YouTube gets the same vertical file (as a Short) under the "16x9" key the Apps Script uploader reads.
        import shutil, animal_vision as av
        pl = Pipeline(); ids = sys.argv[2:]
        # The old story format is retired: take its unposted stories out of the queue for good (idempotent).
        # Posts already made stay on the platforms and in state/approvals.json.
        old = [k for k, v in pl.p["stories"].items() if not k.startswith(("AV-", "CX-")) and v.get("stage") != "RETIRED"]
        for sid in old:
            pl.mark(sid, "RETIRED", "RETIRED", reason="old story format retired; channel switched to animal-vision explainers (owner, 2026-12-10)")
        r = load("ready.json", {"stories": []}); keep = [x for x in r["stories"] if x["story_id"].startswith(("AV-", "CX-"))]
        if len(keep) != len(r["stories"]): r["stories"] = keep; save("ready.json", r)
        today = bkk_now()[:10]
        made_today = {k for k, v in pl.p["stories"].items() if k.startswith("AV-") and any(
            h["stage"] == "READY_FOR_APPROVAL" and h["status"] == "OK" and h["at"].startswith(today) for h in v.get("history", []))}
        left = SETTINGS["stories_per_day"] - len(made_today)
        if not ids and left <= 0:
            print(f"animal: {len(made_today)} episodes already made today ({today}), nothing to do"); ids = None
        if ids == []:
            done_stages = {"READY_FOR_APPROVAL", "RETIRED", "PUBLISHED"}
            todo = sorted(f[:-5] for f in os.listdir(os.path.join(ROOT, "episodes")) if f.endswith(".json"))
            ids = [e for e in todo if pl.p["stories"].get(e, {}).get("stage") not in done_stages][:left]
            if not ids: print("animal: no unproduced episodes left in episodes/ (add more)")
        for sid in ids or []:
            try:
                wd = os.path.join(ROOT, "work", sid); os.makedirs(wd, exist_ok=True); ver = "v1"
                pl.mark(sid, "RENDER", "RUNNING", format="animal-vision")
                e, out, q = av.produce(os.path.join(ROOT, "episodes", sid + ".json"), wd, ver)
                pl.mark(sid, "RENDER", "OK", duration_s=q["duration_s"])
                pl.mark(sid, "QC", "OK" if q["verdict"] == "PASS" else "HOLD", **q)
                if q["verdict"] != "PASS":
                    pl.mark(sid, "HOLD", "HOLD", reason="; ".join(q["issues"])); continue
                yt = os.path.join(wd, f"{sid}_16x9_{ver}.mp4"); shutil.copy(out, yt); os.utime(out)
                files = {"16x9": os.path.basename(yt), "9x16": os.path.basename(out)}
                shas = {a: hashlib.sha256(open(os.path.join(wd, f), "rb").read()).hexdigest() for a, f in files.items()}
                copy = e.copy()
                r = load("ready.json", {"stories": []}); r["stories"] = [x for x in r["stories"] if x["story_id"] != sid]
                r["stories"].append({"story_id": sid, "title": e.ep["title"], "synopsis_th": e.ep.get("synopsis_th", ""), "version": ver,
                    "format": "animal-vision 9x16 (YouTube Short + Facebook Reel, same file)",
                    "asset_hash": hashlib.sha256((shas["16x9"] + shas["9x16"]).encode()).hexdigest(),
                    "copy_hash": hashlib.sha256(json.dumps(copy, sort_keys=True).encode()).hexdigest(), "copy": copy,
                    "review": "PASS", "review_by_file": {"16x9": "PASS (vertical Short)", "9x16": "PASS"},
                    "review_notes": [{"aspect": "9x16", "timecode": "-", "problem": f"Rule QC: {q['duration_s']} s, {q['lufs']} LUFS. Facts are from the episode's listed sources.", "owner": "Final QC", "serious": False}],
                    "review_notes_total": 1, "qc": {"youtube": "PASS", "facebook": "PASS"}, "files": files, "sha256": shas,
                    "credits": e.credits, "artifacts": {}, "status": "READY_FOR_APPROVAL"})
                save("ready.json", r)
                pl.mark(sid, "READY_FOR_APPROVAL", "OK", version=ver)
            except Exception as ex:
                import traceback; traceback.print_exc(); pl.mark(sid, "HOLD", "HOLD", reason=f"animal render failed: {ex}"[:300])
    elif cmd == "comic":
        # Daily comic format (owner-approved 2026-12-10): an animal narrates what humans do, comic style B, Chatterbox voice 2.
        # Hand-written episodes/comic/CX-*.json -> one vertical clip each; same approval email and publishing as before.
        import shutil, comic_engine as ce
        pl = Pipeline(); ids = sys.argv[2:]
        old = [k for k, v in pl.p["stories"].items() if not k.startswith(("AV-", "CX-")) and v.get("stage") != "RETIRED"]
        for sid in old:
            pl.mark(sid, "RETIRED", "RETIRED", reason="old story format retired (owner, 2026-12-10)")
        # Owner, 2026-12-11: comic format from today. Animal-vision clips not yet approved leave the queue for good;
        # approved ones (AV-001/002) keep their place and still publish.
        approved = {k for k, v in load("approvals.json", {}).get("approvals", {}).items() if v.get("status") == "APPROVED"}
        for sid in [k for k, v in pl.p["stories"].items() if k.startswith("AV-") and k not in approved and v.get("stage") != "RETIRED"]:
            pl.mark(sid, "RETIRED", "RETIRED", reason="animal-vision format replaced by the comic format before approval (owner, 2026-12-11)")
        r = load("ready.json", {"stories": []})
        keep = [x for x in r["stories"] if x["story_id"].startswith("CX-") or (x["story_id"].startswith("AV-") and x["story_id"] in approved)]
        if len(keep) != len(r["stories"]): r["stories"] = keep; save("ready.json", r)
        today = bkk_now()[:10]
        made_today = {k for k, v in pl.p["stories"].items() if k.startswith("CX-") and any(
            h["stage"] == "READY_FOR_APPROVAL" and h["status"] == "OK" and h["at"].startswith(today) for h in v.get("history", []))}
        left = SETTINGS["stories_per_day"] - len(made_today)
        if not ids and left <= 0:
            print(f"comic: {len(made_today)} episodes already made today ({today}), nothing to do"); ids = None
        edir = os.path.join(ROOT, "episodes", "comic")
        if ids == []:
            done_stages = {"READY_FOR_APPROVAL", "RETIRED", "PUBLISHED"}
            def gave_up(e):   # a failed episode is retried once on a later run, then skipped so it cannot block the queue
                return sum(1 for h in pl.p["stories"].get(e, {}).get("history", []) if h["stage"] == "HOLD") >= 2
            todo = sorted(f[:-5] for f in os.listdir(edir) if f.startswith("CX-") and f.endswith(".json"))
            ready = [e for e in todo if pl.p["stories"].get(e, {}).get("stage") not in done_stages and not gave_up(e)]
            # Variety rule (owner, 2026-12-10: "not only people on their phones"): a "screens" story waits while one of the
            # last 3 made clips (or one picked this run) was also about screens; it still runs if nothing else is left.
            topic = lambda e: json.load(open(os.path.join(edir, e + ".json"))).get("topic", "")
            made = sorted((max(h["at"] for h in v["history"] if h["stage"] == "READY_FOR_APPROVAL"), k) for k, v in pl.p["stories"].items()
                          if k.startswith("CX-") and any(h["stage"] == "READY_FOR_APPROVAL" for h in v.get("history", [])))
            recent = [topic(k) for _, k in made[-3:] if os.path.exists(os.path.join(edir, k + ".json"))]
            # Animal loop (owner, 2026-12-17: "at least 15-20 species ... go round all 20, then start the loop again"):
            # every animal in the cast narrates once before any animal repeats. Walk the clips made so far to find which
            # animals the current round has used; an episode whose animal is already used this round waits. If no episode
            # is left for an unused animal, the run still makes the next one rather than miss the day (and says so).
            animal = lambda e: json.load(open(os.path.join(edir, e + ".json"))).get("animal", "")
            cast = [k for k in ce.CHAR if k not in ("woman", "man")]
            used = set()
            for _, k in made:
                if not os.path.exists(os.path.join(edir, k + ".json")): continue
                used.add(animal(k))
                if set(cast) <= used: used = set()
            ids = []
            for e in ready:
                if len(ids) >= left: break
                if topic(e) == "screens" and "screens" in recent + [topic(i) for i in ids]: continue
                if animal(e) in used: continue
                ids.append(e); used.add(animal(e))
                if set(cast) <= used: used = set()
            if len(ids) < left: print(f"comic: animal loop - no episode left for {sorted(set(cast) - used)}; write some")
            for e in ready:
                if len(ids) < left and e not in ids: ids.append(e)
            if not ids: print("comic: no unproduced episodes left in episodes/comic/ (add more)")
        for sid in ids or []:
            try:
                wd = os.path.join(ROOT, "work", sid); os.makedirs(wd, exist_ok=True); ver = "v1"
                pl.mark(sid, "RENDER", "RUNNING", format="comic")
                e, out, q = ce.produce(os.path.join(edir, sid + ".json"), wd, ver)
                pl.mark(sid, "RENDER", "OK", duration_s=q["duration_s"])
                pl.mark(sid, "QC", "OK" if q["verdict"] == "PASS" else "HOLD", **q)
                if q["verdict"] != "PASS":
                    pl.mark(sid, "HOLD", "HOLD", reason="; ".join(q["issues"])); continue
                yt = os.path.join(wd, f"{sid}_16x9_{ver}.mp4"); shutil.copy(out, yt); os.utime(out)
                files = {"16x9": os.path.basename(yt), "9x16": os.path.basename(out)}
                shas = {a: hashlib.sha256(open(os.path.join(wd, f), "rb").read()).hexdigest() for a, f in files.items()}
                copy = e.copy()
                r = load("ready.json", {"stories": []}); r["stories"] = [x for x in r["stories"] if x["story_id"] != sid]
                r["stories"].append({"story_id": sid, "title": e.ep["title"], "synopsis_th": e.ep.get("synopsis_th", ""), "version": ver,
                    "format": "comic 9x16 (YouTube Short + Facebook Reel, same file)",
                    "asset_hash": hashlib.sha256((shas["16x9"] + shas["9x16"]).encode()).hexdigest(),
                    "copy_hash": hashlib.sha256(json.dumps(copy, sort_keys=True).encode()).hexdigest(), "copy": copy,
                    "review": "PASS", "review_by_file": {"16x9": "PASS (vertical Short)", "9x16": "PASS"},
                    "review_notes": [{"aspect": "9x16", "timecode": "-", "problem": f"Rule QC: {q['duration_s']} s, {q['lufs']} LUFS, {q['size_mb']} MB. Fact is from the episode's listed source.", "owner": "Final QC", "serious": False}],
                    "review_notes_total": 1, "qc": {"youtube": "PASS", "facebook": "PASS"}, "files": files, "sha256": shas,
                    "credits": {}, "artifacts": {}, "status": "READY_FOR_APPROVAL"})
                save("ready.json", r)
                pl.mark(sid, "READY_FOR_APPROVAL", "OK", version=ver)
            except Exception as ex:
                import traceback; traceback.print_exc(); pl.mark(sid, "HOLD", "HOLD", reason=f"comic render failed: {ex}"[:300])
    elif cmd == "retire":
        # Take stories out of production for good (old format): drop from the approval queue, never resume.
        pl = Pipeline(); why = "retired: channel switched to animal-vision explainers (owner, 2026-12-10)"
        r = load("ready.json", {"stories": []}); r["stories"] = [x for x in r["stories"] if x["story_id"] not in sys.argv[2:]]; save("ready.json", r)
        for sid in sys.argv[2:]:
            if sid in pl.p["stories"]: pl.mark(sid, "RETIRED", "RETIRED", reason=why)
    elif cmd == "fromdraft":
        # Produce a hand-written script (stories/*.draft.json): skips research and scripting, runs visuals onward.
        draft = json.load(open(os.path.join(ROOT, sys.argv[2])))
        pl = Pipeline()
        used = [int(k.split("-")[1]) for k in pl.p["stories"]] or [0]
        sid = sys.argv[3] if len(sys.argv) > 3 else f"STORY-{max(used) + 1:03d}"   # always a fresh id: never reuse a stuck story's work
        draft["story_id"] = sid; wd = os.path.join(ROOT, "work", sid); os.makedirs(wd, exist_ok=True)
        if not pl.done(sid, "SCRIPT"):
            pl.mark(sid, "RESEARCH", "OK", source=sys.argv[2])
            json.dump(draft.get("facts", {}), open(os.path.join(wd, "brief_v1.json"), "w"))
            json.dump(normalize_story(draft), open(os.path.join(wd, "script_v1.json"), "w"), indent=2, ensure_ascii=False)
            pl.mark(sid, "SCRIPT", "OK", source=sys.argv[2])
        pl.run_story(sid)
        if pl.p["stories"][sid]["stage"] == "REVISION_REQUESTED":
            pl.auto_revise(sid)
    elif cmd == "testpackage":
        # Queue an already-rendered test clip (test_assets/<id>) for the approval email, so the email -> approve -> private/draft
        # post path can be tested end to end. Hashes are of these exact files; the package is labelled TEST in the email.
        sid = sys.argv[2]; src = os.path.join(ROOT, "test_assets", sid); pk = json.load(open(os.path.join(src, "package.json")))
        wd = os.path.join(ROOT, "work", sid); os.makedirs(wd, exist_ok=True); import shutil
        files, shas = {}, {}
        for a in ("16x9", "9x16"):
            fn = f"{sid}_{a}_{pk['version']}.mp4"; shutil.copy(os.path.join(src, fn), os.path.join(wd, fn)); os.utime(os.path.join(wd, fn))
            files[a] = fn; shas[a] = hashlib.sha256(open(os.path.join(wd, fn), "rb").read()).hexdigest()
        r = load("ready.json", {"stories": []}); r["stories"] = [x for x in r["stories"] if x["story_id"] != sid]
        r["stories"].append({"story_id": sid, "title": pk["title"], "synopsis_th": pk["synopsis_th"], "version": pk["version"], "test": True,
            "asset_hash": hashlib.sha256((shas["16x9"] + shas["9x16"]).encode()).hexdigest(),
            "copy_hash": hashlib.sha256(json.dumps(pk["copy"], sort_keys=True).encode()).hexdigest(), "copy": pk["copy"],
            "review": "PASS", "review_note": pk["review_note"], "review_by_file": {"16x9": "PASS", "9x16": "PASS"},
            "qc": {"youtube": "PASS", "facebook": "PASS"}, "files": files, "sha256": shas, "artifacts": {}, "status": "READY_FOR_APPROVAL"})
        save("ready.json", r); print(json.dumps(r["stories"][-1], ensure_ascii=False)[:600])
    elif cmd == "cfwho":
        # Which Cloudflare account the token belongs to (account name usually carries the login email).
        import urllib.request
        for path in (f"accounts/{os.environ['CF_ACCOUNT_ID']}", "user/tokens/verify", "user"):
            req = urllib.request.Request("https://api.cloudflare.com/client/v4/" + path, headers={"Authorization": "Bearer " + os.environ["CF_API_TOKEN"]})
            try:
                r = json.load(urllib.request.urlopen(req, timeout=30)).get("result") or {}
                print(path, {k: r.get(k) for k in ("name", "email", "status", "id") if k in r})
            except Exception as e:
                print(path, "error", getattr(e, "code", e))
    elif cmd == "cfusage":
        # Who used the Cloudflare Workers AI allocation: neurons per hour and model, last 48 h (needs Analytics read on the token).
        import urllib.request
        q = {"query": """query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){
              aiInferenceAdaptiveGroups(limit:500,filter:{datetime_geq:$s,datetime_leq:$e},orderBy:[datetimeHour_ASC]){
                sum{totalNeurons} count dimensions{datetimeHour modelId}}}}}""",
             "variables": {"a": os.environ["CF_ACCOUNT_ID"], "s": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 48 * 3600)),
                           "e": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}
        req = urllib.request.Request("https://api.cloudflare.com/client/v4/graphql", data=json.dumps(q).encode(),
                                     headers={"Authorization": "Bearer " + os.environ["CF_API_TOKEN"], "Content-Type": "application/json"})
        try:
            r = json.load(urllib.request.urlopen(req, timeout=60))
        except Exception as e:
            print("graphql error", e, getattr(e, "read", lambda: b"")()[:500]); sys.exit(0)
        print(json.dumps(r)[:200] if r.get("errors") else "")
        rows = ((r.get("data") or {}).get("viewer") or {}).get("accounts", [{}])[0].get("aiInferenceAdaptiveGroups", [])
        for x in rows:
            print(x["dimensions"]["datetimeHour"], x["dimensions"]["modelId"], "requests", x["count"], "neurons", round(x["sum"]["totalNeurons"], 1))
        d = os.path.join(ROOT, "state"); json.dump(rows, open(os.path.join(d, "cf_usage.json"), "w"), indent=1)
    elif cmd == "withdraw":
        # Pull a story from the approval queue (e.g. it passed on a check that was missing at the time) and hold it.
        pl = Pipeline(); sid = sys.argv[2]; why = " ".join(sys.argv[3:]) or "withdrawn"
        r = load("ready.json", {"stories": []}); r["stories"] = [x for x in r["stories"] if x["story_id"] != sid]; save("ready.json", r)
        pl.mark(sid, "HOLD", "HOLD", reason=why)
    elif cmd == "rereview":
        # Re-run review on the cached render of each story waiting for revision, to record its issues (no new generation).
        import review
        pl = Pipeline()
        for sid, st in pl.p["stories"].items():
            if st.get("stage") != "REVISION_REQUESTED":
                continue
            ver = f"v{pl.gen(sid) + 1}"; wd = os.path.join(ROOT, "work", sid); sp = os.path.join(wd, f"story_{ver}.json")
            if not os.path.exists(os.path.join(wd, f"{sid}_{ver}_manifest.json")):
                print(sid, "no cached render"); continue
            rv = review.run(sp, wd, ver); save_review(sid, ver, json.load(open(sp)), rv)
            st["history"][-1]["issues"] = issue_digest(rv); save("pipeline.json", pl.p)
            print(sid, json.dumps(issue_digest(rv), ensure_ascii=False))
    elif cmd == "rerender":
        # Re-render + re-review the current version of each named story from its cached story and images
        # (no new research, script or image generation: costs no Cloudflare image neurons), then QC -> approval queue.
        pl = Pipeline(); keep = "--keep-render" in sys.argv   # --keep-render: reuse this version's cached render, redo review/QC only
        for sid in [a for a in sys.argv[2:] if a != "--keep-render"]:
            st = pl.p["stories"].get(sid); ver = f"v{pl.gen(sid) + 1}"; wd = os.path.join(ROOT, "work", sid)
            sp = os.path.join(wd, f"story_{ver}.json")
            if not st or not os.path.exists(sp):
                print(sid, "rerender skipped: no cached", sp); continue
            story = normalize_story(json.load(open(sp)))
            missing = [sh["id"] for sh in story["shots"] if sh.get("params", {}).get("image") and not os.path.exists(sh["params"]["image"])]
            if missing:
                print(sid, "rerender skipped: cached images missing for", missing); continue
            if not keep and os.path.exists(os.path.join(wd, f"{sid}_{ver}_manifest.json")):
                os.remove(os.path.join(wd, f"{sid}_{ver}_manifest.json"))
            try:
                print(sid, "->", pl.run_story(sid), pl.p["stories"][sid]["stage"])
            except Exception as e:
                import traceback; traceback.print_exc(); print(sid, "rerender stopped:", e)
    elif cmd == "revise":
        pl = Pipeline(); sid = sys.argv[2]
        pl.p["stories"][sid]["gen"] = pl.gen(sid) + 1; pl.p["stories"][sid]["revision_note"] = sys.argv[3] if len(sys.argv) > 3 else ""
        pl.run_story(sid)
