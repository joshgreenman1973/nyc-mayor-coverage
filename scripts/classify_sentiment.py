#!/usr/bin/env python3
"""
Relevance + sentiment classifier for the mayor-coverage sample.

Reads data/sample.json (headline + lead per NYT article matching each mayor's
surname) and, in one Claude Haiku pass per batch, labels each article:
  rel: 1 if it is genuinely about that person as NYC mayor / the administration /
       the mayoral race; 0 if the surname refers to something else (Bloomberg the
       news company or L.P.; a different person named Adams; etc.)
  s:   tone toward the mayor -- positive / negative / neutral (only when rel=1)
  c:   confidence 0-1

Writes data/sentiment.json with, per mayor:
  relevance_rate   = mean(rel) over the sample  (accurate contamination measure)
  counts           = pos/neg/neutral over relevant articles
  docs             = every sampled article with its rel + sentiment (auditable)

The page multiplies each mayor's RAW surname count by relevance_rate to get the
adjusted total, and shows the tone split. See METHODOLOGY.md.

Auth: ANTHROPIC_API_KEY in env. Cost: ~1200 short items via Haiku -> well under $1.
"""
import json, os, sys, time, urllib.request, urllib.error

# data/sentiment.json (and the page + METHODOLOGY.md) come from a run on Claude Haiku 4.5
# at temperature 0. Haiku 5.5 rejects temperature, so a re-run uses structured outputs to
# pin the label format instead; update the "temperature 0" wording if you re-run.
MODEL = "claude-haiku-5-5"
KEY = os.environ.get("ANTHROPIC_API_KEY", "")
BATCH = 15
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "data")

SYSTEM = (
    "You are a classifier for a data-journalism project comparing New York City "
    "mayoral news coverage. Each item is a NYC newspaper HEADLINE + LEAD and a "
    "target MAYOR. You see ONLY the headline and lead, so judge only from those. "
    "Return TWO judgments per item:\n"
    "1) rel (is the mayor FEATURED here?): 1 if, from the headline and lead, the "
    "article is about the target NYC mayor or clearly features/references him -- "
    "his administration, appointments, decisions, statements, conduct, or the race "
    "to elect him. 0 if the mayor is NOT evident in the headline or lead (a generic "
    "news digest, a story on another topic where he isn't mentioned up top), or the "
    "matched surname refers to a DIFFERENT entity -- the media/financial company "
    "Bloomberg (Bloomberg News / L.P. / Businessweek / terminal) or a different "
    "person who shares the surname (e.g. another Adams). Do not guess about body "
    "text you cannot see.\n"
    "2) s: tone of the coverage TOWARD THE MAYOR: positive / negative / neutral. "
    "Straight factual/procedural coverage is neutral. positive = frames the mayor "
    "favorably (praise, wins, sympathetic); negative = criticism, scandal, failure, "
    "blame. Judge tone toward the mayor, not whether the news event itself is good "
    "or bad. Use neutral if rel=0.\n"
    'Reply ONLY with a JSON object {"labels": [...]}, one object per item in order: '
    '{"i": <index>, "rel": 0|1, "s": "positive|negative|neutral", "c": <0-1>}.'
)

# Structured outputs: the reply must match this schema.
LABELS_SCHEMA = {
    "type": "object",
    "properties": {"labels": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "i": {"type": "integer"},
            "rel": {"type": "integer", "enum": [0, 1]},
            "s": {"type": "string", "enum": ["positive", "negative", "neutral"]},
            "c": {"type": "number"},
        },
        "required": ["i", "rel", "s", "c"],
        "additionalProperties": False,
    }}},
    "required": ["labels"],
    "additionalProperties": False,
}


def anthropic(user):
    body = json.dumps({
        # Haiku 5.5 thinks by default and thinking counts toward max_tokens:
        # low effort, a roomy cap, and the answer read from the text blocks.
        "model": MODEL, "max_tokens": 8192,
        "output_config": {"effort": "low",
                          "format": {"type": "json_schema", "schema": LABELS_SCHEMA}},
        "system": SYSTEM, "messages": [{"role": "user", "content": user}],
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body,
        headers={"x-api-key": KEY, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                data = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (429, 529, 500, 503):
                time.sleep(4 * (attempt + 1)); continue
            sys.stderr.write(e.read().decode()[:300] + "\n"); raise
        except Exception:
            time.sleep(4 * (attempt + 1)); continue
        if data.get("stop_reason") == "refusal":
            raise RuntimeError("model declined the batch")
        return "".join(b.get("text", "") for b in data.get("content", [])
                       if b.get("type") == "text").strip()
    raise RuntimeError("anthropic retries exhausted")


def classify_batch(mayor, items):
    lines = []
    for i, d in enumerate(items):
        t = (d["headline"] + ". " + (d["lead"] or d["abstract"] or "")).strip()
        lines.append(f"[{i}] {t[:400]}")
    raw = anthropic(f"MAYOR: {mayor}\nITEMS:\n" + "\n".join(lines))
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return {o["i"]: o for o in json.loads(raw.strip())["labels"]}


def main():
    if not KEY:
        sys.exit("set ANTHROPIC_API_KEY")
    sample = json.load(open(os.path.join(DATA, "sample.json")))
    out = {"model": MODEL, "mayors": {}}
    for key, m in sample["mayors"].items():
        docs = m["docs"]
        counts = {"positive": 0, "negative": 0, "neutral": 0}
        rel_n = 0
        labeled = []
        sys.stderr.write(f"\n{m['name']}: {len(docs)} sampled\n")
        for start in range(0, len(docs), BATCH):
            batch = docs[start:start + BATCH]
            res = classify_batch(m["name"], batch)
            for i, d in enumerate(batch):
                o = res.get(i, {"rel": 1, "s": "neutral", "c": 0})
                rel = int(o.get("rel", 1))
                s = o.get("s", "neutral")
                if rel:
                    rel_n += 1
                    counts[s] = counts.get(s, 0) + 1
                labeled.append({**d, "rel": rel, "sentiment": s, "conf": o.get("c", 0)})
            sys.stderr.write(f"  {start+len(batch)}/{len(docs)}\n")
            time.sleep(0.7)
        rate = rel_n / len(docs) if docs else 0
        out["mayors"][key] = {"name": m["name"], "n": len(docs),
                              "relevant": rel_n, "relevance_rate": rate,
                              "counts": counts, "docs": labeled}
        sys.stderr.write(f"  relevance={rate:.2f}  tone={counts}\n")
    json.dump(out, open(os.path.join(DATA, "sentiment.json"), "w"), indent=2)
    print("wrote data/sentiment.json")


if __name__ == "__main__":
    main()
