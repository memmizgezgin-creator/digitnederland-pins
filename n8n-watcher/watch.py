#!/usr/bin/env python3
"""n8n community jobs board watcher. No AI, stdlib only.
Fetches the jobs category, filters with plain keyword rules, dedupes against
seen.json and writes new relevant posts to out/new_jobs.md (or nothing).
Exit code 0 = ok. Prints STALE FEED and exits 3 if the feed looks stale."""
import json, os, re, sys, time, html, urllib.request
from datetime import datetime, timezone

BASE = "https://community.n8n.io"
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "seen.json")
OUT = os.path.join(HERE, "out")
UA = "Mozilla/5.0 (compatible; jobs-watcher/1.0)"

SKIP_TITLE = re.compile(r"looking for (work|projects|clients|opportunit)|available for (hire|work|projects)|hire me|\\bi (can )?(build|offer|provide|help)\\b|offering|my services|freelancer available|open to work", re.I)
SKIP_TEXT = re.compile(
    r"commission[- ]only|commission based|rev(enue)?[- ]?share|profit[- ]?share|equity only|unpaid|volunteer|"
    r"\bintern(ship)?\b|for (my )?portfolio|no budget|pay(ment)? (on|after) (results|sales)|performance[- ]based only|"
    r"us[- ]only|u\.s\. only|usa only|must (be|reside|live) (located )?in the (us|usa|u\.s\.)|us[- ]based only|"
    r"(?<!no )(?<!not )(?<!without )(?<!non-)\\b(on[- ]?site|in[- ]office)\\b(?! (work )?(is )?(not )?(required|needed|necessary))|(?<!no )(?<!not )\\brelocat(e|ion)\\b(?! (is )?(not )?(required|needed|necessary))", re.I)
PAY = re.compile(r"[$€£]\s?\d|\d\s?(usd|eur|gbp)|per hour|/\s?h(ou)?r|hourly|budget|paid|salary|retainer|fixed[- ]price|day rate|rate", re.I)

def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            last = e
            time.sleep(2 + 3 * i)
    raise last

def strip(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h or ""))).strip()

def main():
    st = json.load(open(STATE)) if os.path.exists(STATE) else {"seen_ids": []}
    seen = set(st.get("seen_ids", []))
    feed = get(f"{BASE}/c/jobs/13/l/latest.json?order=created&nocache={int(time.time())}")
    topics = list(feed["topic_list"]["topics"])
    more = feed["topic_list"].get("more_topics_url")
    pages = 0
    while more and pages < 4 and (not seen or min(t["id"] for t in topics) > max(seen - {941})):
        more = more.replace("/l/latest?", "/l/latest.json?") if "/l/latest?" in more else more
        url = more if more.startswith("http") else BASE + more
        if ".json" not in url.split("?")[0]:
            url = url.replace("?", ".json?", 1)
        nxt = get(url)
        topics += nxt["topic_list"]["topics"]
        more = nxt["topic_list"].get("more_topics_url")
        pages += 1
    ids = [t["id"] for t in topics if t["id"] != 941]
    if not ids:
        print("STALE FEED (empty)"); return 3
    max_seen = max([i for i in seen if i != 941] or [0])
    if max(ids) < max_seen:
        print(f"STALE FEED max {max(ids)} < seen {max_seen}"); return 3
    new = [t for t in topics if t["id"] not in seen and t["id"] != 941 and not t.get("pinned")]
    hits, checked = [], []
    for t in sorted(new, key=lambda x: x["id"]):
        tid = t["id"]
        try:
            d = get(f"{BASE}/t/{tid}.json")
            first = strip(d["post_stream"]["posts"][0]["cooked"])
        except Exception as e:
            print(f"fetch fail {tid}: {e}")  # not marked seen, retry next run
            continue
        checked.append(tid)
        title = t["title"]
        blob = f"{title} {first}"
        if SKIP_TITLE.search(title) or SKIP_TEXT.search(blob):
            continue
        pay = PAY.search(first)
        snippet = first[:400] + ("..." if len(first) > 400 else "")
        hits.append((tid, title, bool(pay), snippet, t.get("created_at", "")))
    os.makedirs(OUT, exist_ok=True)
    mp = os.path.join(OUT, "new_jobs.md")
    if os.path.exists(mp):
        os.remove(mp)
    if hits:
        lines = []
        for tid, title, pay, snip, created in hits:
            lines.append(f"### {title}\n{BASE}/t/{tid}\n\nPosted: {created}\nPay mentioned: {'yes' if pay else 'not stated'}\n\n> {snip}\n")
        open(mp, "w").write("\n".join(lines))
    st["seen_ids"] = sorted(seen | set(checked), reverse=True)
    st["last_run_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    st["last_run_note"] = f"max feed id {max(ids)}, new {len(checked)}, relevant {len(hits)}"
    json.dump(st, open(STATE, "w"), indent=2)
    print(st["last_run_note"])
    print(f"::set-output name=count::{len(hits)}") if False else None
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"count={len(hits)}\n")
    return 0

if __name__ == "__main__":
    sys.exit(main())
