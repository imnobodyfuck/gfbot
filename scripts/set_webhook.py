"""python scripts/set_webhook.py https://YOUR-APP.vercel.app   (reads .env; tells Telegram where to send messages)"""
import os, sys, json, urllib.request
for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"), encoding="utf8"):
    if "=" in l and not l.lstrip().startswith("#"):
        k, v = l.strip().split("=", 1); os.environ.setdefault(k, v)
url = sys.argv[1].rstrip("/") + "/api/webhook"
body = json.dumps({"url": url, "secret_token": os.environ["WEBHOOK_SECRET"], "allowed_updates": ["message"],
                   "drop_pending_updates": True}).encode()
r = urllib.request.Request(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/setWebhook",
                           data=body, headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(r).read().decode())
