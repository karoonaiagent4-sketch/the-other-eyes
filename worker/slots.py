"""Give each ready story its own posting slot (state/ready.json -> proposed_slot), one clip per slot.

The Apps Script queue puts a story at the first configured slot at or after max(now, proposed_slot).
Without a proposed slot every story approved the same afternoon would share the first slot. Here the
stories still waiting to be queued take today's slots in order (18:50, 19:00, ...), skipping slots that
queued or published clips already hold, and rolling over to the next day when today's are used up."""
import datetime as dt, json, os

BKK = dt.timezone(dt.timedelta(hours=7))


def slot_times(slots, start_day, days=7):
    for d in range(days):
        day = start_day + dt.timedelta(days=d)
        for s in slots:
            h, m = map(int, s.split(":"))
            yield dt.datetime(day.year, day.month, day.day, h, m, tzinfo=BKK)


def iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def assign(ready, publish, slots, now):
    """Set proposed_slot on stories not yet queued. Returns {story_id: iso slot}."""
    taken = {q["slot"] for q in publish.values() if q.get("status") in ("QUEUED", "UPLOADING", "RETRY", "UNCERTAIN", "PUBLISHED") and q.get("slot")}
    queued = {k.split(":")[0] for k in publish}
    free = (t for t in slot_times(slots, now.astimezone(BKK).date()) if t > now and iso(t) not in taken)
    out = {}
    for st in ready["stories"]:
        qc = st.get("qc") or {}
        if st["story_id"] in queued or st.get("review") != "PASS" or qc.get("youtube") != "PASS" or qc.get("facebook") != "PASS":
            continue   # same readiness rule as the approval email; held stories don't take a slot
        t = next(free, None)
        if t is None:
            break
        st["proposed_slot"] = out[st["story_id"]] = iso(t)
    return out


def main(root="."):
    settings = json.load(open(os.path.join(root, "config/settings.json")))
    slots = [s.strip() for s in settings.get("post_slots", "19:00").split(",") if s.strip()]
    p = os.path.join(root, "state/ready.json")
    ready = json.load(open(p)) if os.path.exists(p) else {"stories": []}
    ap_path = os.path.join(root, "state/approvals.json")
    publish = (json.load(open(ap_path)) if os.path.exists(ap_path) else {}).get("publish", {})
    out = assign(ready, publish, slots, dt.datetime.now(dt.timezone.utc))
    json.dump(ready, open(p, "w"), indent=2, ensure_ascii=False)
    print("proposed slots:", out)


if __name__ == "__main__":
    main()
