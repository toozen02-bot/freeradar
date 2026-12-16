"""Конвеєр оновлення: зібрати → прибрати дублікати → перевірити → зберегти."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from urllib.parse import urlsplit

import httpx

from . import db
from .collectors import COLLECTORS, websearch
from .collectors.admitad import NotConfigured
from .config import HTTP_TIMEOUT, USER_AGENT, WEB_SEARCH_DAYS
from .models import Offer, utcnow
from .validators.links import HIDDEN_STATUSES, check_many, clean_url, domain_trust, safe_browsing

log = logging.getLogger("freeradar")
_refresh_lock = asyncio.Lock()


def url_key(url: str) -> str:
    p = urlsplit(url)
    host = (p.hostname or "").lower().removeprefix("www.")
    path = re.sub(r"^/[a-z]{2}(-[a-zA-Z]{2})?(?=/)", "", p.path).rstrip("/").lower()
    return host + path


def is_expired(offer: Offer, now: datetime) -> bool:
    if not offer.end:
        return False
    try:
        return datetime.fromisoformat(offer.end.replace("Z", "+00:00")) <= now
    except ValueError:
        return False


def dedupe(offers: list[Offer]) -> tuple[list[Offer], int]:
    seen_ids, seen_urls, result = set(), set(), []
    for o in offers:
        key = url_key(o.url)
        # Різні промокоди одного магазину можуть мати однакове посилання — їх не зливаємо.
        same_url = key in seen_urls and not key.endswith("free-games") and not o.code
        if o.id in seen_ids or same_url:
            continue
        seen_ids.add(o.id)
        seen_urls.add(key)
        result.append(o)
    return result, len(offers) - len(result)


async def _run_collector(name, func, client):
    """Повертає (назва, пропозиції, помилка, вимкнено)."""
    try:
        offers = await func(client)
        return name, offers, None, False
    except NotConfigured:
        return name, [], None, True
    except Exception as e:  # одне джерело не повинно ламати решту
        log.warning("Джерело %s недоступне: %s", name, e)
        return name, [], f"{type(e).__name__}: {e}"[:200], False


async def refresh() -> dict:
    if _refresh_lock.locked():
        async with _refresh_lock:  # хтось уже оновлює — чекаємо на його результат
            return db.get_meta("last_refresh", {})
    async with _refresh_lock:
        started = utcnow()
        headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
        async with httpx.AsyncClient(headers=headers, timeout=HTTP_TIMEOUT) as client:
            results = await asyncio.gather(*(_run_collector(n, f, client) for n, f in COLLECTORS))
            sources, collected = {}, []
            for name, offers, error, disabled in results:
                sources[name] = {"count": len(offers), "error": error, "disabled": disabled}
                collected.extend(offers)

            for o in collected:
                o.url = clean_url(o.url)
            now = utcnow()
            fresh = [o for o in collected if not is_expired(o, now)]
            expired = len(collected) - len(fresh)
            unique, duplicates = dedupe(fresh)

            checks = await check_many(client, list({(o.url, o.expected_domain, o.allow_any) for o in unique}))
            try:
                unsafe = await safe_browsing(client, list({o.url for o in unique} | {f for _, f in checks.values()}))
            except httpx.HTTPError as e:
                log.warning("Safe Browsing недоступний: %s", e)
                unsafe = None

        final, rejected = [], {"blocked": 0, "dead": 0, "unsafe": 0}
        checked_at = utcnow().isoformat()
        for o in unique:
            status, final_url = checks[(o.url, o.expected_domain, o.allow_any)]
            if unsafe and (o.url in unsafe or final_url in unsafe):
                status = "unsafe"
            if status in HIDDEN_STATUSES:
                rejected[status] += 1
                continue
            # Довіру визначає кінцева сторінка (для трекерів Admitad — сайт магазину).
            o.trust = domain_trust(final_url, o.expected_domain) or o.trust_hint
            o.link_status = status
            o.checked_at = checked_at
            final.append(o)

        db.replace_offers(final)
        summary = {
            "finished_at": utcnow().isoformat(),
            "duration_s": round((utcnow() - started).total_seconds(), 1),
            "sources": sources,
            "collected": len(collected),
            "expired": expired,
            "duplicates": duplicates,
            "rejected": rejected,
            "shown": len(final),
            "safe_browsing": unsafe is not None,
            "web_search": dict(websearch.LAST_STATS),
            "web_days": WEB_SEARCH_DAYS,
        }
        db.set_meta("last_refresh", summary)
        log.info("Оновлено: показано %s, відхилено %s, дублікатів %s",
                 len(final), sum(rejected.values()), duplicates)
        return summary
