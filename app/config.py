"""Налаштування програми. Значення можна перевизначити у файлі .env."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env(path: Path) -> None:
    """Простий завантажувач .env без зовнішніх залежностей."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env(BASE_DIR / ".env")

COUNTRY = os.getenv("COUNTRY", "UA")
REFRESH_MINUTES = int(os.getenv("REFRESH_MINUTES", "60"))
SAFE_BROWSING_KEY = os.getenv("GOOGLE_SAFE_BROWSING_KEY", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
DB_PATH = Path(os.getenv("DB_PATH", str(BASE_DIR / "freeradar.db")))

HTTP_TIMEOUT = 15.0
MAX_CONCURRENT_CHECKS = 8
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

# Білий список доменів. Посилання на будь-який інший домен відкидаються.
# official — сам магазин/платформа; partner — відомий сайт-роздавач.
TRUSTED_DOMAINS: dict[str, str] = {
    "epicgames.com": "official",
    "steampowered.com": "official",
    "steamcommunity.com": "official",
    "gog.com": "official",
    "itch.io": "official",
    "ubisoft.com": "official",
    "ea.com": "official",
    "meta.com": "official",
    "oculus.com": "official",
    "microsoft.com": "official",
    "xbox.com": "official",
    "playstation.com": "official",
    "onstove.com": "official",
    "humblebundle.com": "official",
    # Офіційні сайти ігор і видавців (бонус-коди, внутрішньоігровий лут)
    "minecraft.net": "official",
    "bungie.net": "official",
    "thewitcher.com": "official",
    "cdprojektred.com": "official",
    "warframe.com": "official",
    "rocketleague.com": "official",
    "wargaming.net": "official",
    "worldoftanks.eu": "official",
    "worldoftanks.com": "official",
    "worldofwarships.eu": "official",
    "worldofwarships.com": "official",
    "paradoxinteractive.com": "official",
    "overkillsoftware.com": "official",
    "farming-simulator.com": "official",
    "amplitude-studios.com": "official",
    "amazongames.com": "official",
    "amdgaming.com": "official",
    "amd.com": "official",
    "steelseries.com": "official",
    # Магазини, популярні в Україні (офіційні сайти)
    "rozetka.com.ua": "official",
    "prom.ua": "official",
    "epicentrk.ua": "official",
    "foxtrot.com.ua": "official",
    "aliexpress.com": "official",
    "temu.com": "official",
    # ШІ-сервіси (офіційні сайти)
    "chatgpt.com": "official",
    "openai.com": "official",
    "claude.com": "official",
    "claude.ai": "official",
    "anthropic.com": "official",
    "gemini.google.com": "official",
    "one.google.com": "official",
    "copilot.microsoft.com": "official",
    "copilot.com": "official",
    "perplexity.ai": "official",
    "github.com": "official",
    "education.github.com": "official",
    "canva.com": "official",
    "elevenlabs.io": "official",
    "suno.com": "official",
    "leonardo.ai": "official",
    "grammarly.com": "official",
    "notion.com": "official",
    "midjourney.com": "official",
    # Сервіси, популярні в Україні
    "glovoapp.com": "official",
    "bolt.eu": "official",
    "uklon.com.ua": "official",
    "megogo.net": "official",
    "sweet.tv": "official",
    "spotify.com": "official",
    "youtube.com": "official",
    "duolingo.com": "official",
    "grok.com": "official",
    "x.ai": "official",
    # Відомі сайти-роздавачі ключів (потрібен безкоштовний акаунт на їхньому сайті)
    "indiegala.com": "partner",
    "fanatical.com": "partner",
    "alienwarearena.com": "partner",
    "primegaming.com": "partner",
    "gaming.amazon.com": "partner",
    "dungeonloot.com": "partner",
    "giveawayoftheday.com": "partner",
    "sharewareonsale.com": "partner",
    "mmobomb.com": "partner",
    "mmo-it.com": "partner",
}

# Партнерські трекери: через них можна пройти, але кінцева сторінка
# має бути на білому списку або на домені магазину з даних мережі.
REDIRECT_ONLY_DOMAINS = {"wargaming-aff.com", "admitad.com", "admitad.ua", "ad.admitad.com", "alitems.com",
                         "g.co"}

# ---------- Пошук у мережі ----------
WEB_SEARCH_DAYS = int(os.getenv("WEB_SEARCH_DAYS", "30"))        # шукати пости не старші за N днів
BRAVE_API_KEY = os.getenv("BRAVE_API_KEY", "")                    # повний вебпошук (необов'язково)
REDDIT_CLIENT_ID = os.getenv("REDDIT_CLIENT_ID", "")              # Reddit API (необов'язково)
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET", "")
TELEGRAM_CHANNELS = [c.strip().lstrip("@") for c in os.getenv("TELEGRAM_CHANNELS", "").split(",") if c.strip()]

# Відомі тех-видання: статті з них отримують рівень довіри «новини».
NEWS_DOMAINS = {
    "theverge.com", "techcrunch.com", "wired.com", "engadget.com", "zdnet.com", "cnet.com",
    "tomsguide.com", "pcmag.com", "arstechnica.com", "9to5google.com", "9to5mac.com",
    "androidauthority.com", "notebookcheck.net", "itc.ua", "dou.ua", "ain.ua", "mc.today",
    "speka.media", "mezha.media", "tech.liga.net", "hi-tech.ua",
}
# Спільноти: пости людей.
COMMUNITY_DOMAINS = {"reddit.com", "news.ycombinator.com", "lemmy.world", "t.me"}

# Ознаки шахрайства: такі пости відкидаються повністю.
SCAM_MARKERS = [
    "shared account", "account for sale", "selling account", "buy account", "cheap account",
    "cracked", "crack", "mod apk", "modded apk", "code generator", "key generator", "keygen",
    "hack", "hacked", "bypass",
    "login details", "password:", "pass:", "seed phrase", "wallet", "airdrop", "crypto",
    "dm me", "dm for", "pm me", "telegram @", "whatsapp", "lifetime access for $", "unlimited free",
    "продам акаунт", "продаю акаунт", "продам аккаунт", "куплю акаунт", "спільний акаунт",
    "общий аккаунт", "взлом", "кряк", "генератор промокодів", "генератор кодів", "пиши в лс", "пишіть в лс",
]
# Скорочувачі посилань і «одноразові» домени — посилання через них відкидаються.
SUSPICIOUS_HOSTS = {"bit.ly", "tinyurl.com", "cutt.ly", "is.gd", "rb.gy", "t.ly", "shorturl.at",
                    "goo.su", "clck.ru", "linktr.ee", "telegra.ph"}
SUSPICIOUS_TLDS = {"xyz", "top", "click", "zip", "mov", "tk", "ml", "ga", "cf", "gq", "buzz", "icu",
                   "rest", "monster", "cyou", "sbs", "cfd"}

# Admitad: промокоди інтернет-магазинів (потрібен акаунт вебмайстра).
ADMITAD_CLIENT_ID = os.getenv("ADMITAD_CLIENT_ID", "")
ADMITAD_CLIENT_SECRET = os.getenv("ADMITAD_CLIENT_SECRET", "")
ADMITAD_WEBSITE_ID = os.getenv("ADMITAD_WEBSITE_ID", "")
ADMITAD_REGION = os.getenv("ADMITAD_REGION", COUNTRY)

# Параметри відстеження, які прибираємо з посилань.
TRACKING_PARAMS = {"ref", "tap_s", "snr", "utm_source", "utm_medium", "utm_campaign",
                   "utm_content", "utm_term", "fbclid", "gclid"}
