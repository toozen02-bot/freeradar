"""Вебсервер FreeRadar (Starlette): API + сторінка інтерфейсу."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from datetime import datetime, timedelta

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import db
from .bot import Bot
from .config import BASE_DIR, DB_PATH, REFRESH_MINUTES, TELEGRAM_BOT_TOKEN
from .models import utcnow
from .service import refresh

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
# httpx пише в лог повні URL запитів — а URL Telegram Bot API містить токен. Ховаємо.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("freeradar")
STATIC = BASE_DIR / "static"
bot: Bot | None = None


async def refresh_and_notify() -> dict:
    summary = await refresh()
    if bot:
        try:
            summary["bot_new"] = await bot.notify_new()
        except Exception:
            log.exception("Помилка розсилки в Telegram")
    return summary


def reliability(o: dict) -> int:
    """Оцінка надійності 0–100: джерело + перевірка посилання + голоси людей."""
    score = {"official": 60, "partner": 45, "news": 35, "community": 25}.get(o.get("trust"), 15)
    score += {"ok": 25, "protected": 20, "unknown": 5}.get(o.get("link_status"), 0)
    if o.get("kind") in ("found_code", "referral"):
        score = min(score, 55)  # код/запрошення з мережі ніхто не перевіряв — максимум «середня»
    up, down = o.get("votes_up", 0), o.get("votes_down", 0)
    if up + down:
        score += round(30 * (up - down) / (up + down + 2))
    return max(0, min(100, score))


def _is_new(first_seen: str, created_at: str | None) -> bool:
    seen = datetime.fromisoformat(first_seen)
    if created_at and seen - datetime.fromisoformat(created_at) < timedelta(hours=1):
        return False  # перший запуск — все «нове», не позначаємо
    return utcnow() - seen < timedelta(hours=24)


async def index(_: Request):
    return FileResponse(STATIC / "index.html")


async def api_offers(_: Request):
    created_at = db.get_meta("created_at")
    offers = db.list_offers()
    for o in offers:
        o["reliability"] = reliability(o)
        o["is_new"] = _is_new(o["first_seen"], created_at)
    offers.sort(key=lambda o: (o["status"] != "active", o["end"] or "9999", -o["reliability"]))
    last = db.get_meta("last_refresh")
    next_at = None
    if last:
        next_at = (datetime.fromisoformat(last["finished_at"]) + timedelta(minutes=REFRESH_MINUTES)).isoformat()
    return JSONResponse({"offers": offers, "last_refresh": last, "next_refresh": next_at,
                         "refresh_minutes": REFRESH_MINUTES, "bot_enabled": bool(TELEGRAM_BOT_TOKEN)})


async def api_refresh(_: Request):
    return JSONResponse(await refresh_and_notify())


async def api_vote(request: Request):
    offer_id = request.path_params["offer_id"]
    if not re.fullmatch(r"[0-9a-f]{12}", offer_id) or not db.offer_exists(offer_id):
        return JSONResponse({"error": "Пропозицію не знайдено"}, status_code=404)
    try:
        body = await request.json()
        value = int(body.get("value"))
    except Exception:
        return JSONResponse({"error": "Некоректний запит"}, status_code=400)
    if value not in (1, -1):
        return JSONResponse({"error": "value має бути 1 або -1"}, status_code=400)
    visitor = re.sub(r"[^0-9a-zA-Z-]", "", request.headers.get("x-visitor-id", ""))[:64]
    voter = f"{request.client.host if request.client else '?'}|{visitor}"
    result = db.add_vote(offer_id, voter, value)
    if result is None:
        return JSONResponse({"error": "Ви вже голосували"}, status_code=409)
    return JSONResponse({"votes_up": result[0], "votes_down": result[1]})


async def _scheduler():
    while True:
        try:
            await refresh_and_notify()
        except Exception:
            log.exception("Помилка оновлення")
        await asyncio.sleep(REFRESH_MINUTES * 60)


@contextlib.asynccontextmanager
async def lifespan(_app):
    db.init(DB_PATH)
    if not db.get_meta("created_at"):
        db.set_meta("created_at", utcnow().isoformat())
    global bot
    tasks = [asyncio.create_task(_scheduler())]
    if TELEGRAM_BOT_TOKEN:
        bot = Bot(TELEGRAM_BOT_TOKEN)
        tasks.append(asyncio.create_task(bot.run()))
    else:
        log.info("Telegram-бот вимкнено: додайте TELEGRAM_BOT_TOKEN у .env")
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        if bot:
            await bot.close()


app = Starlette(
    routes=[
        Route("/", index),
        Route("/api/offers", api_offers),
        Route("/api/refresh", api_refresh, methods=["POST"]),
        Route("/api/offers/{offer_id}/vote", api_vote, methods=["POST"]),
        Mount("/static", StaticFiles(directory=STATIC), name="static"),
    ],
    lifespan=lifespan,
)
