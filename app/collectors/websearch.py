"""Пошук промокодів і реферальних посилань у мережі.

Джерела:
  • Google News (RSS, без ключа)       • Hacker News (Algolia API, без ключа)
  • Lemmy (lemmy.world API, без ключа) • Telegram (публічні канали з TELEGRAM_CHANNELS)
  • Reddit (потрібні REDDIT_CLIENT_ID/SECRET)
  • Brave Search — повний вебпошук (потрібен BRAVE_API_KEY)

Звичайну видачу google.com автоматично не читаємо: це заборонено правилами Google.

Що робиться з кожною знахідкою:
  1. відкидаються старі пости (WEB_SEARCH_DAYS) і пости з ознаками шахрайства;
  2. визначається сервіс (Claude, ChatGPT…) і перевіряється, що мова справді про промо;
  3. реферальні посилання приймаються ЛИШЕ на офіційних доменах сервісу;
  4. промокоди витягуються з тексту — вони позначаються як «не перевірено»;
  5. інше стає «статтею» з рівнем довіри за джерелом.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from ..config import (BRAVE_API_KEY, COMMUNITY_DOMAINS, NEWS_DOMAINS, REDDIT_CLIENT_ID,
                      REDDIT_CLIENT_SECRET, SCAM_MARKERS, TELEGRAM_CHANNELS, WEB_SEARCH_DAYS)
from ..models import Offer, utcnow
from ..validators.links import host_matches, suspicious_host

DATA = Path(__file__).resolve().parent.parent / "data" / "search.json"
MAX_ARTICLES_PER_SERVICE = 4

# Статистика останнього пошуку (показується в інтерфейсі).
LAST_STATS: dict = {}


@dataclass
class Hit:
    title: str
    url: str
    text: str
    date: datetime | None
    origin: str          # "Google News", "Hacker News", ...
    domain: str          # домен першоджерела


# ---------------------------------------------------------------- аналіз тексту
URL_RE = re.compile(r"https?://[^\s<>\"'\)\]\}]+", re.I)
CODE_RE = re.compile(
    r"(?:promo\s*code|coupon(?:\s*code)?|discount\s*code|referral\s*code|invite\s*code|code|"
    r"промокод|промо-код|купон|код)\s*(?:is|це|:|-|–|—|=)?\s*[\"'«“`]?([A-Za-z0-9][A-Za-z0-9_-]{3,23})",
    re.I)
CODE_STOP = {"FREE", "PLUS", "PRO", "MAX", "TEAM", "CHATGPT", "CLAUDE", "GEMINI", "OPENAI", "ANTHROPIC",
             "HTTPS", "HTTP", "OFF", "SAVE", "DISCOUNT", "CODE", "CODES", "PROMO", "NONE", "NEEDED",
             "REQUIRED", "VALID", "WORKING", "EXPIRED", "BELOW", "HERE", "LINK", "TRIAL", "MONTH",
             "YEAR", "PERPLEXITY", "MIDJOURNEY", "GROK", "SUPERGROK", "TEMU", "ROZETKA", "ALIEXPRESS"}
PROMO_WORDS = ("promo", "code", "coupon", "discount", "free", "trial", "referral", "invite", "guest pass",
               "deal", "offer", "промокод", "знижк", "безкоштов", "безплат", "пробн", "запрошен",
               "купон", "акці", "скидк", "бесплат")
# Суворіша перевірка для заголовків статей (просто «free» замало).
TITLE_PROMO_RE = re.compile(
    r"promo|coupon|discount|trial|referral|invite|guest pass|\bdeal|\boffer|student|"
    r"free (month|months|trial|pro|plus|access|plan|version|tier)|for free|ways to get|\bis [\w. ]+ free\b|"
    r"промокод|знижк|безкоштовн|безплатн|пробн|купон|акці|запрошен", re.I)
_SCAM_RE = re.compile("|".join(r"(?<!\w)" + re.escape(m) + r"(?!\w)" for m in SCAM_MARKERS), re.I)


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    s = re.sub(r"<br\s*/?>|</p>|</div>", "\n", s, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", " ", s)).strip()


def is_scam(text: str) -> bool:
    return bool(_SCAM_RE.search(text))


def find_service(text: str, services: list[dict]) -> dict | None:
    """Сервіс, про який текст. Однойменні бренди (біржа Gemini тощо) відсіюються через exclude."""
    low = text.lower()
    for svc in services:
        if any(x.lower() in low for x in svc.get("exclude", [])):
            continue
        for alias in svc["aliases"]:
            if re.search(r"(?<![\w.])" + re.escape(alias.lower()) + r"(?![\w])", low):
                return svc
    return None


def has_promo_words(text: str) -> bool:
    low = text.lower()
    return any(w in low for w in PROMO_WORDS)


def referral_links(text: str, svc: dict) -> list[str]:
    """Посилання-запрошення, що ведуть ТІЛЬКИ на офіційні домени сервісу."""
    found = []
    for raw in URL_RE.findall(text):
        url = raw.rstrip(".,;:!?")
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not any(host_matches(host, d) for d in svc["domains"]):
            continue
        path = (parts.path + ("?" + parts.query if parts.query else "")).lower()
        if any(p.lower() in path for p in svc.get("referral_paths", [])) and url not in found:
            found.append(url)
    return found


def extract_codes(text: str) -> list[str]:
    codes = []
    for m in CODE_RE.finditer(text):
        c = m.group(1).strip("-_")
        if (len(c) < 4 or c != c.upper() or c.upper() in CODE_STOP or not re.search(r"[A-Z]", c)
                or re.fullmatch(r"(19|20)\d\d", c) or not (re.search(r"\d", c) or len(c) >= 6)):
            continue
        if c not in codes:
            codes.append(c)
    return codes[:3]


def source_trust(domain: str) -> str:
    if any(host_matches(domain, d) for d in NEWS_DOMAINS):
        return "news"
    if any(host_matches(domain, d) for d in COMMUNITY_DOMAINS):
        return "community"
    return "unverified"


def _id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]


def analyze(hit: Hit, services: list[dict], now: datetime, days: int = WEB_SEARCH_DAYS) -> tuple[list[Offer], str]:
    """Повертає (пропозиції, причина). Причина: ok | old | scam | irrelevant | suspicious."""
    if hit.date and hit.date < now - timedelta(days=days):
        return [], "old"
    text = f"{hit.title}\n{hit.text}\n{hit.url}"
    if is_scam(text):
        return [], "scam"
    svc = find_service(text, services)
    if not svc or not has_promo_words(text):
        return [], "irrelevant"
    posted = hit.date.isoformat() if hit.date else None
    common = dict(section="codes", category=svc.get("category"), source=hit.origin, store=svc["name"],
                  source_url=hit.url,
                  source_domain=hit.domain, posted=posted, trust_hint=source_trust(hit.domain))
    offers: list[Offer] = []

    for ref in referral_links(text, svc):
        offers.append(Offer(
            id=_id("ref", ref), title=f"{svc['name']}: запрошення / реферальне посилання",
            platform="referral", kind="referral", url=ref, description=hit.title[:200],
            instructions=svc.get("note") or None, **common))

    for code in extract_codes(text):
        offers.append(Offer(
            id=_id("code", svc["name"], code), title=hit.title[:140] or f"Промокод {svc['name']}",
            platform="web", kind="found_code", url=svc["home"], code=code, **common))

    if not offers:
        # Стаття без коду: заголовок має прямо говорити про цей сервіс і про промо.
        if find_service(hit.title, [svc]) is None or not TITLE_PROMO_RE.search(hit.title):
            return [], "irrelevant"
        if suspicious_host(hit.url):
            return [], "suspicious"
        offers.append(Offer(
            id=_id("art", hit.url), title=hit.title[:140], platform="web", kind="article",
            url=hit.url, description=strip_html(hit.text)[:220] or None, allow_any=True, **common))
    return offers, "ok"


# ---------------------------------------------------------------- джерела
def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


_gnews_lock = asyncio.Lock()


async def google_news(client: httpx.AsyncClient, query: str) -> list[Hit]:
    uk = bool(re.search(r"[а-яіїєґ]", query, re.I))
    params = {"q": f"{query} when:{WEB_SEARCH_DAYS}d",
              "hl": "uk" if uk else "en-US", "gl": "UA" if uk else "US", "ceid": "UA:uk" if uk else "US:en"}
    # Google обмежує частоту: запити по одному, з паузою і повтором.
    async with _gnews_lock:
        for attempt in range(3):
            r = await client.get("https://news.google.com/rss/search", params=params)
            if r.status_code not in (429, 503):
                break
            await asyncio.sleep(3 * (attempt + 1))
        await asyncio.sleep(0.7)
    r.raise_for_status()
    hits = []
    for item in ET.fromstring(r.content).iter("item"):
        source = item.find("source")
        src_url = source.get("url") if source is not None else ""
        try:
            date = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            date = None
        title = item.findtext("title") or ""
        if source is not None and source.text and title.endswith(" - " + source.text):
            title = title[: -len(source.text) - 3]
        hits.append(Hit(title=title, url=item.findtext("link") or "", text=strip_html(item.findtext("description")),
                        date=date, origin="Google News", domain=_host(src_url) or "news.google.com"))
    return hits


async def hackernews(client: httpx.AsyncClient, query: str) -> list[Hit]:
    since = int((utcnow() - timedelta(days=WEB_SEARCH_DAYS)).timestamp())
    r = await client.get("https://hn.algolia.com/api/v1/search_by_date", params={
        "query": query, "tags": "(story,comment)", "numericFilters": f"created_at_i>{since}", "hitsPerPage": 30})
    r.raise_for_status()
    hits = []
    for h in r.json().get("hits", []):
        body = strip_html(h.get("story_text") or h.get("comment_text"))
        hits.append(Hit(title=h.get("title") or h.get("story_title") or "", text=body,
                        url=f"https://news.ycombinator.com/item?id={h['objectID']}",
                        date=datetime.fromtimestamp(h["created_at_i"], timezone.utc),
                        origin="Hacker News", domain="news.ycombinator.com"))
    return hits


async def lemmy(client: httpx.AsyncClient, query: str) -> list[Hit]:
    r = await client.get("https://lemmy.world/api/v3/search",
                         params={"q": query, "type_": "Posts", "sort": "New", "limit": 20})
    r.raise_for_status()
    hits = []
    for p in r.json().get("posts", []):
        post = p.get("post", {})
        try:
            date = datetime.fromisoformat(post["published"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            date = None
        body = (post.get("body") or "") + "\n" + (post.get("url") or "")
        hits.append(Hit(title=post.get("name", ""), text=body, url=post.get("ap_id", ""),
                        date=date, origin="Lemmy", domain="lemmy.world"))
    return hits


async def telegram(client: httpx.AsyncClient, channel: str) -> list[Hit]:
    r = await client.get(f"https://t.me/s/{channel}")
    r.raise_for_status()
    hits = []
    for block in r.text.split('class="tgme_widget_message_wrap')[1:]:
        post = re.search(r'data-post="([^"]+)"', block)
        body = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', block, re.S)
        when = re.search(r'<time[^>]+datetime="([^"]+)"', block)
        if not post or not body:
            continue
        links = " ".join(re.findall(r'href="(https?://[^"]+)"', body.group(1)))
        text = strip_html(body.group(1)) + "\n" + links
        date = datetime.fromisoformat(when.group(1)) if when else None
        hits.append(Hit(title=text.split("\n")[0][:140], text=text, url=f"https://t.me/{post.group(1)}",
                        date=date, origin=f"Telegram @{channel}", domain="t.me"))
    return hits


async def _reddit_token(client: httpx.AsyncClient) -> str:
    r = await client.post("https://www.reddit.com/api/v1/access_token",
                          auth=(REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET),
                          data={"grant_type": "client_credentials"},
                          headers={"User-Agent": "freeradar/1.0"})
    r.raise_for_status()
    return r.json()["access_token"]


async def reddit(client: httpx.AsyncClient, query: str, token: str) -> list[Hit]:
    r = await client.get("https://oauth.reddit.com/search", params={"q": query, "sort": "new", "t": "month", "limit": 25},
                         headers={"Authorization": f"Bearer {token}", "User-Agent": "freeradar/1.0"})
    r.raise_for_status()
    hits = []
    for c in r.json().get("data", {}).get("children", []):
        d = c.get("data", {})
        hits.append(Hit(title=d.get("title", ""), text=f"{d.get('selftext', '')}\n{d.get('url', '')}",
                        url="https://www.reddit.com" + d.get("permalink", ""),
                        date=datetime.fromtimestamp(d.get("created_utc", 0), timezone.utc),
                        origin="Reddit", domain="reddit.com"))
    return hits


async def brave(client: httpx.AsyncClient, query: str) -> list[Hit]:
    r = await client.get("https://api.search.brave.com/res/v1/web/search",
                         params={"q": query, "freshness": "pm", "count": 20},
                         headers={"Accept": "application/json", "X-Subscription-Token": BRAVE_API_KEY})
    r.raise_for_status()
    hits = []
    for res in (r.json().get("web") or {}).get("results", []):
        try:
            date = datetime.fromisoformat(res["page_age"].replace("Z", "+00:00"))
            date = date if date.tzinfo else date.replace(tzinfo=timezone.utc)
        except (KeyError, ValueError, AttributeError):
            date = None
        text = strip_html(res.get("description")) + "\n" + "\n".join(map(strip_html, res.get("extra_snippets") or []))
        hits.append(Hit(title=strip_html(res.get("title")), url=res.get("url", ""), text=text,
                        date=date, origin="Brave Search", domain=_host(res.get("url", ""))))
    return hits


# ---------------------------------------------------------------- збирач
def load_services(path: Path = DATA) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["services"]


async def collect(client: httpx.AsyncClient) -> list[Offer]:
    services = load_services()
    sem = asyncio.Semaphore(4)
    errors: dict[str, str] = {}
    counts: dict[str, int] = {}

    async def run(name: str, coro):
        async with sem:
            try:
                hits = await coro
                counts[name] = counts.get(name, 0) + len(hits)
                return hits
            except Exception as e:
                errors[name] = f"{type(e).__name__}"
                return []

    reddit_token = None
    if REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET:
        try:
            reddit_token = await _reddit_token(client)
        except Exception as e:
            errors["Reddit"] = type(e).__name__

    tasks = []
    for svc in services:
        for q in svc["queries"]:
            tasks.append(run("Google News", google_news(client, q)))
            if not re.search(r"[а-яіїєґ]", q, re.I):  # англомовні спільноти
                tasks.append(run("Hacker News", hackernews(client, q)))
                tasks.append(run("Lemmy", lemmy(client, q)))
            if reddit_token:
                tasks.append(run("Reddit", reddit(client, q, reddit_token)))
            if BRAVE_API_KEY:
                tasks.append(run("Brave Search", brave(client, q)))
    for ch in TELEGRAM_CHANNELS:
        tasks.append(run("Telegram", telegram(client, ch)))

    hits = [h for batch in await asyncio.gather(*tasks) for h in batch]
    now = utcnow()
    offers: dict[str, Offer] = {}
    reasons: dict[str, int] = {}
    seen_urls: set[str] = set()
    for hit in sorted(hits, key=lambda h: h.date or now, reverse=True):
        if hit.url in seen_urls:
            continue
        seen_urls.add(hit.url)
        found, reason = analyze(hit, services, now)
        reasons[reason] = reasons.get(reason, 0) + 1
        for o in found:
            offers.setdefault(o.id, o)

    # Не більше N статей на сервіс — щоб не засмічувати стрічку.
    result, per_service = [], {}
    for o in offers.values():
        if o.kind == "article":
            per_service[o.store] = per_service.get(o.store, 0) + 1
            if per_service[o.store] > MAX_ARTICLES_PER_SERVICE:
                continue
        result.append(o)

    LAST_STATS.clear()
    LAST_STATS.update({
        "hits": len(seen_urls), "by_source": counts, "errors": errors,
        "rejected_scam": reasons.get("scam", 0) + reasons.get("suspicious", 0),
        "rejected_old": reasons.get("old", 0), "irrelevant": reasons.get("irrelevant", 0),
        "referrals": sum(o.kind == "referral" for o in result),
        "codes": sum(o.kind == "found_code" for o in result),
        "articles": sum(o.kind == "article" for o in result),
        "sources_enabled": {"Google News": True, "Hacker News": True, "Lemmy": True,
                            "Reddit": bool(REDDIT_CLIENT_ID), "Brave Search": bool(BRAVE_API_KEY),
                            "Telegram": bool(TELEGRAM_CHANNELS)},
    })
    return result
