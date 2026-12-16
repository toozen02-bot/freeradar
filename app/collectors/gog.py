"""GOG: платні ігри, які тимчасово віддають за 0 (знижка 100%)."""
from __future__ import annotations

import httpx

from ..models import Offer

API = "https://catalog.gog.com/v1/catalog"


def _amount(money: dict | None) -> float:
    try:
        return float((money or {}).get("amount", 0))
    except (TypeError, ValueError):
        return 0.0


def parse(data: dict) -> list[Offer]:
    offers: list[Offer] = []
    for p in data.get("products") or []:
        price = p.get("price") or {}
        # Звичайна ціна > 0, а кінцева = 0 → це роздача, а не free-to-play.
        if _amount(price.get("baseMoney")) <= 0 or _amount(price.get("finalMoney")) > 0:
            continue
        if not p.get("storeLink"):
            continue
        offers.append(Offer(
            title=p.get("title", "").strip(),
            platform="gog",
            source="GOG",
            url=p["storeLink"],
            image=p.get("coverHorizontal"),
            worth=price.get("base"),
            kind="dlc" if p.get("productType") == "dlc" else "game",
        ))
    return offers


async def collect(client: httpx.AsyncClient) -> list[Offer]:
    r = await client.get(API, params={
        "limit": "48", "price": "between:0,0", "discounted": "eq:true",
        "productType": "in:game,pack,dlc", "countryCode": "UA",
        "locale": "en-US", "currencyCode": "USD", "order": "desc:trending",
    })
    r.raise_for_status()
    return parse(r.json())
