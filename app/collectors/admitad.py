"""Admitad: промокоди інтернет-магазинів (ROZETKA, AliExpress, Prom та ін. — які схвалить мережа).

Потрібен власний акаунт вебмайстра в Admitad і ключі API у .env:
ADMITAD_CLIENT_ID, ADMITAD_CLIENT_SECRET, ADMITAD_WEBSITE_ID.
Без ключів джерело просто вимкнене.

Документація: https://developers.admitad.com/
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from ..config import ADMITAD_CLIENT_ID, ADMITAD_CLIENT_SECRET, ADMITAD_REGION, ADMITAD_WEBSITE_ID
from ..models import Offer

TOKEN_URL = "https://api.admitad.com/token/"
COUPONS_URL = "https://api.admitad.com/coupons/website/{w_id}/"
# Так у даних Admitad позначають акції, де код вводити не треба.
NO_CODE = {"", "не нужен", "не потрібен", "not required", "no code", "-"}


class NotConfigured(Exception):
    """Ключі Admitad не задані — джерело вимкнене."""


def is_configured() -> bool:
    return bool(ADMITAD_CLIENT_ID and ADMITAD_CLIENT_SECRET and ADMITAD_WEBSITE_ID)


def _date(value: str | None) -> str | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(value[:19], fmt).replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            continue
    return None


def _domain(site_url: str | None) -> str | None:
    if not site_url:
        return None
    if "://" not in site_url:
        site_url = "https://" + site_url
    host = urlsplit(site_url).hostname
    return host.removeprefix("www.") if host else None


def parse(data: dict) -> list[Offer]:
    offers = []
    for c in data.get("results") or []:
        link = c.get("goto_link")
        campaign = c.get("campaign") or {}
        if not link or not c.get("name"):
            continue
        code = (c.get("promocode") or "").strip()
        if code.lower() in NO_CODE:
            code = ""
        store = campaign.get("name") or c.get("short_name")
        offers.append(Offer(
            title=c["name"].strip(),
            platform="shop",
            source="Admitad",
            section="codes",
            kind="coupon",
            url=link,
            image=c.get("image") or None,
            description=(c.get("description") or "").strip() or None,
            code=code or None,
            discount=(c.get("discount") or "").strip() or None,
            store=store,
            start=_date(c.get("date_start")),
            end=_date(c.get("date_end")),
            # Посилання Admitad — трекер; кінцева сторінка має бути на сайті самого магазину.
            expected_domain=_domain(campaign.get("site_url")),
        ))
    return offers


async def _token(client: httpx.AsyncClient) -> str:
    basic = base64.b64encode(f"{ADMITAD_CLIENT_ID}:{ADMITAD_CLIENT_SECRET}".encode()).decode()
    r = await client.post(TOKEN_URL, headers={"Authorization": f"Basic {basic}"}, data={
        "grant_type": "client_credentials", "client_id": ADMITAD_CLIENT_ID, "scope": "coupons_for_website",
    })
    r.raise_for_status()
    return r.json()["access_token"]


async def collect(client: httpx.AsyncClient) -> list[Offer]:
    if not is_configured():
        raise NotConfigured
    token = await _token(client)
    offers, offset = [], 0
    while True:
        r = await client.get(COUPONS_URL.format(w_id=ADMITAD_WEBSITE_ID),
                             headers={"Authorization": f"Bearer {token}"},
                             params={"limit": 500, "offset": offset, "region": ADMITAD_REGION})
        r.raise_for_status()
        data = r.json()
        offers.extend(parse(data))
        total = (data.get("_meta") or {}).get("count", 0)
        offset += 500
        if offset >= total or offset >= 5000:
            return offers
