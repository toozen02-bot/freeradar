"""Steam: товари зі знижкою 100% (free to keep) з публічного пошуку магазину."""
from __future__ import annotations

import html
import re

import httpx

from ..config import COUNTRY
from ..models import Offer

SEARCH = "https://store.steampowered.com/search/results/"
# category1: 998 — ігри, 21 — DLC
CATEGORIES = {"998": "game", "21": "dlc"}

_ROW = re.compile(r'<a href="(?P<href>https://store\.steampowered\.com/[^"]+)"(?P<body>.*?)</a>', re.S)
_APPID = re.compile(r'data-ds-appid="(\d+)"')
_TITLE = re.compile(r'<span class="title">(.*?)</span>', re.S)
_DISCOUNT = re.compile(r'data-discount="(\d+)"')
_ORIGINAL = re.compile(r'discount_original_price">(.*?)</div>', re.S)
_IMG = re.compile(r'<img src="([^"]+)"')


def parse(results_html: str, kind: str = "game") -> list[Offer]:
    offers: list[Offer] = []
    for m in _ROW.finditer(results_html):
        body = m.group("body")
        discount = _DISCOUNT.search(body)
        title = _TITLE.search(body)
        if not discount or discount.group(1) != "100" or not title:
            continue  # потрібні лише справжні роздачі (-100%), а не free-to-play
        appid = _APPID.search(body)
        image = None
        if appid and "," not in appid.group(1):
            image = f"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{appid.group(1)}/header.jpg"
        elif (img := _IMG.search(body)):
            image = img.group(1)
        original = _ORIGINAL.search(body)
        offers.append(Offer(
            title=html.unescape(title.group(1)).strip(),
            platform="steam",
            source="Steam",
            url=m.group("href").split("?")[0],
            image=image,
            worth=html.unescape(original.group(1)).strip() if original else None,
            kind=kind,
        ))
    return offers


async def collect(client: httpx.AsyncClient) -> list[Offer]:
    result: list[Offer] = []
    for category, kind in CATEGORIES.items():
        r = await client.get(SEARCH, params={
            "maxprice": "free", "specials": "1", "infinite": "1", "count": "100",
            "category1": category, "cc": COUNTRY.lower(), "l": "english",
        })
        r.raise_for_status()
        result.extend(parse(r.json().get("results_html", ""), kind))
    return result
