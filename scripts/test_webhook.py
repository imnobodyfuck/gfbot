import os, json, urllib.request, urllib.error
for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"), encoding="utf8"):
    if "=" in l and not l.lstrip().startswith("#"):
        k, v = l.strip().split("=", 1); os.environ.setdefault(k, v)
uid = int(os.environ["ALLOWED_USER_IDS"].split(",")[0])
body = json.dumps({"update_id": 987654, "message": {"text": "/start", "from": {"id": uid}, "chat": {"id": uid}}}).encode()
r = urllib.request.Request("https://gfbot-rho.vercel.app/api/webhook", data=body, method="POST",
    headers={"Content-Type": "application/json", "X-Telegram-Bot-Api-Secret-Token": os.environ["WEBHOOK_SECRET"]})
try: print("status", urllib.request.urlopen(r, timeout=60).status)
except urllib.error.HTTPError as e: print("status", e.code, e.read()[:200])