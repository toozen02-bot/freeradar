"""Збирає статичну версію FreeRadar для безкоштовного хостингу (GitHub Pages).

    python build_static.py --out _site --site-url https://USER.github.io/freeradar/

Що робить:
  1. запускає той самий конвеєр, що й сервер: збір → перевірка посилань → оцінка надійності;
  2. пише data/offers.json, який читає інтерфейс;
  3. генерує index.html з уже вписаним текстом пропозицій (щоб Google бачив вміст),
     метатегами, Open Graph, тегом підтвердження Google, robots.txt і sitemap.xml;
  4. зберігає невеликий стан у state/ (коли роздачу побачили вперше, що вже надіслано в Telegram).

Змінні середовища (усі необов'язкові):
  SITE_URL, GOOGLE_SITE_VERIFICATION, TELEGRAM_BOT_TOKEN + TELEGRAM_CHANNEL_ID,
  а також ключі джерел з .env.example (BRAVE_API_KEY, REDDIT_*, ADMITAD_* …).
"""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE_DIR = ROOT / "state"

# База — тимчасова: між запусками зберігаємо лише маленький JSON-стан.
_tmp = tempfile.mkdtemp(prefix="freeradar-")
os.environ["DB_PATH"] = str(Path(_tmp) / "build.db")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "")  # сервер-бот у статичному режимі не запускаємо

from app import db  # noqa: E402
from app.bot import format_offer, pick_new  # noqa: E402
from app.config import DB_PATH  # noqa: E402
from app.main import reliability  # noqa: E402
from app.models import utcnow  # noqa: E402
from app.service import refresh  # noqa: E402

PRIVATE_FIELDS = {"expected_domain", "allow_any", "trust_hint"}
TITLE = "FREEradar — безкоштовні ігри Epic і Steam, промокоди та знижки, ШІ безкоштовно"
DESCRIPTION = ("Перевірені безкоштовні ігри Epic Games, Steam, GOG, ігрові промокоди й лут, безкоштовні програми, "
               "акції ROZETKA, Prom, AliExpress, Temu, коди Glovo, Bolt, MEGOGO та безкоштовні тарифи ChatGPT, "
               "Claude, Gemini. Оновлення щогодини, лише офіційні сайти.")


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def prepare_offers(offers: list[dict], first_seen: dict[str, str], had_state: bool) -> list[dict]:
    now = utcnow()
    for o in offers:
        o["first_seen"] = first_seen.setdefault(o["id"], o["first_seen"])
        o["reliability"] = reliability(o)
        o["is_new"] = had_state and now - datetime.fromisoformat(o["first_seen"]) < timedelta(hours=24)
        for f in PRIVATE_FIELDS:
            o.pop(f, None)
    offers.sort(key=lambda o: (o["status"] != "active", o["end"] or "9999", -o["reliability"]))
    return offers


# ------------------------------------------------------------------ HTML
SECTIONS = [
    ("Безкоштовні ігри зараз", lambda o: o["section"] == "games" and o["status"] == "active"),
    ("Скоро стануть безкоштовними", lambda o: o["section"] == "games" and o["status"] == "upcoming"),
    ("Ігрові промокоди та лут", lambda o: o.get("platform") == "loot"),
    ("Безкоштовні програми", lambda o: o.get("platform") == "software"),
    ("ШІ безкоштовно: тарифи та знахідки", lambda o: o.get("platform") == "ai" or o.get("category") == "ai"),
    ("Акції магазинів і сервісів", lambda o: o.get("platform") == "shop" or o.get("category") in ("shop", "service")),
]


def _e(s) -> str:
    return html.escape(str(s or ""), quote=True)


def prerender(offers: list[dict]) -> str:
    """Прості картки в HTML: їх бачать Google і люди без JavaScript. JS потім замінює їх на повні."""
    out = []
    for title, pred in SECTIONS:
        items = [o for o in offers if pred(o)][:40]
        if not items:
            continue
        out.append(f'<h2 class="seo-h">{_e(title)} ({len(items)})</h2>')
        for o in items:
            url = o["url"] if str(o.get("url", "")).startswith("https://") else ""
            end = f" · до {_e(o['end'][:10])}" if o.get("end") else ""
            worth = f" · <s>{_e(o['worth'])}</s>" if o.get("worth") else ""
            out.append(
                '<article class="card seo-card"><div class="body">'
                f'<h3 class="title">{_e(o["title"])}</h3>'
                f'<div class="meta">{_e(o.get("store") or o.get("platform"))}{worth}{end}</div>'
                + (f'<a class="btn-claim" href="{_e(url)}" rel="noopener nofollow" target="_blank">Відкрити</a>' if url else "")
                + "</div></article>")
    return "\n".join(out)


def build_html(template: str, offers: list[dict], site_url: str, verification: str) -> str:
    page = template.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
    page = page.replace('<a class="logo" href="/">', '<a class="logo" href="./">')
    head = [
        f'<meta name="description" content="{_e(DESCRIPTION)}">',
        '<meta name="robots" content="index, follow">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="FREEradar">',
        '<meta name="application-name" content="FREEradar">',
        '<meta name="apple-mobile-web-app-title" content="FREEradar">',
        f'<meta property="og:title" content="{_e(TITLE)}">',
        f'<meta property="og:description" content="{_e(DESCRIPTION)}">',
        '<meta property="og:locale" content="uk_UA">',
    ]
    if site_url:
        head += [f'<link rel="canonical" href="{_e(site_url)}">', f'<meta property="og:url" content="{_e(site_url)}">']
    if verification:
        head.append(f'<meta name="google-site-verification" content="{_e(verification)}">')
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": "FREEradar",
          "alternateName": ["FREE radar", "FreeRadar", "Фрірадар"],
          "description": DESCRIPTION, "inLanguage": "uk", **({"url": site_url} if site_url else {})}
    head.append('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
                + "</script>")
    page = page.replace(
        "<title>FREEradar — перевірені безкоштовні ігри</title>",
        f"<title>{_e(TITLE)}</title>\n  " + "\n  ".join(head))
    page = page.replace('<section class="grid" id="grid" aria-live="polite"></section>',
                        f'<section class="grid" id="grid" aria-live="polite">\n{prerender(offers)}\n</section>')
    page = page.replace('<script src="static/app.js"></script>',
                        '<script>window.FR_STATIC = true;</script>\n  <script src="static/app.js"></script>')
    return page


def build_sitemap(site_url: str, now: datetime) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f'  <url><loc>{_e(site_url)}</loc><lastmod>{now.strftime("%Y-%m-%d")}</lastmod>'
            '<changefreq>hourly</changefreq><priority>1.0</priority></url>\n</urlset>\n')


# ------------------------------------------------------------------ Telegram-канал
async def post_to_channel(offers: list[dict], sent: list[str]) -> list[str]:
    """Публікує нові роздачі в Telegram-канал (бот має бути адміном каналу)."""
    token, channel = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHANNEL_ID")
    ids = [o["id"] for o in offers]
    if not token or not channel:
        return sent
    if not sent:  # перший запуск: запам'ятовуємо наявне, нічого не шлемо
        return ids
    new = pick_new(offers, set(sent))
    if new:
        import httpx
        text = "<b>🆕 Нові роздачі</b>\n\n" + "\n\n".join(format_offer(o) for o in new[:10])
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"https://api.telegram.org/bot{token}/sendMessage", json={
                "chat_id": channel, "text": text[:4096], "parse_mode": "HTML", "disable_web_page_preview": True})
            if not r.json().get("ok"):
                print("Telegram: не вдалося надіслати:", r.json().get("description"), file=sys.stderr)
                return sent
    return sorted(set(sent) | set(ids))[-5000:]


# ------------------------------------------------------------------ main
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="_site")
    ap.add_argument("--site-url", default=os.getenv("SITE_URL", ""))
    args = ap.parse_args()
    site_url = args.site_url.rstrip("/") + "/" if args.site_url else ""
    out = Path(args.out)

    db.init(DB_PATH)
    summary = asyncio.run(refresh())

    first_seen_path = STATE_DIR / "first_seen.json"
    had_state = first_seen_path.exists()
    first_seen = load_json(first_seen_path, {})
    offers = prepare_offers(db.list_offers(), first_seen, had_state)
    current = {o["id"] for o in offers}
    save_json(first_seen_path, {k: v for k, v in first_seen.items() if k in current})

    sent_path = STATE_DIR / "telegram_sent.json"
    sent = asyncio.run(post_to_channel(offers, load_json(sent_path, [])))
    if os.getenv("TELEGRAM_CHANNEL_ID"):
        save_json(sent_path, sent)

    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "static", out / "static")
    (out / "static" / "index.html").unlink()
    # public/ копіюється в корінь сайту як є (файл підтвердження Google Search Console тощо)
    public = ROOT / "public"
    if public.is_dir():
        shutil.copytree(public, out, dirs_exist_ok=True)
    now = utcnow()
    data = {"offers": offers, "last_refresh": summary, "refresh_minutes": 60, "bot_enabled": False,
            "static": True, "generated_at": now.isoformat()}
    (out / "data").mkdir()
    (out / "data" / "offers.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    template = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    (out / "index.html").write_text(
        build_html(template, offers, site_url, os.getenv("GOOGLE_SITE_VERIFICATION", "").strip()), encoding="utf-8")
    robots = "User-agent: *\nAllow: /\n" + (f"Sitemap: {site_url}sitemap.xml\n" if site_url else "")
    (out / "robots.txt").write_text(robots, encoding="utf-8")
    if site_url:
        (out / "sitemap.xml").write_text(build_sitemap(site_url, now), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")

    print(f"Готово: {out} — {len(offers)} пропозицій, показано {summary['shown']}, "
          f"відхилено {sum(summary['rejected'].values())}")


if __name__ == "__main__":
    main()
