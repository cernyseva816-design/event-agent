import os, re, json, time, asyncio
from collections import defaultdict, deque
from datetime import datetime, date
from pathlib import Path

import aiohttp
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from web.db import init_db, insert, count

BASE = Path(__file__).parent
AGENT_URL    = os.environ["AGENT_URL"]              # http://agent.railway.internal:8000/event
AGENT_SECRET = os.environ["WEBHOOK_SECRET"]         # только на сервере!

app = FastAPI()
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")

@app.on_event("startup")
async def _startup():
    await init_db()

@app.get("/health")
async def health():
    return {"ok": True}

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

# ---------- серверная валидация (п.2) ----------
ALLOWED_FORMATS = {"onsite", "online"}
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")

def clean(v, limit):
    if not isinstance(v, str):
        return None
    v = "".join(ch for ch in v if ch >= " " or ch == "\n").strip()
    return v[:limit]

def validate(b: dict):
    if b.get("website"):                       # honeypot
        return "spam detected", None
    name = clean(b.get("name"), 100)
    if not name or len(name) < 2:
        return "Поле «Имя»: минимум 2 символа", None
    email = clean(b.get("email"), 100)
    if not email or not EMAIL_RE.match(email):
        return "Некорректный email", None
    if b.get("format") not in ALLOWED_FORMATS:
        return "Некорректный формат участия", None
    try:
        d = datetime.strptime(str(b.get("event_date")), "%Y-%m-%d").date()
    except Exception:
        return "Некорректная дата (ожидается ГГГГ-ММ-ДД)", None
    if not (date(2020, 1, 1) <= d <= date(2100, 1, 1)):
        return "Дата вне допустимого диапазона", None
    seats = b.get("seats")
    if not isinstance(seats, int) or isinstance(seats, bool) or not (1 <= seats <= 10):
        return "Количество мест: целое от 1 до 10", None
    if b.get("agree") is not True:
        return "Нужно согласие с правилами", None
    comment = clean(b.get("comment") or "", 300)
    return None, {"name": name, "email": email, "format": b["format"],
                  "event_date": d, "seats": seats, "comment": comment}

# ---------- простой rate limit (защита публичной ручки) ----------
HITS = defaultdict(deque)
def rate_limited(ip: str, limit=10, window=600):
    now = time.time()
    q = HITS[ip]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return True
    q.append(now)
    return False

# ---------- доставка события агенту ----------
async def push_to_agent(event: dict):
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45)) as s:
            async with s.post(AGENT_URL, json=event,
                              headers={"X-Webhook-Secret": AGENT_SECRET}) as r:
                if r.status != 200:
                    print("agent rejected:", r.status, await r.text())
    except Exception as e:
        print("agent delivery failed:", repr(e))

@app.post("/api/submit")
async def submit(request: Request):
    ip = request.headers.get("x-forwarded-for", request.client.host or "?").split(",")[0].strip()
    if rate_limited(ip):
        return JSONResponse({"ok": False, "error": "Слишком много заявок, попробуйте позже"}, 429)

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "Ожидается JSON"}, 400)
    if not isinstance(body, dict):
        return JSONResponse({"ok": False, "error": "Ожидается объект"}, 400)

    err, data = validate(body)
    if err:
        return JSONResponse({"ok": False, "error": err}, 400)

    rid, ts = await insert(data)
    total = await count()

    # событие: все поля + время + номер (п.2)
    event = {
        "type": "new_registration",
        "id": rid,
        "ts": ts,
        "total": total,
        "fields": {**data, "event_date": data["event_date"].isoformat()},
    }
    asyncio.create_task(push_to_agent(event))   # не блокируем ответ пользователю

    return {"ok": True, "id": rid, "total": total}
