"""Parse a Telegram Desktop HTML export into a clean messages.jsonl.
usage: python3 -I parse_export.py <ChatExport dir> <out.jsonl>"""
import sys, json, glob, re, os
from bs4 import BeautifulSoup

src, out = sys.argv[1], sys.argv[2]
files = sorted(glob.glob(os.path.join(src, "messages*.html")),
               key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)) or 1))
rows, last_from = [], None
for f in files:
    soup = BeautifulSoup(open(f, encoding="utf8"), "html.parser")
    for m in soup.select("div.message.default"):
        fn = m.select_one(".from_name")
        sender = fn.get_text(strip=True) if fn else last_from  # "joined" msgs omit name
        last_from = sender
        d = m.select_one(".date.details")
        t = m.select_one(".text")
        text = t.get_text("\n", strip=True) if t else ""
        media = m.select_one(".media_wrap")
        kind = None
        if media:
            kind = (media.select_one(".title") or media).get_text(" ", strip=True)[:30]
        rows.append({"id": m.get("id"), "ts": d.get("title") if d else None,
                     "from": sender, "text": text, "media": kind})
with open(out, "w", encoding="utf8") as o:
    for r in rows:
        o.write(json.dumps(r, ensure_ascii=False) + "\n")
print(len(rows), "messages ->", out)
