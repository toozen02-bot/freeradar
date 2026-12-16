"""GamerPower.com: публічне API роздач.

type=game — безкоштовні ігри (itch.io, IndieGala, Epic, Steam…);
type=loot — промокоди, ключі та внутрішньоігровий лут; type=beta — ключі бета-тестів.

Посилання GamerPower — це редиректи. Ми розгортаємо їх до кінцевої адреси
магазину, а перевірка далі відкидає все, що веде не на білий список доменів.
"""
from __future__ import annotations

import asyncio
import html
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import httpx

from ..models import Offer
from ..validators.links import domain_trust

API = "https://www.gamerpower.com/api/giveaways"

_GAME_PLATFORMS = [
    ("epicgames.com", "epic"), ("steampowered.com", "steam"), ("gog.com", "gog"),
    ("itch.io", "itch"), ("indiegala.com", "indiegala"),
]
_PLATFORM_HINTS = [
    ("epic games", "epic"), ("steam", "steam"), ("gog", "gog"),
    ("itch.io", "itch"), ("drm-free", "indiegala"),
]


def _platform(platforms: str, url: str) -> str:
    host = url.lower()
    for needle, name in _GAME_PLATFORMS:
        if needle in host:
            return name
    p = platforms.lower()
    for needle, name in _PLATFORM_HINTS:
        if needle in p:
            return name
    return "other"


def clean_title(title: str) -> str:
    title = re.sub(r"\s*(Steam\s+)?(Key|Keys)?\s*Giveaway\s*$", "", title, flags=re.I)
    title = re.sub(r"\s*\((Epic Games|Steam|GOG|Itch\.?io|IndieGala|PC|DRM-Free)\)\s*$", "", title, flags=re.I)
    return title.strip(" -–:")


def clean_instructions(text: str | None) -> str | None:
    """Прибирає HTML і нумерацію, лишає кроки через перенос рядка."""
    if not text:
        return None
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    steps = [re.sub(r"^\s*\d+[.)]\s*", "", s).strip() for s in re.split(r"\r?\n", text)]
    return "\n".join(s for s in steps if s) or None


def _end(value: str | None) -> str | None:
    if not value or value in ("N/A", "0000-00-00 00:00:00"):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).isoformat()
    except ValueError:
        return None


async def resolve(client: httpx.AsyncClient, url: str, max_hops: int = 6) -> str | None:
    """Іде редиректами (зокрема через партнерські трекери), поки не дійде до сайту з білого списку."""
    for _ in range(max_hops):
        if domain_trust(url):
            return url
        try:
            r = await client.get(url, follow_redirects=False)
        except httpx.HTTPError:
            return None
        location = r.headers.get("location")
        if not r.is_redirect or not location:
            return None
        url = urljoin(url, location)
    return url if domain_trust(url) else None


def parse(items: list) -> list[dict]:
    """Перетворює відповідь API на чернетки (без розгорнутих посилань)."""
    drafts = []
    for it in items or []:
        if str(it.get("status", "")).lower() != "active":
            continue
        worth = it.get("worth")
        drafts.append({
            "title": clean_title(it.get("title", "")),
            "type": str(it.get("type", "")).lower(),
            "platforms": it.get("platforms", ""),
            "open_url": it.get("open_giveaway_url") or it.get("open_giveaway"),
            "image": it.get("image") or it.get("thumbnail"),
            "worth": worth if worth and worth != "N/A" else None,
            "description": it.get("description"),
            "instructions": clean_instructions(it.get("instructions")),
            "end": _end(it.get("end_date")),
        })
    return drafts


async def _fetch(client: httpx.AsyncClient, kind: str) -> list[dict]:
    r = await client.get(API, params={"type": kind})
    if r.status_code == 201:  # API так відповідає, коли роздач цього типу немає
        return []
    r.raise_for_status()
    return parse(r.json())


async def _resolve_all(client: httpx.AsyncClient, drafts: list[dict]) -> list[tuple[dict, str]]:
    sem = asyncio.Semaphore(8)

    async def one(d):
        async with sem:
            return d, (await resolve(client, d["open_url"]) if d["open_url"] else None)

    pairs = await asyncio.gather(*(one(d) for d in drafts))
    return [(d, final) for d, final in pairs if final]  # невідомий сайт — відкидаємо


async def collect(client: httpx.AsyncClient) -> list[Offer]:
    """Безкоштовні ігри."""
    offers = []
    for d, final in await _resolve_all(client, await _fetch(client, "game")):
        offers.append(Offer(
            title=d["title"], platform=_platform(d["platforms"], final), source="GamerPower",
            url=final, image=d["image"], worth=d["worth"], description=d["description"],
            instructions=d["instructions"], end=d["end"],
        ))
    return offers


async def collect_codes(client: httpx.AsyncClient) -> list[Offer]:
    """Ігрові промокоди, ключі, лут і бета-доступи."""
    drafts = await _fetch(client, "loot") + await _fetch(client, "beta")
    offers = []
    for d, final in await _resolve_all(client, drafts):
        host = (urlsplit(final).hostname or "").removeprefix("www.")
        offers.append(Offer(
            title=d["title"], platform="loot", source="GamerPower", section="codes",
            kind="beta" if d["type"] == "beta" else "loot",
            url=final, image=d["image"], worth=d["worth"], description=d["description"],
            instructions=d["instructions"], end=d["end"],
            store=host,
        ))
    return offers
