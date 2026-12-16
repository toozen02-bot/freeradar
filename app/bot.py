"""Telegram-бот FreeRadar (Telegram Bot API напряму, без сторонніх бібліотек).

Запускається разом із програмою, якщо в .env задано TELEGRAM_BOT_TOKEN.
Токен — секрет: не публікуйте його й не комітьте .env.

Команди: /start, /games, /soon, /codes, /ai, /referrals, /software, /subscribe, /unsubscribe, /help.
Підписники отримують повідомлення про НОВІ роздачі після кожного оновлення.
"""
from __future__ import annotations

import asyncio
import html
import logging
from datetime import datetime

import httpx

from . import db

log = logging.getLogger("freeradar.bot")
API = "https://api.telegram.org/bot{token}/{method}"
MAX_ITEMS = 10

# Що вважати «новим» для сповіщень (статичні акції/тарифи і статті не розсилаємо).
NOTIFY_KINDS = {"game", "dlc", "loot", "beta", "software", "coupon", "referral", "found_code"}

LISTS = {
    "games":     ("🎮 Безкоштовні ігри зараз", lambda o: o["section"] == "games" and o["status"] == "active"),
    "soon":      ("⏳ Скоро стануть безкоштовними", lambda o: o["section"] == "games" and o["status"] == "upcoming"),
    "codes":     ("🎁 Ігрові промокоди та лут", lambda o: o.get("platform") == "loot"),
    "ai":        ("🤖 ШІ: безкоштовні тарифи та знахідки",
                  lambda o: o.get("platform") == "ai" or (o.get("category") == "ai" and o.get("kind") != "article")),
    "services":  ("🛵 Glovo, Bolt, MEGOGO, Spotify та ін.: коди з мережі",
                  lambda o: o.get("category") in ("service", "shop") and o.get("kind") != "article"),
    "referrals": ("🔗 Реферальні посилання", lambda o: o.get("platform") == "referral"),
    "software":  ("💾 Безкоштовні програми", lambda o: o.get("platform") == "software"),
}
BUTTONS = [["🎮 Ігри", "⏳ Скоро"], ["🎁 Промокоди", "🤖 ШІ"], ["💾 Програми", "🔔 Підписатися"]]
BUTTON_TO_CMD = {"🎮 Ігри": "/games", "⏳ Скоро": "/soon", "🎁 Промокоди": "/codes", "🤖 ШІ": "/ai",
                 "💾 Програми": "/software", "🔔 Підписатися": "/subscribe", "🔕 Відписатися": "/unsubscribe"}

HELP = (
    "<b>FreeRadar</b> — перевірені безкоштовні ігри, промокоди та програми.\n\n"
    "/games — безкоштовні ігри зараз\n"
    "/soon — скоро стануть безкоштовними\n"
    "/codes — ігрові промокоди та лут\n"
    "/ai — ШІ-сервіси: тарифи, коди, запрошення\n"
    "/referrals — реферальні посилання (лише офіційні домени)\n"
    "/services — коди Glovo, Bolt, Uklon, MEGOGO, Spotify та ін.\n"
    "/software — безкоштовні ліцензії на програми\n"
    "/subscribe — сповіщення про нові роздачі\n"
    "/unsubscribe — вимкнути сповіщення\n\n"
    "🔒 Бот ніколи не просить паролі чи дані картки. Вводьте їх лише на сайті самого магазину."
)


def esc(s) -> str:
    return html.escape(str(s or ""), quote=False)


def _date(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone().strftime("%d.%m %H:%M")
    except ValueError:
        return ""


def format_offer(o: dict) -> str:
    """Один рядок-картка у форматі HTML для Telegram."""
    parts = [f"• <b>{esc(o['title'])}</b>"]
    meta = [esc(o.get("store") or o.get("platform", "").capitalize())]
    if o.get("worth"):
        meta.append(f"<s>{esc(o['worth'])}</s> → 0")
    if o.get("status") == "upcoming" and o.get("start"):
        meta.append(f"з {_date(o['start'])}")
    elif o.get("end"):
        meta.append(f"до {_date(o['end'])}")
    parts.append("  " + " · ".join(m for m in meta if m))
    if o.get("code"):
        parts.append(f"  Код: <code>{esc(o['code'])}</code>")
    if o.get("kind") in ("found_code", "referral"):
        parts.append("  ⚠️ знайдено в мережі, не перевірено")
    label = {"referral": "Відкрити запрошення", "found_code": "Сайт сервісу", "article": "Читати",
             "free_tier": "Відкрити", "deal": "До акцій"}.get(o.get("kind"), "Забрати")
    url = o.get("url") or ""
    if url.startswith("https://"):
        parts.append(f'  <a href="{html.escape(url, quote=True)}">{label} →</a>')
    return "\n".join(parts)


def format_list(key: str, offers: list[dict]) -> str:
    title, pred = LISTS[key]
    items = [o for o in offers if pred(o)]
    items.sort(key=lambda o: (o.get("end") or o.get("start") or "9999"))
    if not items:
        return f"<b>{title}</b>\n\nЗараз нічого немає. Підпишіться (/subscribe), щоб не пропустити."
    body = "\n\n".join(format_offer(o) for o in items[:MAX_ITEMS])
    more = f"\n\n…і ще {len(items) - MAX_ITEMS}. Усе — у програмі FreeRadar." if len(items) > MAX_ITEMS else ""
    return f"<b>{title}</b> ({len(items)})\n\n{body}{more}"


def pick_new(offers: list[dict], sent: set[str]) -> list[dict]:
    return [o for o in offers if o["id"] not in sent and o.get("kind") in NOTIFY_KINDS
            and o.get("status") != "upcoming"]


class Bot:
    def __init__(self, token: str):
        self.token = token
        self.client = httpx.AsyncClient(timeout=40)
        self.offset = 0

    async def call(self, method: str, **params):
        r = await self.client.post(API.format(token=self.token, method=method), json=params)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method}: {data.get('description')}")
        return data["result"]

    async def send(self, chat_id: int, text: str, keyboard: bool = False):
        params = {"chat_id": chat_id, "text": text[:4096], "parse_mode": "HTML",
                  "disable_web_page_preview": True}
        if keyboard:
            params["reply_markup"] = {"keyboard": [[{"text": b} for b in row] for row in BUTTONS],
                                      "resize_keyboard": True}
        return await self.call("sendMessage", **params)

    async def handle(self, message: dict) -> None:
        chat_id = message["chat"]["id"]
        text = (message.get("text") or "").strip()
        cmd = BUTTON_TO_CMD.get(text, text).split("@")[0].split()[0].lower() if text else ""
        if cmd in ("/start", "/help"):
            await self.send(chat_id, HELP, keyboard=True)
        elif cmd.lstrip("/") in LISTS:
            await self.send(chat_id, format_list(cmd.lstrip("/"), db.list_offers()))
        elif cmd == "/subscribe":
            new = db.bot_subscribe(chat_id)
            await self.send(chat_id, "🔔 Готово! Надсилатиму нові роздачі після кожного оновлення."
                            if new else "Ви вже підписані. Відписатися: /unsubscribe")
        elif cmd == "/unsubscribe":
            db.bot_unsubscribe(chat_id)
            await self.send(chat_id, "🔕 Сповіщення вимкнено. Повернути: /subscribe")
        else:
            await self.send(chat_id, "Не зрозумів 🙂 Оберіть кнопку нижче або /help", keyboard=True)

    async def run(self) -> None:
        me = await self.call("getMe")
        log.info("Telegram-бот @%s запущено", me.get("username"))
        await self.call("setMyCommands", commands=[
            {"command": c, "description": d} for c, d in [
                ("games", "Безкоштовні ігри зараз"), ("soon", "Скоро безкоштовно"),
                ("codes", "Ігрові промокоди та лут"), ("ai", "ШІ-сервіси"),
                ("referrals", "Реферальні посилання"), ("services", "Glovo, Bolt, MEGOGO, Spotify…"),
                ("software", "Безкоштовні програми"),
                ("subscribe", "Сповіщення про нові роздачі"), ("unsubscribe", "Вимкнути сповіщення")]])
        while True:
            try:
                updates = await self.call("getUpdates", offset=self.offset, timeout=30,
                                          allowed_updates=["message"])
                for u in updates:
                    self.offset = u["update_id"] + 1
                    if "message" in u:
                        try:
                            await self.handle(u["message"])
                        except Exception:
                            log.exception("Помилка обробки повідомлення")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("Telegram недоступний (%s), повтор через 10 с", type(e).__name__)
                await asyncio.sleep(10)

    async def notify_new(self) -> int:
        """Розсилає підписникам нові роздачі. Повертає кількість нових."""
        offers = db.list_offers()
        sent = db.bot_sent_ids()
        if not sent:  # перший запуск: запам'ятовуємо все, щоб не завалити людей старим
            db.bot_mark_sent([o["id"] for o in offers])
            return 0
        new = pick_new(offers, sent)
        if new:
            text = "<b>🆕 Нові роздачі</b>\n\n" + "\n\n".join(format_offer(o) for o in new[:MAX_ITEMS])
            if len(new) > MAX_ITEMS:
                text += f"\n\n…і ще {len(new) - MAX_ITEMS}."
            for chat_id in db.bot_subscribers():
                try:
                    await self.send(chat_id, text)
                except Exception as e:
                    if "blocked" in str(e) or "chat not found" in str(e):
                        db.bot_unsubscribe(chat_id)  # користувач заблокував бота
                await asyncio.sleep(0.05)  # ліміти Telegram
        db.bot_mark_sent([o["id"] for o in offers])
        return len(new)

    async def close(self):
        await self.client.aclose()
