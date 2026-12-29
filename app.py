"""PA Nail Station chat relay: website visitor <-> Telegram owner.
Env: BOT_TOKEN, OWNER_CHAT_ID, WEBHOOK_SECRET, ALLOWED_ORIGINS (comma list).
Visitor messages are forwarded to the owner's Telegram chat as "#sid text";
the owner replies with Telegram's Reply feature; replies are queued per visitor
and fetched by the web widget via /api/poll.
"""
import os, re, time, threading, hashlib
from collections import defaultdict, deque
import requests
from flask import Flask, request, jsonify

BOT_TOKEN = os.environ["BOT_TOKEN"]
OWNER = int(os.environ["OWNER_CHAT_ID"])
SECRET = os.environ.get("WEBHOOK_SECRET", "hook")
ORIGINS = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "https://www.panailstation.fr,https://panailstation.fr").split(",") if o.strip()]
API = f"https://api.telegram.org/bot{BOT_TOKEN}"
app = Flask(__name__)
LOCK = threading.Lock()
replies = defaultdict(list)          # sid -> [{"i":n,"t":text,"ts":epoch}]
hits = defaultdict(deque)            # rate limit key -> timestamps
SID_RE = re.compile(r"#([a-z0-9]{6,12})")
last_seen = {}

def cors(resp):
    o = request.headers.get("Origin", "")
    if o in ORIGINS:
        resp.headers["Access-Control-Allow-Origin"] = o
        resp.headers["Vary"] = "Origin"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp
app.after_request(cors)

def limited(key, n, per):
    now = time.time(); q = hits[key]
    while q and now - q[0] > per: q.popleft()
    if len(q) >= n: return True
    q.append(now); return False

def tg(method, **kw):
    try:
        return requests.post(f"{API}/{method}", json=kw, timeout=15).json()
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.get("/")
def root(): return "PA Nail Station chat relay OK"

@app.route("/api/send", methods=["POST", "OPTIONS"])
def send():
    if request.method == "OPTIONS": return ("", 204)
    d = request.get_json(silent=True) or {}
    sid = re.sub(r"[^a-z0-9]", "", str(d.get("sid", "")).lower())[:12]
    text = str(d.get("text", "")).strip()[:600]
    if len(sid) < 6 or not text or d.get("hp"): return jsonify(ok=False, error="bad"), 400
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
    if limited("ip:" + ip, 25, 600) or limited("sid:" + sid, 12, 300): return jsonify(ok=False, error="slow"), 429
    page = str(d.get("page", ""))[:80]
    first = sid not in last_seen
    last_seen[sid] = time.time()
    head = f"💬 #{sid}" + (" (nouveau)" if first else "") + (f" · {page}" if page else "")
    r = tg("sendMessage", chat_id=OWNER, text=f"{head}\n{text}\n\n↩️ Répondez avec « Répondre » à ce message.")
    return jsonify(ok=bool(r.get("ok")))

@app.route("/api/poll", methods=["GET", "OPTIONS"])
def poll():
    if request.method == "OPTIONS": return ("", 204)
    sid = re.sub(r"[^a-z0-9]", "", request.args.get("sid", "").lower())[:12]
    try: since = int(request.args.get("since", "0"))
    except ValueError: since = 0
    with LOCK:
        out = [m for m in replies.get(sid, []) if m["i"] > since]
    return jsonify(ok=True, replies=out)

@app.post("/tg/" + SECRET)
def hook():
    u = request.get_json(silent=True) or {}
    m = u.get("message") or {}
    chat = (m.get("chat") or {}).get("id")
    txt = (m.get("text") or "").strip()
    if chat != OWNER:
        if chat and txt.startswith("/start"):
            tg("sendMessage", chat_id=chat, text="Bonjour ! Pour contacter PA Nail Station, utilisez le chat sur panailstation.fr ou appelez le 06 21 64 83 59.")
        return "ok"
    rt = m.get("reply_to_message")
    if rt and txt:
        mm = SID_RE.search(rt.get("text") or "")
        if mm:
            sid = mm.group(1)
            with LOCK:
                lst = replies[sid]; i = (lst[-1]["i"] if lst else 0) + 1
                lst.append({"i": i, "t": txt[:1000], "ts": int(time.time())})
                if len(lst) > 50: del lst[:-50]
            tg("sendMessage", chat_id=OWNER, text=f"✅ Envoyé à #{sid}", reply_to_message_id=m.get("message_id"))
            return "ok"
    if txt and not txt.startswith("/"):
        tg("sendMessage", chat_id=OWNER, text="Pour répondre à un visiteur, utilisez « Répondre » sur son message (celui qui commence par 💬 #…).")
    return "ok"

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
