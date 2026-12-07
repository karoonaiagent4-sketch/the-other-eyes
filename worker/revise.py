"""Targeted revision: turn review issues into the smallest fix, instead of regenerating the whole story.

Editing & Sound issues are fixed by rule (cue gain, ducking, peak limit is in render).
Visual Design issues regenerate only the shots they point at, with the problem added to the image prompt.
Story Director issues are not auto-fixed: they stay on the record for the approver.
"""
import re

KEY_INAUDIBLE = re.compile(r"Key sound '(.+?)' (not audible|does not stand apart)")


def parse_tc(tc):
    """Seconds from 'hh:mm:ss.xx', 'mm:ss.xx' or 'ss'; None for 'all', 'plan', shot ids or junk."""
    tc = str(tc or "").strip()
    if not re.fullmatch(r"[\d:.]+", tc):
        return None
    try:
        parts = [float(x) for x in tc.split(":")]
    except ValueError:
        return None
    s = 0.0
    for p in parts:
        s = s * 60 + p
    return s


def shot_at(story, t):
    t0 = 0.0
    for sh in story["shots"]:
        if t0 <= t < t0 + sh["dur"]:
            return sh
        t0 += sh["dur"]
    return story["shots"][-1] if story["shots"] else None


def shots_for(story, issue):
    """Shots an issue points at: an explicit shot id in timecode or text wins over a time."""
    ids = {sh["id"] for sh in story["shots"]}
    named = [x for x in re.findall(r"\bS\d{2}\b", f"{issue.get('timecode')} {issue.get('problem')}") if x in ids]
    if named:
        return [sh for sh in story["shots"] if sh["id"] in named]
    t = parse_tc(issue.get("timecode"))
    if t is None or (t == 0 and str(issue.get("timecode")).count(":") == 1 and str(issue.get("timecode")).endswith("00")
                     and issue.get("source") == "vision"):
        return []   # '00:00' from the vision model usually means "somewhere"; do not blame the first shot
    sh = shot_at(story, t)
    return [sh] if sh else []


def issues_of(rv):
    seen, out = set(), []
    for f in rv["files"].values():
        for i in f["issues"]:
            k = (i.get("timecode"), i.get("problem"))
            if k not in seen and i.get("severity") == "REVISE":
                seen.add(k); out.append(i)
    return out


def fix_sound(story, issues):
    """Raise key cues the checker could not hear and duck other cues in the same shot. Returns change notes."""
    notes = []
    for i in issues:
        m = KEY_INAUDIBLE.search(str(i.get("problem")))
        if not m:
            continue
        src = m.group(1)
        for sh in story["shots"]:
            for c in sh.get("sound_cues", []):
                if c.get("src") == src and c.get("key"):
                    c["gain"] = round(min(6.0, float(c.get("gain") or 1.0) * 2.2), 2)
                    if c.get("dist") in ("far", "muffled"):
                        c["dist"] = "mid"
                    for o in sh["sound_cues"]:
                        if o is not c and not o.get("key") and abs(float(o.get("t", 0)) - float(c.get("t", 0))) < 1.5:
                            o["gain"] = round(float(o.get("gain") or 1.0) * 0.5, 2)
                    notes.append(f"{sh['id']}: '{src}' gain -> {c['gain']}, nearby bed ducked")
    return notes


def visual_targets(story, issues):
    """{shot_id: [problems]} for Visual Design issues that point at a specific non-title shot."""
    out = {}
    for i in issues:
        if i.get("owner") != "Visual Design" or re.search(r"\bfaces?\b", str(i.get("problem")), re.I):
            continue   # faces are never shown by policy: a 'face not visible' note is not a defect
        for sh in shots_for(story, i):
            if sh.get("scene") != "title":
                out.setdefault(sh["id"], []).append(str(i.get("problem")))
    return out


def downgrade_vision(rv, why):
    """After a targeted visual pass, remaining vision-model opinions go to the approver as notes instead of looping."""
    n = 0
    for f in rv["files"].values():
        for i in f["issues"]:
            if i.get("source") == "vision" and i.get("severity") == "REVISE":
                i["severity"] = "NOTE"; i["problem"] = f"AI reviewer (for approver): {i['problem']}"; n += 1
        if f["verdict"] == "REVISE" and not any(i.get("severity") == "REVISE" for i in f["issues"]):
            f["verdict"] = "HOLD" if f.get("hold_reasons") else "PASS"
            f["downgraded"] = why
    return n
