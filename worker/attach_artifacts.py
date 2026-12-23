"""Record the GitHub Actions artifact ids of today's previews into state/ready.json so the
Apps Script control plane can copy them to the owner's private Drive folder.

The artifacts list is eventually consistent: an artifact uploaded seconds earlier can be missing from it
(Dec 23: CX-026_16x9_v1 was uploaded last and left out, so the approval email failed with "artifact undefined").
So ask again, up to about a minute, until every preview file of this run is listed."""
import json, os, sys, time, urllib.request
run_id = sys.argv[1]
expected = set(sys.argv[2:])   # artifact names this run uploaded (optional)

def list_artifacts():
    req = urllib.request.Request(f"https://api.github.com/repos/{os.environ['REPO']}/actions/runs/{run_id}/artifacts?per_page=100",
                                 headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"})
    return json.load(urllib.request.urlopen(req))["artifacts"]

arts = list_artifacts()
for _ in range(12):
    missing = expected - {x["name"] for x in arts}
    if not missing: break
    print("waiting for artifacts to be listed:", ", ".join(sorted(missing)))
    time.sleep(5)
    arts = list_artifacts()

p = "state/ready.json"
ready = json.load(open(p)) if os.path.exists(p) else {"stories": []}
for st in ready["stories"]:
    for a in ("16x9", "9x16"):
        name = f"{st['story_id']}_{a}_{st['version']}"
        hit = [x for x in arts if x["name"] == name]
        if hit: st["artifacts"][a] = hit[0]["id"]
json.dump(ready, open(p, "w"), indent=2, ensure_ascii=False)
