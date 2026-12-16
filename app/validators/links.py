"""Перевірка посилань: білий список доменів, живість сторінки, Google Safe Browsing."""
from __future__ import annotations

import asyncio
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from ..config import (MAX_CONCURRENT_CHECKS, REDIRECT_ONLY_DOMAINS, SAFE_BROWSING_KEY,
                      SUSPICIOUS_HOSTS, SUSPICIOUS_TLDS, TRACKING_PARAMS, TRUSTED_DOMAINS)

# Статуси, за яких сторінку не показуємо.
HIDDEN_STATUSES = {"dead", "blocked", "unsafe"}


def _https_host(url: str) -> str | None:
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname:
        return None
    return parts.hostname.lower()


def host_matches(host: str, domain: str) -> bool:
    domain = domain.lower().removeprefix("www.")
    return host == domain or host.endswith("." + domain)


def domain_trust(url: str, expected_domain: str | None = None) -> str | None:
    """'official' / 'partner' для доменів з білого списку, інакше None. Тільки https.

    expected_domain — домен магазину з даних партнерської мережі; посилання на нього
    вважається партнерським (магазин перевірила сама мережа)."""
    host = _https_host(url)
    if not host:
        return None
    for domain, level in TRUSTED_DOMAINS.items():
        if host_matches(host, domain):
            return level
    if expected_domain and host_matches(host, expected_domain):
        return "partner"
    return None


def is_redirector(url: str) -> bool:
    host = _https_host(url)
    return bool(host) and any(host_matches(host, d) for d in REDIRECT_ONLY_DOMAINS)


def clean_url(url: str) -> str:
    """Прибирає параметри відстеження та якір."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def classify(status_code: int) -> str:
    if 200 <= status_code < 300:
        return "ok"
    if status_code in (400, 401, 403, 405, 406, 429, 503) or 520 <= status_code <= 526:
        # Магазин є, але відсікає автоматичні запити (Cloudflare в Epic, ліміти itch.io тощо).
        return "protected"
    if status_code in (404, 410):
        return "dead"
    return "unknown"


def suspicious_host(url: str) -> bool:
    """Скорочувачі посилань, «одноразові» доменні зони, не-https."""
    host = _https_host(url)
    if not host:
        return True
    if any(host_matches(host, h) for h in SUSPICIOUS_HOSTS):
        return True
    return host.rsplit(".", 1)[-1] in SUSPICIOUS_TLDS


async def check_link(client: httpx.AsyncClient, url: str, expected_domain: str | None = None,
                     allow_any: bool = False) -> tuple[str, str]:
    """Повертає (статус, кінцева_адреса). Тіло сторінки не завантажується.

    Звичайно: старт — довірений домен або партнерський трекер; фініш — лише довірений домен.
    allow_any (статті з пошуку): будь-який https-домен, окрім підозрілих."""
    if allow_any:
        if suspicious_host(url):
            return "blocked", url
    elif not (domain_trust(url, expected_domain) or is_redirector(url)):
        return "blocked", url
    try:
        async with client.stream("GET", url, follow_redirects=True) as r:
            final = str(r.url)
            if allow_any and suspicious_host(final):
                return "blocked", final
            if not allow_any and not domain_trust(final, expected_domain):
                return "blocked", final  # редирект на сторонній сайт
            return classify(r.status_code), final
    except httpx.HTTPError:
        if is_redirector(url):
            return "blocked", url  # трекер не довів, куди веде — не показуємо
        return "unknown", url


async def check_many(client: httpx.AsyncClient,
                     targets: list[tuple[str, str | None, bool]]) -> dict[tuple, tuple[str, str]]:
    """targets — трійки (url, expected_domain, allow_any)."""
    sem = asyncio.Semaphore(MAX_CONCURRENT_CHECKS)

    async def one(t):
        async with sem:
            return t, await check_link(client, *t)

    return dict(await asyncio.gather(*(one(t) for t in targets)))


async def safe_browsing(client: httpx.AsyncClient, urls: list[str]) -> set[str] | None:
    """Множина небезпечних URL за Google Safe Browsing. None, якщо ключ не задано."""
    if not SAFE_BROWSING_KEY or not urls:
        return None
    body = {
        "client": {"clientId": "freeradar", "clientVersion": "1.0"},
        "threatInfo": {
            "threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE",
                            "POTENTIALLY_HARMFUL_APPLICATION"],
            "platformTypes": ["ANY_PLATFORM"],
            "threatEntryTypes": ["URL"],
            "threatEntries": [{"url": u} for u in urls[:500]],
        },
    }
    r = await client.post(
        "https://safebrowsing.googleapis.com/v4/threatMatches:find",
        params={"key": SAFE_BROWSING_KEY}, json=body,
    )
    r.raise_for_status()
    return {m["threat"]["url"] for m in r.json().get("matches", [])}
