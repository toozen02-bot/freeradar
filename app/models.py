from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def title_key(title: str) -> str:
    """Нормалізована назва для пошуку дублікатів між джерелами."""
    t = title.lower()
    t = re.sub(r"\((epic games|steam|gog|itch\.io|indiegala)\)", "", t)
    t = re.sub(r"\b(key|keys|codes?)?\s*giveaway\b", "", t)
    return re.sub(r"[^0-9a-zа-яіїєґ]+", "", t)


@dataclass
class Offer:
    title: str
    platform: str            # epic | steam | gog | itch | indiegala | other
    source: str              # звідки дані: "Epic Games API", "Steam", ...
    url: str                 # посилання на офіційну сторінку
    image: str | None = None
    worth: str | None = None             # звичайна ціна, рядком ("$19.99", "600₴")
    description: str | None = None
    kind: str = "game"                   # game | dlc | loot | beta | coupon
    section: str = "games"               # games | codes
    code: str | None = None              # сам промокод, якщо джерело його дає
    discount: str | None = None          # «-20%», «Безкоштовна доставка»…
    store: str | None = None             # назва магазину/партнера
    instructions: str | None = None      # як отримати (по кроках)
    expected_domain: str | None = None   # для магазинів поза білим списком: куди має вести посилання
    color: str | None = None             # фірмовий колір (для карток без зображення)
    verified: str | None = None          # коли умови звірено вручну (YYYY-MM-DD)
    # Знахідки з пошуку в мережі:
    source_url: str | None = None        # пост/стаття, де знайдено
    source_domain: str | None = None
    posted: str | None = None            # коли опубліковано
    trust_hint: str | None = None        # news | community | unverified — якщо домен не в білому списку
    category: str | None = None          # ai | shop | service — до якого розділу належить знахідка
    allow_any: bool = False             # дозволити домен поза білим списком (статті), з фільтром підозрілих
    status: str = "active"               # active | upcoming
    start: str | None = None             # ISO-8601, UTC
    end: str | None = None               # ISO-8601, UTC
    # Заповнює перевірка:
    trust: str | None = None             # official | partner
    link_status: str | None = None       # ok | protected | unknown
    checked_at: str | None = None
    id: str = field(default="")

    def __post_init__(self) -> None:
        if not self.id:
            self.id = hashlib.sha1(f"{self.platform}|{title_key(self.title)}".encode()).hexdigest()[:12]

    def to_dict(self) -> dict:
        return asdict(self)
