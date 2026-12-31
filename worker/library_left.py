"""How many comic episodes are still unmade (owner, 2026-12-31: the library ran dry twice and posting stopped for days).
Prints the number; produce.yml opens a GitHub issue when fewer than 4 are left (about 2 days of clips)."""
import json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
done = {"READY_FOR_APPROVAL", "RETIRED", "PUBLISHED"}
st = json.load(open(os.path.join(ROOT, "state", "pipeline.json"))).get("stories", {})
edir = os.path.join(ROOT, "episodes", "comic")
left = [f[:-5] for f in sorted(os.listdir(edir)) if f.startswith("CX-") and f.endswith(".json") and st.get(f[:-5], {}).get("stage") not in done]
print(len(left))
