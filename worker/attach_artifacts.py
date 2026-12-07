"""Record the GitHub Actions artifact ids of today's previews into state/ready.json so the
Apps Script control plane can copy them to the owner's private Drive folder."""
import json, os, sys, urllib.request
run_id = sys.argv[1]
req = urllib.request.Request(f"https://api.github.com/repos/{os.environ['REPO']}/actions/runs/{run_id}/artifacts",
                             headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"})
arts = json.load(urllib.request.urlopen(req))["artifacts"]
p = "state/ready.json"
ready = json.load(open(p)) if os.path.exists(p) else {"stories": []}
for st in ready["stories"]:
    for a in ("16x9", "9x16"):
        name = f"{st['story_id']}_{a}_{st['version']}"
        hit = [x for x in arts if x["name"] == name]
        if hit: st["artifacts"][a] = hit[0]["id"]
json.dump(ready, open(p, "w"), indent=2, ensure_ascii=False)
