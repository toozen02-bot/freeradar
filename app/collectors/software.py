"""Безкоштовні ліцензії на програми.

  • Giveaway of the Day — щодня одна платна програма безкоштовно (зазвичай на добу);
  • SharewareOnSale — стрічка активних пропозицій; беремо ЛИШЕ роздачі зі знижкою 100%
    (решта там — платні знижки, зокрема дешеві ключі Windows/Office, які ми не показуємо).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import timedelta
from email.utils import parsedate_to_datetime

import httpx

from ..models import Offer, utcnow
from .websearch import strip_html

GOTD_FEED = "https://feeds.feedburner.com/GiveawayOfTheDay"
SOS_FEED = "https://sharewareonsale.com/product-category/active/feed"
GOTD_MAX_AGE = timedelta(days=2)
_IMG = re.compile(r'<img[^>]+src="(https://[^"]+)"')


def _items(xml: bytes):
    for item in ET.fromstring(xml).iter("item"):
        desc = item.findtext("description") or ""
        try:
            date = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            date = None
        img = _IMG.search(desc)
        yield {
            "title": strip_html(item.findtext("title")),
            "url": (item.findtext("link") or "").strip(),
            "text": strip_html(desc).split("The post ")[0].strip(),
            "date": date,
            "image": img.group(1) if img else None,
        }


def parse_gotd(xml: bytes) -> list[Offer]:
    now, offers = utcnow(), []
    for it in _items(xml):
        if not it["url"] or (it["date"] and now - it["date"] > GOTD_MAX_AGE):
            continue  # роздача на добу — старі вже не діють
        offers.append(Offer(
            title=it["title"], platform="software", source="Giveaway of the Day", section="codes",
            kind="software", url=it["url"], image=it["image"], store="Giveaway of the Day",
            description=it["text"][:220] or None, posted=it["date"].isoformat() if it["date"] else None,
            instructions="Відкрийте сторінку роздачі\nНатисніть Download і встановіть програму в день роздачі\n"
                         "Ключ або активація — за інструкцією на сторінці; після завершення роздачі програма стає платною",
        ))
    return offers


def parse_sos(xml: bytes) -> list[Offer]:
    offers = []
    for it in _items(xml):
        m = re.search(r"\((\d+)% discount\)\s*$", it["title"])
        if not m or m.group(1) != "100" or not it["url"]:
            continue
        offers.append(Offer(
            title=it["title"][: m.start()].strip(), platform="software", source="SharewareOnSale",
            section="codes", kind="software", url=it["url"], image=it["image"], store="SharewareOnSale",
            description=it["text"][:220] or None, posted=it["date"].isoformat() if it["date"] else None,
            instructions="Відкрийте сторінку роздачі\nЛіцензію видають безкоштовно (знижка 100%) — оплату не вводьте\n"
                         "Умови й термін дії ліцензії вказані на сторінці",
        ))
    return offers


async def collect(client: httpx.AsyncClient) -> list[Offer]:
    gotd = await client.get(GOTD_FEED, follow_redirects=True)
    gotd.raise_for_status()
    sos = await client.get(SOS_FEED, follow_redirects=True)
    sos.raise_for_status()
    return parse_gotd(gotd.content) + parse_sos(sos.content)
