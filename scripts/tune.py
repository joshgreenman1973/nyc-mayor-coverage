#!/usr/bin/env python3
"""Tune per-mayor queries: run candidates over a fixed window, show hits+samples."""
import sys, time, json, urllib.parse, urllib.request, os
KEY = os.environ["NYT_API_KEY"]
API = "https://api.nytimes.com/svc/search/v2/articlesearch.json"

def probe(q, b, e):
    u = API + "?" + urllib.parse.urlencode(
        {"q": q, "begin_date": b, "end_date": e, "sort": "oldest",
         "page": 0, "api-key": KEY})
    for a in range(5):
        try:
            r = json.loads(urllib.request.urlopen(u, timeout=30).read())
            m = r["response"]
            print(f"\n  q={q!r}  {b}..{e}  ->  {m['metadata']['hits']} hits")
            for d in m["docs"][:6]:
                hl = (d.get('headline') or {}).get('main','')
                print(f"    [{d.get('pub_date','')[:10]}] ({d.get('news_desk','')}) {hl}")
            return
        except Exception as ex:
            time.sleep(14)
    print(f"  q={q!r} FAILED")

# (mayor, window_begin, window_end, [candidate queries])
TESTS = [
    ("Giuliani", "19940101", "19940114", ['"Giuliani"']),
    ("Bloomberg", "20020101", "20020114",
     ['"Bloomberg"', '"Mayor Bloomberg" OR "Michael Bloomberg"']),
    ("de Blasio", "20140101", "20140114", ['"de Blasio"']),
    ("Adams", "20220101", "20220114",
     ['"Adams"', '"Mayor Adams" OR "Eric Adams"']),
    ("Mamdani", "20260101", "20260114", ['"Mamdani"']),
]
for name, b, e, qs in TESTS:
    print(f"\n===== {name} =====")
    for q in qs:
        probe(q, b, e)
        time.sleep(13)
