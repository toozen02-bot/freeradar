"""Тести без мережі: python -m unittest discover tests"""
import unittest
from datetime import timedelta

from app import bot
from app.collectors import admitad, curated, epic, gamerpower, gog, software, steam, websearch
from app.models import Offer, utcnow
from app.service import dedupe, is_expired, url_key
from app.validators.links import classify, clean_url, domain_trust, is_redirector


class LinkTests(unittest.TestCase):
    def test_whitelist(self):
        self.assertEqual(domain_trust("https://store.epicgames.com/p/x"), "official")
        self.assertEqual(domain_trust("https://freebies.indiegala.com/x"), "partner")
        self.assertEqual(domain_trust("https://dev.itch.io/game"), "official")

    def test_rejects_lookalikes_and_http(self):
        self.assertIsNone(domain_trust("https://epicgames.com.evil.ru/free"))
        self.assertIsNone(domain_trust("https://steampowered-gift.com/x"))
        self.assertIsNone(domain_trust("https://notepicgames.com/x"))
        self.assertIsNone(domain_trust("http://store.steampowered.com/app/1"))
        self.assertIsNone(domain_trust("javascript:alert(1)"))

    def test_clean_url(self):
        self.assertEqual(clean_url("https://freebies.indiegala.com/battle-ram?ref=gamerpower&tap_s=1-2"),
                         "https://freebies.indiegala.com/battle-ram")
        self.assertEqual(clean_url("https://a.itch.io/g?id=5&utm_source=x#top"), "https://a.itch.io/g?id=5")

    def test_classify(self):
        self.assertEqual(classify(200), "ok")
        self.assertEqual(classify(403), "protected")
        self.assertEqual(classify(404), "dead")


class CollectorTests(unittest.TestCase):
    def test_epic_free_and_upcoming(self):
        future = (utcnow() + timedelta(days=2)).isoformat()
        now = utcnow().isoformat()
        free = {"discountSetting": {"discountType": "PERCENTAGE", "discountPercentage": 0},
                "startDate": now, "endDate": future}
        half = {"discountSetting": {"discountType": "PERCENTAGE", "discountPercentage": 50},
                "startDate": now, "endDate": future}
        data = {"data": {"Catalog": {"searchStore": {"elements": [
            {"title": "Free Game", "productSlug": "free-game", "keyImages": [],
             "price": {"totalPrice": {"fmtPrice": {"originalPrice": "$9.99"}}},
             "promotions": {"promotionalOffers": [{"promotionalOffers": [free]}]}},
            {"title": "Half Price", "productSlug": "half", "promotions": {"promotionalOffers": [{"promotionalOffers": [half]}]}},
            {"title": "Mystery", "productSlug": "[]", "promotions": {"upcomingPromotionalOffers": [{"promotionalOffers": [free]}]}},
        ]}}}}
        offers = epic.parse(data)
        self.assertEqual([o.title for o in offers], ["Free Game", "Mystery"])
        self.assertEqual(offers[0].url, "https://store.epicgames.com/p/free-game")
        self.assertEqual(offers[1].status, "upcoming")
        self.assertEqual(offers[1].url, epic.FREE_GAMES_PAGE)

    def test_steam_only_100_percent(self):
        html = (
            '<a href="https://store.steampowered.com/app/1/A/?snr=1" data-ds-appid="1">'
            '<span class="title">Game A</span><div data-discount="100"></div>'
            '<div class="discount_original_price">$5</div></a>'
            '<a href="https://store.steampowered.com/app/2/B/" data-ds-appid="2">'
            '<span class="title">F2P B</span><div data-discount="0"></div></a>'
        )
        offers = steam.parse(html)
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].url, "https://store.steampowered.com/app/1/A/")
        self.assertEqual(offers[0].worth, "$5")

    def test_gog_skips_free_to_play(self):
        data = {"products": [
            {"title": "Giveaway", "storeLink": "https://www.gog.com/en/game/x",
             "price": {"base": "$10", "baseMoney": {"amount": "10.00"}, "finalMoney": {"amount": "0.00"}}},
            {"title": "F2P", "storeLink": "https://www.gog.com/en/game/y",
             "price": {"baseMoney": {"amount": "0.00"}, "finalMoney": {"amount": "0.00"}}},
        ]}
        self.assertEqual([o.title for o in gog.parse(data)], ["Giveaway"])

    def test_gamerpower_titles_and_status(self):
        drafts = gamerpower.parse([
            {"title": "Courier (Epic Games) Giveaway", "status": "Active", "worth": "N/A", "end_date": "N/A"},
            {"title": "Old Giveaway", "status": "Expired"},
        ])
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["title"], "Courier")
        self.assertIsNone(drafts[0]["worth"])


class PromoTests(unittest.TestCase):
    def test_partner_domain_and_trackers(self):
        self.assertEqual(domain_trust("https://www.some-shop.ua/x", "some-shop.ua"), "partner")
        self.assertIsNone(domain_trust("https://some-shop.ua.evil.com/x", "some-shop.ua"))
        self.assertTrue(is_redirector("https://ad.admitad.com/g/abc/"))
        self.assertFalse(is_redirector("https://admitad.com.evil.ru/g/abc/"))

    def test_admitad_parse(self):
        data = {"results": [
            {"name": "-15% на техніку", "promocode": "TECH15", "goto_link": "https://ad.admitad.com/g/1/",
             "discount": "15%", "date_end": "2027-01-31 23:59:00",
             "campaign": {"name": "ROZETKA", "site_url": "https://rozetka.com.ua/"}},
            {"name": "Розпродаж", "promocode": "НЕ НУЖЕН", "goto_link": "https://ad.admitad.com/g/2/",
             "campaign": {"name": "Shop", "site_url": "shop.ua"}},
            {"name": "Без посилання", "promocode": "X"},
        ]}
        offers = admitad.parse(data)
        self.assertEqual(len(offers), 2)
        self.assertEqual(offers[0].code, "TECH15")
        self.assertEqual(offers[0].expected_domain, "rozetka.com.ua")
        self.assertTrue(offers[0].end.startswith("2027-01-31"))
        self.assertIsNone(offers[1].code)
        self.assertEqual(offers[1].expected_domain, "shop.ua")

    def test_curated_list_is_safe(self):
        offers = curated.load()
        self.assertGreater(len(offers), 10)
        for o in offers:
            self.assertEqual(domain_trust(o.url), "official", o.url)
            self.assertIn(o.platform, ("shop", "ai"))

    def test_gamerpower_code_titles_and_steps(self):
        self.assertEqual(gamerpower.clean_title("World of Tanks Bonus Code Giveaway"), "World of Tanks Bonus Code")
        self.assertEqual(gamerpower.clean_title("Everwind AW-51 Pack Steam Key Giveaway"), "Everwind AW-51 Pack")
        steps = gamerpower.clean_instructions('1. Click <a href="x">here</a>.\r\n2. Log in &amp; unlock.')
        self.assertEqual(steps, "Click here.\nLog in & unlock.")


class WebSearchTests(unittest.TestCase):
    def setUp(self):
        self.services = websearch.load_services()
        self.now = utcnow()

    def hit(self, title, text="", url="https://news.ycombinator.com/item?id=1", days_ago=1, domain="news.ycombinator.com"):
        return websearch.Hit(title=title, text=text, url=url, date=self.now - timedelta(days=days_ago),
                             origin="Hacker News", domain=domain)

    def test_referral_only_on_official_domain(self):
        h = self.hit("Claude guest pass to share",
                     "Here is my invite: https://claude.ai/referral/AbC123xyz and a fake https://claude-ai.referral.xyz/referral/zzz")
        offers, reason = websearch.analyze(h, self.services, self.now)
        refs = [o for o in offers if o.kind == "referral"]
        self.assertEqual(reason, "ok")
        self.assertEqual([o.url for o in refs], ["https://claude.ai/referral/AbC123xyz"])
        self.assertIn("7 днів", refs[0].instructions)

    def test_scam_posts_rejected(self):
        h = self.hit("Cheap ChatGPT Plus shared account, DM me", "promo code FREEGPT2026")
        self.assertEqual(websearch.analyze(h, self.services, self.now), ([], "scam"))

    def test_code_extraction(self):
        h = self.hit("Perplexity Pro promo code", "Use promo code: PPLX2026 for a free month. The code is FREE.")
        offers, _ = websearch.analyze(h, self.services, self.now)
        self.assertEqual([o.code for o in offers if o.kind == "found_code"], ["PPLX2026"])
        self.assertEqual(offers[0].url, "https://www.perplexity.ai/pro")

    def test_old_and_irrelevant(self):
        old = self.hit("ChatGPT promo code", "code ABC123", days_ago=90)
        self.assertEqual(websearch.analyze(old, self.services, self.now)[1], "old")
        exch = self.hit("Gemini Predictions promo code: trade $20, get $40", url="https://lineups.com/x",
                        domain="lineups.com")
        self.assertEqual(websearch.analyze(exch, self.services, self.now)[1], "irrelevant")
        offtopic = self.hit("The extended Riemann hypothesis", "I asked Claude, it was free to try")
        self.assertEqual(websearch.analyze(offtopic, self.services, self.now)[1], "irrelevant")

    def test_article_and_suspicious_links(self):
        art = self.hit("How to get Claude Pro for free: 3 ways", url="https://felloai.com/claude-free", domain="felloai.com")
        offers, _ = websearch.analyze(art, self.services, self.now)
        self.assertEqual(offers[0].kind, "article")
        self.assertEqual(offers[0].trust_hint, "unverified")
        short = self.hit("Claude Pro free trial offer", url="https://bit.ly/abc", domain="bit.ly")
        self.assertEqual(websearch.analyze(short, self.services, self.now)[1], "suspicious")

    def test_search_config_domains_are_whitelisted(self):
        for svc in self.services:
            self.assertEqual(domain_trust(svc["home"]), "official", svc["home"])


class SoftwareTests(unittest.TestCase):
    def test_sos_only_100_percent(self):
        xml = b"""<rss><channel>
          <item><title>AnyViewer Solo (100% discount)</title><link>https://sharewareonsale.com/s/a</link>
                <pubDate>Tue, 15 Dec 2026 08:00:00 +0000</pubDate><description>Remote desktop</description></item>
          <item><title>Microsoft Windows 11 Pro (90% discount)</title><link>https://sharewareonsale.com/s/w</link>
                <pubDate>Tue, 15 Dec 2026 08:00:00 +0000</pubDate><description>x</description></item>
        </channel></rss>"""
        offers = software.parse_sos(xml)
        self.assertEqual([o.title for o in offers], ["AnyViewer Solo"])

    def test_gotd_skips_old(self):
        from email.utils import format_datetime
        fresh = format_datetime(utcnow() - timedelta(hours=3)).encode()
        old = format_datetime(utcnow() - timedelta(days=5)).encode()
        xml = (b"<rss><channel><item><title>New App</title><link>https://www.giveawayoftheday.com/new/</link><pubDate>"
               + fresh + b"</pubDate><description>&lt;img src=\"https://giveawayoftheday.com/i.png\" /&gt; Text</description></item>"
               b"<item><title>Old App</title><link>https://www.giveawayoftheday.com/old/</link><pubDate>"
               + old + b"</pubDate></item></channel></rss>")
        offers = software.parse_gotd(xml)
        self.assertEqual([o.title for o in offers], ["New App"])
        self.assertEqual(offers[0].image, "https://giveawayoftheday.com/i.png")


class BotTests(unittest.TestCase):
    def offer(self, **kw):
        base = {"id": "a1", "title": "Game <b>X</b>", "section": "games", "status": "active", "kind": "game",
                "platform": "epic", "url": "https://store.epicgames.com/p/x", "store": None}
        base.update(kw)
        return base

    def test_format_escapes_html_and_shows_code(self):
        text = bot.format_offer(self.offer(code="AB<12>", kind="found_code"))
        self.assertIn("Game &lt;b&gt;X&lt;/b&gt;", text)
        self.assertIn("<code>AB&lt;12&gt;</code>", text)
        self.assertIn("не перевірено", text)

    def test_format_skips_non_https_links(self):
        self.assertNotIn("href", bot.format_offer(self.offer(url="javascript:alert(1)")))

    def test_lists_and_new_detection(self):
        offers = [self.offer(), self.offer(id="b2", status="upcoming"),
                  self.offer(id="c3", section="codes", platform="loot", kind="loot"),
                  self.offer(id="d4", section="codes", platform="web", kind="article")]
        self.assertIn("(1)", bot.format_list("games", offers))
        self.assertIn("Зараз нічого немає", bot.format_list("software", offers))
        new = bot.pick_new(offers, sent={"a1"})
        self.assertEqual([o["id"] for o in new], ["c3"])  # не upcoming і не стаття


class ServiceTests(unittest.TestCase):
    def test_dedupe_prefers_first_source(self):
        a = Offer(title="Skull and Bones", platform="epic", source="Epic Games API",
                  url="https://store.epicgames.com/p/skull")
        b = Offer(title="Skull and Bones (Epic Games) Giveaway", platform="epic", source="GamerPower",
                  url="https://store.epicgames.com/en-US/p/skull")
        result, dupes = dedupe([a, b])
        self.assertEqual(dupes, 1)
        self.assertEqual(result[0].source, "Epic Games API")
        self.assertEqual(url_key("https://www.gog.com/en/game/x/"), "gog.com/game/x")

    def test_expired(self):
        past = Offer(title="x", platform="epic", source="s", url="https://store.epicgames.com/p/x",
                     end=(utcnow() - timedelta(hours=1)).isoformat())
        self.assertTrue(is_expired(past, utcnow()))


if __name__ == "__main__":
    unittest.main()
