#!/usr/bin/env python3
"""
Collect the full dataset for the five-mayor NYT coverage comparison.

Because the Article Search API's `fq` field-filtering (persons:, headline:) is
non-functional in the current version, and server-side person-facet counting is
unavailable, we use the plain `q` surname search (which works reliably) and
measure a per-mayor RELEVANCE RATE from a sample to correct for contamination
(Bloomberg L.P./News; "Adams" namesakes). See METHODOLOGY.md.

Writes (incrementally, so a crash keeps progress):
  data/volume.json  weekly article counts, first 185 days, per mayor
  data/sample.json  sampled articles (headline+lead+desk+relevance flag) used
                    both to compute the relevance rate and to feed sentiment

Auth: NYT_API_KEY in env. Free tier ~5 req/min, 500/day -> SLEEP between calls.
"""
import json, os, sys, time, urllib.parse, urllib.request, urllib.error
from datetime import date, timedelta

API = "https://api.nytimes.com/svc/search/v2/articlesearch.json"
KEY = os.environ.get("NYT_API_KEY", "")
SLEEP = 12.5
DAYS = 185
SAMPLE_PAGES = 4          # pages (10 docs each) per month for the sample
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "data")

MAYORS = [
    {"key": "giuliani", "name": "Rudolph Giuliani", "start": "1994-01-01",
     "q": "Giuliani", "surname": "giuliani", "tag": "Giuliani, Rudolph W"},
    {"key": "bloomberg", "name": "Michael Bloomberg", "start": "2002-01-01",
     "q": "Bloomberg", "surname": "bloomberg", "tag": "Bloomberg, Michael R"},
    {"key": "deblasio", "name": "Bill de Blasio", "start": "2014-01-01",
     "q": "\"de Blasio\"", "surname": "de blasio", "tag": "de Blasio, Bill"},
    {"key": "adams", "name": "Eric Adams", "start": "2022-01-01",
     "q": "Adams", "surname": "adams", "tag": "Adams, Eric L"},
    {"key": "mamdani", "name": "Zohran Mamdani", "start": "2026-01-01",
     "q": "Mamdani", "surname": "mamdani", "tag": "Mamdani, Zohran"},
]


def ymd(d):
    return d.strftime("%Y%m%d")


def call(params):
    p = dict(params); p["api-key"] = KEY
    u = API + "?" + urllib.parse.urlencode(p)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(u, timeout=30) as r:
                return json.loads(r.read().decode())["response"]
        except urllib.error.HTTPError as e:
            if e.code == 429:
                w = SLEEP * (attempt + 2)
                sys.stderr.write(f"    429 backoff {w:.0f}s\n"); time.sleep(w); continue
            sys.stderr.write(f"    HTTP {e.code}\n"); time.sleep(SLEEP)
        except Exception as e:
            sys.stderr.write(f"    {type(e).__name__}\n"); time.sleep(SLEEP)
    return {"docs": [], "metadata": {"hits": -1}}


def is_relevant(doc, m):
    """About this mayor if tagged with them OR surname is in the headline."""
    for kw in doc.get("keywords", []):
        if kw.get("name") in ("persons", "Person") and kw.get("value") == m["tag"]:
            return True
    hl = ((doc.get("headline") or {}).get("main") or "").lower()
    return m["surname"] in hl


def save(obj, fn):
    with open(os.path.join(DATA, fn), "w") as f:
        json.dump(obj, f, indent=2)


def main():
    if not KEY:
        sys.exit("set NYT_API_KEY")
    volume = {"days": DAYS, "generated": None, "mayors": {}}
    sample = {"sample_pages_per_month": SAMPLE_PAGES, "mayors": {}}

    for m in MAYORS:
        start = date.fromisoformat(m["start"])
        sys.stderr.write(f"\n=== {m['name']}  q={m['q']} ===\n")

        # ---- weekly volume (raw surname counts) ----
        weeks = []
        for w in range(0, DAYS, 7):
            b = start + timedelta(days=w)
            e = min(start + timedelta(days=w + 6), start + timedelta(days=DAYS - 1))
            r = call({"q": m["q"], "begin_date": ymd(b), "end_date": ymd(e), "page": 0})
            n = r["metadata"]["hits"]
            weeks.append({"week": w // 7 + 1, "begin": b.isoformat(), "count": n})
            sys.stderr.write(f"  wk{w//7+1:2d} {b} {n:4d}\n")
            time.sleep(SLEEP)
        total_raw = sum(x["count"] for x in weeks)
        volume["mayors"][m["key"]] = {"name": m["name"], "start": m["start"],
                                      "q": m["q"], "total_raw": total_raw, "weeks": weeks}
        save(volume, "volume.json")

        # ---- monthly sample (relevance + sentiment) ----
        docs = []
        for month in range(6):
            b = start + timedelta(days=month * 31)
            if (b - start).days >= DAYS:
                break
            e = min(b + timedelta(days=30), start + timedelta(days=DAYS - 1))
            for page in range(SAMPLE_PAGES):
                r = call({"q": m["q"], "begin_date": ymd(b), "end_date": ymd(e),
                          "sort": "oldest", "page": page})
                batch = r["docs"]
                if not batch:
                    break
                for d in batch:
                    docs.append({
                        "date": d.get("pub_date", "")[:10],
                        "headline": (d.get("headline") or {}).get("main", ""),
                        "abstract": d.get("abstract", ""),
                        "lead": d.get("lead_paragraph", ""),
                        "desk": d.get("news_desk", ""),
                        "material": d.get("type_of_material", ""),
                        "url": d.get("web_url", ""),
                        "relevant": is_relevant(d, m),
                    })
                time.sleep(SLEEP)
            sys.stderr.write(f"  sample month {month+1}: {len(docs)} cum\n")
        rel = sum(1 for d in docs if d["relevant"])
        rate = rel / len(docs) if docs else 0
        sample["mayors"][m["key"]] = {"name": m["name"], "n": len(docs),
                                      "relevant": rel, "relevance_rate": rate,
                                      "docs": docs}
        save(sample, "sample.json")
        sys.stderr.write(f"  RELEVANCE {rel}/{len(docs)} = {rate:.2f}\n")

    print("done: volume.json + sample.json")


if __name__ == "__main__":
    main()
