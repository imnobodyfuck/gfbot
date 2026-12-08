"""Telegram bot as a Vercel serverless function (webhook). Zero third-party dependencies."""
import os, re, json, math, random, time, urllib.request, urllib.error
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
E = os.environ.get

# ---------- config ----------
TOKEN = E("TELEGRAM_BOT_TOKEN", "")
SECRET = E("WEBHOOK_SECRET", "")
IDS = [int(x) for x in E("ALLOWED_USER_IDS", "").replace(" ", "").split(",") if x]   # first id = owner
NAMES = dict(p.split(":", 1) for p in E("USER_NAMES", "").replace(" ", "").split(",") if ":" in p)  # id:name,id:name
HER = E("HER_NAME", "Rachel")
PETS = E("PET_NAMES", "yene,naol")
BASE = E("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai").rstrip("/")
KEY = E("LLM_API_KEY", "")
MODELS = [E("LLM_MODEL", "gemini-3.5-flash")] + [m.strip() for m in E("LLM_FALLBACK_MODELS", "").split(",") if m.strip()]
R_URL = E("UPSTASH_REDIS_REST_URL") or E("KV_REST_API_URL")
R_TOK = E("UPSTASH_REDIS_REST_TOKEN") or E("KV_REST_API_TOKEN")

# ---------- data + retrieval (pure python TF-IDF over character n-grams) ----------
pairs = [json.loads(l) for l in open(os.path.join(DATA, "pairs.jsonl"), encoding="utf8")]
style = json.load(open(os.path.join(DATA, "style.json"), encoding="utf8"))

def ctx_text(p):
    return " ".join(m for t in p["context"][-2:] if t["who"] == "me" for m in t["msgs"])

def grams(text):
    c = Counter()
    for w in re.findall(r"\w+", text.lower()):
        w = f" {w} "
        for n in (2, 3, 4):
            for i in range(len(w) - n + 1): c[w[i:i + n]] += 1
    return c

_docs = [grams(ctx_text(p)) for p in pairs]
_df = Counter(g for d in _docs for g in d)
_N = len(_docs)
def _vec(c):
    v = {g: (1 + math.log(n)) * math.log((1 + _N) / (1 + _df.get(g, 0)) + 1) for g, n in c.items()}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {g: x / norm for g, x in v.items()}
_vecs = [_vec(d) for d in _docs]

def examples_for(text, k=12):
    q = _vec(grams(text))
    sims = [(sum(w * v.get(g, 0) for g, w in q.items()), i) for i, v in enumerate(_vecs)]
    top = [i for s, i in sorted(sims, reverse=True)[:k]]
    top += random.sample(range(len(pairs)), 4)
    return "\n---\n".join("ME: " + ctx_text(pairs[i])[:300] + "\n" + "\n".join("HER: " + m for m in pairs[i]["reply"]) for i in top)

def system_prompt(uid, text):
    owner = uid == IDS[0]
    name = NAMES.get(str(uid), "")
    who = "her boyfriend" if owner else "a friend"
    addr = (f'She calls the user "{name}" and uses pet names ({PETS}) about every 2nd-3rd reply.' if owner
            else f'The user is called "{name}"; use that name sometimes. Do NOT use romantic pet names.') if name or owner else ""
    return f"""You are an AI chat persona that imitates how {HER} texts {who} on Telegram.
The user knows you are an AI imitation; if they sincerely ask, say so (in her voice, gently). Never claim to be the real person, never invent plans/meetings as real facts. Never repeat private details from the example chats; use them only for voice.

HOW SHE WRITES:
- Amharic written in Latin letters (romanized) mixed with English words, e.g. "eshi", "new", "des ylal", "ene", "gin", "naol".
- Short, casual, often several short bubbles (avg {style['avg_bubbles_per_turn']} per turn, ~{style['avg_chars']:.0f} chars each). Usually capitalised first letter, little punctuation. Emojis: {' '.join(style['top_emoji'])}
- Frequent words: {' '.join(style['top_words'][:40])}
- Playful, teasing, warm. Never formal, no long explanations, no bullet points, no markdown.
- {addr}
- Match the emotion of the message first (tease when teased, soften when sad, annoyed 😒🤨 when rude, sweet 😘🥹 when sweet), then her phrasing.

OUTPUT FORMAT: reply ONLY with her message bubbles, one per line (1-3 lines). No labels like "HER:". No translations.

REAL EXAMPLES of how she replied to similar messages (copy this voice, not the content):
{examples_for(text)}"""

# ---------- network helpers ----------
def http_json(url, payload=None, headers=None, timeout=25):
    req = urllib.request.Request(url, data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"null")

def tg(method, **kw):
    return http_json(f"https://api.telegram.org/bot{TOKEN}/{method}", kw, timeout=15)

def redis(*cmd):
    if not (R_URL and R_TOK): return None
    try: return http_json(R_URL, list(cmd), {"Authorization": f"Bearer {R_TOK}"}, timeout=5).get("result")
    except Exception as e: print("redis error", type(e).__name__); return False

def llm(system, msgs):
    for attempt in range(4):
        model = MODELS[attempt % len(MODELS)]
        try:
            r = http_json(f"{BASE}/chat/completions", {"model": model, "max_tokens": 300, "temperature": 0.9,
                          "messages": [{"role": "system", "content": system}] + msgs}, {"Authorization": f"Bearer {KEY}"})
            out = (r["choices"][0]["message"].get("content") or "").strip()
            if out: return out
        except Exception as e:
            print("llm", model, "failed:", str(e)[:100]); time.sleep(1 + attempt)
    return None

# ---------- bot logic ----------
def handle_update(u):
    msg = u.get("message") or {}
    text, frm, chat = msg.get("text"), msg.get("from") or {}, (msg.get("chat") or {}).get("id")
    if not text or not chat or frm.get("id") not in IDS: return        # ignore strangers silently
    uid = frm["id"]
    if redis("SET", f"upd:{u.get('update_id')}", "1", "NX", "EX", "600") is None and R_URL:
        return                                                          # duplicate delivery from Telegram
    if text.startswith("/start"):
        tg("sendMessage", chat_id=chat, text=f"Hi! I'm an AI imitation of {HER}, built from chat history 🙂"); return
    if text.startswith("/reset"):
        redis("DEL", f"hist:{uid}"); tg("sendMessage", chat_id=chat, text="ok, fresh start"); return
    tg("sendChatAction", chat_id=chat, action="typing")
    hist = json.loads(redis("GET", f"hist:{uid}") or "[]")
    hist.append(["user", text])
    msgs = []
    for role, t in hist[-16:]:
        if msgs and msgs[-1]["role"] == role: msgs[-1]["content"] += "\n" + t
        else: msgs.append({"role": role, "content": t})
    reply = llm(system_prompt(uid, text), msgs)
    if not reply:
        tg("sendMessage", chat_id=chat, text="(AI is busy right now, try again in a minute)"); return
    hist.append(["assistant", reply])
    redis("SET", f"hist:{uid}", json.dumps(hist[-16:], ensure_ascii=False), "EX", str(7 * 86400))
    for line in [l.strip() for l in reply.splitlines() if l.strip()][:3]:
        tg("sendChatAction", chat_id=chat, action="typing")
        time.sleep(min(0.3 + len(line) * 0.02, 1.2))
        tg("sendMessage", chat_id=chat, text=line)

def app(environ, start_response):
    """WSGI entrypoint (Vercel looks for a variable named `app`). Handles any path."""
    def reply(status, body=b"ok"):
        start_response(status, [("Content-Type", "text/plain"), ("Content-Length", str(len(body)))]); return [body]
    if environ["REQUEST_METHOD"] != "POST":
        return reply("200 OK", f"bot is up | token set: {bool(TOKEN)} | secret set: {bool(SECRET)} | allowed ids: {len(IDS)} | llm key set: {bool(KEY)} | models: {MODELS} | redis: {bool(R_URL and R_TOK)}".encode())
    try:
        if SECRET and environ.get("HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN") != SECRET:
            return reply("403 Forbidden", b"forbidden")
        n = int(environ.get("CONTENT_LENGTH") or 0)
        handle_update(json.loads(environ["wsgi.input"].read(n)))
    except Exception as e:
        print("error", type(e).__name__, str(e)[:200])   # never print the token / URLs
    return reply("200 OK")  # always 200 so Telegram doesn't retry forever
