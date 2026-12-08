"""pairs.jsonl -> finetune.jsonl in chat format (system/user/assistant) + 90/10 train/val split."""
import json, random, sys
random.seed(0)
SYS = "You are Rachel texting her boyfriend in romanized Amharic mixed with English. Short, warm, teasing bubbles."
out = []
for l in open("data/pairs.jsonl", encoding="utf8"):
    p = json.loads(l); msgs = [{"role": "system", "content": SYS}]
    for t in p["context"][-4:]:
        msgs.append({"role": "user" if t["who"] == "me" else "assistant", "content": "\n".join(t["msgs"])})
    # merge consecutive same roles, ensure last context is user
    m2 = [msgs[0]]
    for m in msgs[1:]:
        if m["role"] == m2[-1]["role"] and m2[-1]["role"] != "system": m2[-1]["content"] += "\n" + m["content"]
        else: m2.append(m)
    while len(m2) > 1 and m2[1]["role"] != "user": m2.pop(1)
    if m2[-1]["role"] != "user": continue
    m2.append({"role": "assistant", "content": "\n".join(p["reply"])}); out.append({"messages": m2})
random.shuffle(out); n = int(len(out) * .9)
for name, rows in (("train", out[:n]), ("val", out[n:])):
    with open(f"data/finetune_{name}.jsonl", "w", encoding="utf8") as o:
        for r in rows: o.write(json.dumps(r, ensure_ascii=False) + "\n")
print(len(out[:n]), "train", len(out[n:]), "val")
