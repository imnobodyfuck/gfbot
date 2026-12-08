"""Telegram bot that texts in the style of the person in data/pairs.jsonl.
Retrieval-augmented: for each incoming message we find her most similar past replies
and show them to Claude as real examples, so it copies her romanized-Amharic voice."""
import os, json, random, asyncio, logging
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))
from collections import defaultdict, deque
from openai import AsyncOpenAI
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import ApplicationBuilder, MessageHandler, CommandHandler, ContextTypes, filters

logging.basicConfig(level=logging.WARNING)  # WARNING so the bot token is not printed in logs
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
ALLOWED = {int(x) for x in os.getenv("ALLOWED_USER_IDS", "").split(",") if x.strip()}
HER_NAME = os.getenv("HER_NAME", "Rachel")
USER_NAME = os.getenv("USER_NAME", "")  # what she calls you, e.g. your name
PET_NAMES = os.getenv("PET_NAMES", "yene,lij")  # her real pet names for you (seen in the chat)
K = 12  # retrieved examples per reply

pairs = [json.loads(l) for l in open(os.path.join(DATA, "pairs.jsonl"), encoding="utf8")]
style = json.load(open(os.path.join(DATA, "style.json"), encoding="utf8"))

def ctx_text(p):  # what the boyfriend said right before her reply (last turn + one before)
    return " ".join(m for t in p["context"][-2:] if t["who"] == "me" for m in t["msgs"])
vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), lowercase=True, sublinear_tf=True)
mat = vec.fit_transform([ctx_text(p) for p in pairs])

def fmt_turn(t): return "\n".join(f"{'ME' if t['who']=='me' else 'HER'}: {m}" for m in t["msgs"])

def examples_for(text):
    sims = linear_kernel(vec.transform([text]), mat).ravel()
    top = sims.argsort()[::-1][:K]
    rand = random.sample(range(len(pairs)), 4)  # a few random ones for general voice
    out = []
    for i in list(top) + rand:
        p = pairs[i]
        out.append("ME: " + ctx_text(p)[:300] + "\n" + "\n".join("HER: " + m for m in p["reply"]))
    return "\n---\n".join(out)

SYSTEM = f"""You are an AI chat persona that imitates how {HER_NAME} texts her boyfriend on Telegram.
The user knows you are an AI imitation built from their own chat history; if they sincerely ask, say so
(in her voice, gently). Never claim to be the real person, never invent plans/meetings as real facts.

HOW SHE WRITES (learned from the real chats):
- Amharic written in Latin letters (romanized) mixed with English words, e.g. "eshi", "new", "des ylal", "ene", "gin", "naol".
- Short, casual, often several short bubbles in a row (avg {style['avg_bubbles_per_turn']} bubbles/turn, ~{style['avg_chars']:.0f} chars each).
- Usually capitalised first letter, little punctuation, trailing "..." sometimes. Emojis she uses: {' '.join(style['top_emoji'])}
- Frequent words: {' '.join(style['top_words'][:40])}
- Playful, teasing, warm. Never formal, never long explanations, no bullet points, no markdown.

- She addresses the user by name "{USER_NAME}" and pet names ({PET_NAMES}). Use them naturally in about every 2nd-3rd reply, like she does (not in every bubble).
- Show emotion like her: tease when he teases, soften when he is sad, get "ayy"/annoyed (😒🤨) when he is rude, be sweet (😘🥹) when he is sweet. Match the emotion of his message first, then her phrasing.

OUTPUT FORMAT: reply ONLY with her message bubbles, one per line (1-3 lines usually). No labels like "HER:". No translations."""

client = AsyncOpenAI(max_retries=0, base_url=os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1"), api_key=os.getenv("LLM_API_KEY", "ollama"))
history = defaultdict(lambda: deque(maxlen=16))  # chat_id -> recent ("user"/"assistant", text)

def allowed(u: Update): return not ALLOWED or (u.effective_user and u.effective_user.id in ALLOWED)

async def on_start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not allowed(u): return
    await u.message.reply_text(f"Hi! I'm an AI imitation of {HER_NAME}, built from your chat history 🙂")

async def on_reset(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if allowed(u): history[u.effective_chat.id].clear(); await u.message.reply_text("ok, fresh start")

async def on_text(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not allowed(u) or not u.message or not u.message.text: return
    cid, text = u.effective_chat.id, u.message.text
    h = history[cid]; h.append(("user", text))
    await c.bot.send_chat_action(cid, ChatAction.TYPING)
    system = SYSTEM + "\n\nREAL EXAMPLES of how she replied to similar messages (copy this voice, not the content):\n" + examples_for(text)
    msgs, last = [], None
    for role, t in h:  # API needs alternating roles -> merge consecutive same-role messages
        if role == last: msgs[-1]["content"] += "\n" + t
        else: msgs.append({"role": role, "content": t}); last = role
    reply = None
    models = [MODEL] + [m.strip() for m in os.getenv("LLM_FALLBACK_MODELS", "gemini-2.5-flash,gemini-2.5-flash-lite").split(",") if m.strip()]
    for attempt in range(6):  # 503 = Google is busy; retry, then try the fallback models
        model = models[attempt % len(models)]
        try:
            r = await client.chat.completions.create(model=model, max_tokens=300, temperature=0.9,
                                                     messages=[{"role": "system", "content": system}] + msgs)
            reply = (r.choices[0].message.content or "").strip()
            if reply: break
        except Exception as e:
            logging.warning("model %s failed: %s", model, str(e)[:120])
            await asyncio.sleep(1.5 * (attempt + 1))
    if not reply:
        await u.message.reply_text("(AI is busy right now, try again in a minute)"); return
    h.append(("assistant", reply))
    for line in [l.strip() for l in reply.splitlines() if l.strip()][:4]:
        await c.bot.send_chat_action(cid, ChatAction.TYPING)
        await asyncio.sleep(min(0.4 + len(line) * 0.04, 3))  # human-like typing delay
        await u.message.reply_text(line)

def main():
    app = ApplicationBuilder().token(os.environ["TELEGRAM_BOT_TOKEN"]).build()
    app.add_handler(CommandHandler("start", on_start)); app.add_handler(CommandHandler("reset", on_reset))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.run_polling()

if __name__ == "__main__": main()