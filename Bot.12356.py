import io, json, os, random, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
import requests

# Kalitlar Render > Environment bo'limidan olinadi
MANAGER_TOKEN = os.environ[""]
GEMINI_KEY = [""]
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))  # 0 = hamma foydalana oladi
MODEL = "gemini-flash-latest"
DB_FILE = "bots.json"

lock = threading.Lock()
bots = {}     # bot_id -> {token, owner, username, prompt}
waiting = {}  # owner_id -> bot_id

if os.path.exists(DB_FILE):
    with open(DB_FILE, encoding="utf-8") as f:
        bots = json.load(f)


def save():
    with lock:
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(bots, f, ensure_ascii=False, indent=2)


def api(token, method, files=None, **params):
    url = f"https://api.telegram.org/bot{token}/{method}"
    if files:
        r = requests.post(url, data=params, files=files, timeout=70)
    else:
        r = requests.post(url, json=params, timeout=70)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", "Telegram xatosi"))
    return data["result"]


def send(token, chat_id, text):
    for i in range(0, len(text), 4000):
        api(token, "sendMessage", chat_id=chat_id, text=text[i:i + 4000])


def gemini(system, text):
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}]}
    error = "Gemini javob bermadi"
    for attempt, model in enumerate([MODEL, MODEL, "gemini-flash-lite-latest",
                                     "gemini-flash-lite-latest"]):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            data = requests.post(url, json=body, headers={"x-goog-api-key": GEMINI_KEY},
                                 timeout=60).json()
        except (requests.RequestException, ValueError):
            data = {}
        if "candidates" in data:
            parts = data["candidates"][0].get("content", {}).get("parts", [])
            return "".join(p.get("text", "") for p in parts) or "Javob topilmadi."
        error = data.get("error", {}).get("message", error)
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(error)


def guest(token, msg, prompt):
    text = msg.get("text")
    if not text:
        return
    try:
        answer = gemini(prompt, text)[:4096]
    except Exception as e:
        print("Gemini xatosi:", e)
        answer = "Hozir javob bera olmadim."
    api(token, "answerGuestQuery", guest_query_id=msg["guest_query_id"],
        result={"type": "article", "id": "1", "title": "Javob",
                "input_message_content": {"message_text": answer}})


def poll(token, handler, alive=lambda: True):
    offset = 0
    while alive():
        try:
            updates = api(token, "getUpdates", offset=offset, timeout=50,
