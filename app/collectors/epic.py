"""Безкоштовні ігри Epic Games Store з офіційного публічного ендпоінта."""
from __future__ import annotations

import re
from datetime import datetime

import httpx

from ..config import COUNTRY
from ..models import Offer, utcnow

API = "https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions"
FREE_GAMES_PAGE = "https://store.epicgames.com/free-games"


def _slug(el: dict) -> str | None:
    slug = el.get("productSlug")
    if not slug:
        for m in (el.get("offerMappings") or []) + ((el.get("catalogNs") or {}).get("mappings") or []):
            if m.get("pageSlug"):
                slug = m["pageSlug"]
                break
    if slug:
        slug = slug.split("/")[0]
    # У «таємничих» іграх slug буває сміттям на кшталт "[]".
    return slug if slug and re.fullmatch(r"[a-z0-9][a-z0-9\-_]*", slug) else None


def _image(el: dict) -> str | None:
    images = {i.get("type"): i.get("url") for i in el.get("keyImages") or []}
    for t in ("OfferImageWide", "DieselStoreFrontWide", "featuredMedia", "Thumbnail", "OfferImageTall"):
        if images.get(t):
            return images[t]
    return None


def _free_window(offers_block: list) -> tuple[str, str] | None:
    """Повертає (start, end) першої промо-пропозиції зі 100% знижкою."""
    for group in offers_block or []:
        for promo in group.get("promotionalOffers") or []:
            setting = promo.get("discountSetting") or {}
            # discountPercentage == 0 означає «кінцева ціна = 0% від звичайної», тобто безкоштовно.
            if setting.get("discountType") == "PERCENTAGE" and setting.get("discountPercentage") == 0:
                return promo.get("startDate"), promo.get("endDate")
    return None


def parse(data: dict) -> list[Offer]:
    elements = (((data.get("data") or {}).get("Catalog") or {}).get("searchStore") or {}).get("elements") or []
    now = utcnow()
    result: list[Offer] = []
    for el in elements:
        promos = el.get("promotions") or {}
        status, window = "active", _free_window(promos.get("promotionalOffers"))
        if not window:
            status, window = "upcoming", _free_window(promos.get("upcomingPromotionalOffers"))
        if not window:
            continue
        start, end = window
        if end and datetime.fromisoformat(end.replace("Z", "+00:00")) <= now:
            continue
        slug = _slug(el)
        url = f"https://store.epicgames.com/p/{slug}" if slug else FREE_GAMES_PAGE
        price = ((el.get("price") or {}).get("totalPrice") or {}).get("fmtPrice") or {}
        worth = price.get("originalPrice")
        result.append(Offer(
            title=el.get("title", "").strip(),
            platform="epic",
            source="Epic Games API",
            url=url,
            image=_image(el),
            worth=worth if worth and worth not in ("0", "0.00") else None,
            description=(el.get("description") or "").strip() or None,
            kind="dlc" if el.get("offerType") in ("ADD_ON", "DLC") else "game",
            status=status,
            start=start,
            end=end,
        ))
    return result


async def collect(client: httpx.AsyncClient) -> list[Offer]:
    r = await client.get(API, params={"locale": "en-US", "country": COUNTRY, "allowCountries": COUNTRY})
    r.raise_for_status()
    return parse(r.json())
