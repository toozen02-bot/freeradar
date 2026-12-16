"""Список офіційних сторінок акцій магазинів і безкоштовних тарифів ШІ (app/data/curated.json).

Список ведеться вручну, але кожне посилання перевіряється при кожному оновленні,
тож мертві або підмінені сторінки автоматично зникають."""
from __future__ import annotations

import json
import re
from pathlib import Path

import httpx

from ..models import Offer

DATA = Path(__file__).resolve().parent.parent / "data" / "curated.json"
_COLOR = re.compile(r"#[0-9a-fA-F]{3,8}")


def load(path: Path = DATA) -> list[Offer]:
    data = json.loads(path.read_text(encoding="utf-8"))
    offers = []
    for it in data.get("items", []):
        if it.get("category") not in ("shop", "ai") or not it.get("url") or not it.get("title"):
            continue
        color = it.get("color")
        offers.append(Offer(
            title=it["title"],
            platform=it["category"],
            source="Офіційний сайт",
            section="codes",
            kind="deal" if it["category"] == "shop" else "free_tier",
            url=it["url"],
            store=it.get("store"),
            discount=it.get("discount"),
            description=it.get("description"),
            instructions=it.get("instructions"),
            color=color if color and _COLOR.fullmatch(color) else None,
            verified=data.get("verified"),
        ))
    return offers


async def collect(_client: httpx.AsyncClient) -> list[Offer]:
    return load()
