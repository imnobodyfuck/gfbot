"""messages.jsonl -> pairs.jsonl (context -> her reply) + style.json (stats for the prompt).
usage: python3 -I scripts/build_dataset.py data/messages.jsonl data/ --her rachel"""
import sys, json, re, os, argparse, collections
from datetime import datetime

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("outdir")
ap.add_argument("--her", default="rachel"); ap.add_argument("--gap-min", type=int, default=5)
ap.add_argument("--ctx", type=int, default=6)
a = ap.parse_args()

def ts(s):
    try: return datetime.strptime(s.split(" UTC")[0], "%d.%m.%Y %H:%M:%S")
    except Exception: return None

rows = [json.loads(l) for l in open(a.src, encoding="utf8")]
rows = [r for r in rows if r["text"].strip()]
# group consecutive messages by the same sender within gap -> one "turn" (list of bubbles)
turns = []
for r in rows:
    who = "her" if r["from"].strip().lower().startswith(a.her.lower()) else "me"
    t = ts(r["ts"]) if r["ts"] else None
    if turns and turns[-1]["who"] == who and t and turns[-1]["t"] and (t - turns[-1]["t"]).total_seconds() < a.gap_min * 60:
        turns[-1]["msgs"].append(r["text"].strip()); turns[-1]["t"] = t
    else:
        turns.append({"who": who, "msgs": [r["text"].strip()], "t": t})

pairs = []
for i, t in enumerate(turns):
    if t["who"] != "her" or i == 0 or turns[i-1]["who"] != "me": continue
    ctx = [{"who": x["who"], "msgs": x["msgs"]} for x in turns[max(0, i - a.ctx):i]]
    pairs.append({"context": ctx, "reply": t["msgs"]})

os.makedirs(a.outdir, exist_ok=True)
with open(os.path.join(a.outdir, "pairs.jsonl"), "w", encoding="utf8") as o:
    for p in pairs: o.write(json.dumps(p, ensure_ascii=False) + "\n")

# style stats from her bubbles
her = [m for t in turns if t["who"] == "her" for m in t["msgs"]]
words = collections.Counter(w for m in her for w in re.findall(r"[a-zA-Z']+", m.lower()))
emoji = collections.Counter(c for m in her for c in m if ord(c) > 0x1F000)
style = {
  "bubbles": len(her), "turns": sum(t["who"]=="her" for t in turns), "pairs": len(pairs),
  "avg_chars": round(sum(map(len, her))/max(1,len(her)), 1),
  "avg_bubbles_per_turn": round(len(her)/max(1,sum(t["who"]=="her" for t in turns)), 2),
  "pct_all_lowercase_start": round(sum(m[:1].islower() for m in her)/max(1,len(her))*100),
  "top_words": [w for w, _ in words.most_common(60)],
  "top_emoji": [e for e, _ in emoji.most_common(10)],
}
json.dump(style, open(os.path.join(a.outdir, "style.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in style.items() if k != "top_words"}, ensure_ascii=False))
print("top words:", " ".join(style["top_words"][:40]))
