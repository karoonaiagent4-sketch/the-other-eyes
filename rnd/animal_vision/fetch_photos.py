"""Fetch free, commercial-use photo candidates for an animal-vision episode.
Sources: Openverse (license_type=commercial) and Wikimedia Commons (all free licences, no NC).
Writes rnd/animal_vision/out/<query-slug>/NN.jpg plus credits.json with licence + author + source URL."""
import json, os, re, sys, time, urllib.parse, urllib.request
UA = {"User-Agent": "TheOtherEyesBot/1.0 (educational shorts; github.com/karoonaiagent4-sketch/the-other-eyes)"}
OUT = os.path.join(os.path.dirname(__file__), "out2")
QUERIES = json.load(open(os.path.join(os.path.dirname(__file__), "queries.json")))
def get(url, raw=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        b = r.read()
    return b if raw else json.loads(b)
def commons(q, n):
    p = {"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": n * 2,
         "gsrsearch": f"{q} filetype:bitmap", "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 1280}
    d = get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(p))
    res = []
    for pg in sorted(d.get("query", {}).get("pages", {}).values(), key=lambda x: x.get("index", 0)):
        ii = pg["imageinfo"][0]; m = ii.get("extmetadata", {})
        lic = m.get("LicenseShortName", {}).get("value", "")
        if "NC" in lic.upper() or ii.get("width", 0) < 1000: continue
        res.append({"src": "commons", "url": ii.get("thumburl") or ii["url"], "page": ii.get("descriptionurl"),
                    "license": lic, "author": re.sub("<[^>]+>", "", m.get("Artist", {}).get("value", ""))[:120],
                    "title": pg["title"]})
    return res[:n]
def openverse(q, n):
    p = {"q": q, "license_type": "commercial", "page_size": n, "mature": "false"}
    d = get("https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(p))
    return [{"src": "openverse", "url": r["url"], "page": r.get("foreign_landing_url"), "license": f'{r["license"]} {r.get("license_version","")}',
             "author": r.get("creator") or "", "title": r.get("title") or ""} for r in d.get("results", [])]
credits = {}
for q in QUERIES:
    slug = re.sub(r"[^a-z0-9]+", "-", q.lower()).strip("-"); d = os.path.join(OUT, slug); os.makedirs(d, exist_ok=True)
    cands = []
    for fn in (openverse, commons):
        try: cands += fn(q, 5)
        except Exception as e: print("WARN", fn.__name__, q, e)
    for i, c in enumerate(cands):
        try:
            time.sleep(1.5); open(os.path.join(d, f"{i:02d}.jpg"), "wb").write(get(c["url"], raw=True)); credits[f"{slug}/{i:02d}.jpg"] = c
        except Exception as e: print("WARN dl", c["url"], e)
    print(q, len(cands))
json.dump(credits, open(os.path.join(OUT, "credits.json"), "w"), indent=1, ensure_ascii=False)
