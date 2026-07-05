#!/usr/bin/env python3
"""Discover the exact NYT Person-facet tag for each mayor, and compare the
facet count to the name-query count over a fixed 2-week window."""
import os, time, json, urllib.parse, urllib.request
from collections import Counter
KEY = os.environ["NYT_API_KEY"]
API = "https://api.nytimes.com/svc/search/v2/articlesearch.json"

def get(params):
    params = dict(params); params["api-key"] = KEY
    u = API + "?" + urllib.parse.urlencode(params)
    for a in range(5):
        try:
            return json.loads(urllib.request.urlopen(u, timeout=30).read())["response"]
        except Exception:
            time.sleep(14)
    return {"docs": [], "metadata": {"hits": -1}}

# name-query per mayor for discovery (reliable ones; bare surname for ambiguous
# still surfaces the mayor as the dominant person tag)
DISCOVER = [
    ("giuliani", '"Giuliani"', "19940101", "19940114"),
    ("bloomberg", '"Bloomberg"', "20020101", "20020114"),
    ("deblasio", '"de Blasio"', "20140101", "20140114"),
    ("adams", '"Eric Adams"', "20220101", "20220114"),
    ("mamdani", '"Mamdani"', "20260101", "20260114"),
]

facet_for = {}
for key, q, b, e in DISCOVER:
    r = get({"q": q, "begin_date": b, "end_date": e, "page": 0})
    persons = Counter()
    for d in r["docs"]:
        for kw in d.get("keywords", []):
            if kw.get("name") == "persons" or kw.get("name") == "Person":
                persons[kw["value"]] += 1
    top = persons.most_common(4)
    print(f"\n{key}: name-query hits={r['metadata']['hits']}")
    for v, c in top:
        print(f"    {c:2d}  {v!r}")
    if top:
        facet_for[key] = top[0][0]
    time.sleep(13)

print("\n\n--- facet counts vs name-query counts (same 2-wk window) ---")
for key, q, b, e in DISCOVER:
    fac = facet_for.get(key)
    if not fac:
        print(f"{key}: no facet found"); continue
    r = get({"fq": f'persons:("{fac}")', "begin_date": b, "end_date": e, "page": 0})
    print(f"{key:10s} facet={fac!r:28s} facet_hits={r['metadata']['hits']}")
    time.sleep(13)

print("\nFACETS =", json.dumps(facet_for, indent=2))
