"""SQLite-сховище: актуальні пропозиції, голоси користувачів, службові дані."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .models import Offer, utcnow

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def init(path: Path) -> None:
    global _conn
    _conn = sqlite3.connect(path, check_same_thread=False)
    _conn.executescript("""
        CREATE TABLE IF NOT EXISTS offers (id TEXT PRIMARY KEY, data TEXT NOT NULL, first_seen TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS votes (offer_id TEXT PRIMARY KEY, up INTEGER NOT NULL DEFAULT 0,
                                          down INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS vote_log (offer_id TEXT NOT NULL, voter TEXT NOT NULL,
                                             PRIMARY KEY (offer_id, voter));
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS bot_subs (chat_id INTEGER PRIMARY KEY, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS bot_sent (offer_id TEXT PRIMARY KEY);
    """)
    _conn.commit()


def _db() -> sqlite3.Connection:
    if _conn is None:
        raise RuntimeError("db.init() не викликано")
    return _conn


def replace_offers(offers: list[Offer]) -> None:
    """Зберігає свіжий список; зниклі пропозиції видаляються, first_seen зберігається."""
    now = utcnow().isoformat()
    with _lock:
        c = _db()
        ids = [o.id for o in offers]
        for o in offers:
            c.execute(
                "INSERT INTO offers (id, data, first_seen) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET data = excluded.data",
                (o.id, json.dumps(o.to_dict(), ensure_ascii=False), now),
            )
        placeholders = ",".join("?" * len(ids)) or "''"
        c.execute(f"DELETE FROM offers WHERE id NOT IN ({placeholders})", ids)
        c.commit()


def list_offers() -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT o.data, o.first_seen, COALESCE(v.up, 0), COALESCE(v.down, 0) "
            "FROM offers o LEFT JOIN votes v ON v.offer_id = o.id"
        ).fetchall()
    result = []
    for data, first_seen, up, down in rows:
        d = json.loads(data)
        d.update(first_seen=first_seen, votes_up=up, votes_down=down)
        result.append(d)
    return result


def offer_exists(offer_id: str) -> bool:
    with _lock:
        return _db().execute("SELECT 1 FROM offers WHERE id = ?", (offer_id,)).fetchone() is not None


def add_vote(offer_id: str, voter: str, value: int) -> tuple[int, int] | None:
    """Один голос на пропозицію від одного користувача. None — вже голосував."""
    with _lock:
        c = _db()
        try:
            c.execute("INSERT INTO vote_log (offer_id, voter) VALUES (?, ?)", (offer_id, voter))
        except sqlite3.IntegrityError:
            c.rollback()  # інакше незавершена транзакція тримає блокування бази
            return None
        col = "up" if value > 0 else "down"
        c.execute(f"INSERT INTO votes (offer_id, {col}) VALUES (?, 1) "
                  f"ON CONFLICT(offer_id) DO UPDATE SET {col} = {col} + 1", (offer_id,))
        c.commit()
        up, down = c.execute("SELECT up, down FROM votes WHERE offer_id = ?", (offer_id,)).fetchone()
        return up, down


def bot_subscribe(chat_id: int) -> bool:
    """True — нова підписка, False — вже був підписаний."""
    with _lock:
        cur = _db().execute("INSERT OR IGNORE INTO bot_subs (chat_id, created) VALUES (?, ?)",
                            (chat_id, utcnow().isoformat()))
        _db().commit()
        return cur.rowcount > 0


def bot_unsubscribe(chat_id: int) -> bool:
    with _lock:
        cur = _db().execute("DELETE FROM bot_subs WHERE chat_id = ?", (chat_id,))
        _db().commit()
        return cur.rowcount > 0


def bot_subscribers() -> list[int]:
    with _lock:
        return [r[0] for r in _db().execute("SELECT chat_id FROM bot_subs").fetchall()]


def bot_sent_ids() -> set[str]:
    with _lock:
        return {r[0] for r in _db().execute("SELECT offer_id FROM bot_sent").fetchall()}


def bot_mark_sent(ids: list[str]) -> None:
    with _lock:
        _db().executemany("INSERT OR IGNORE INTO bot_sent (offer_id) VALUES (?)", [(i,) for i in ids])
        _db().commit()


def set_meta(key: str, value) -> None:
    with _lock:
        _db().execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                      (key, json.dumps(value, ensure_ascii=False)))
        _db().commit()


def get_meta(key: str, default=None):
    with _lock:
        row = _db().execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else default
