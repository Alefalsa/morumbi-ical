import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import Mock, patch

from icalendar import Calendar

from build_ics import main
from scraper.ics_writer import build_calendar, read_show_sources
from scraper.shows import Article, ShowEvent, _extract_dates, _fetch_article, get_show_candidates
from scraper.ticketed_events import TicketedEvent


class ArticleDatesTest(unittest.TestCase):
    def test_publication_metadata_and_article_title_are_used(self) -> None:
        html = """
        <meta property="article:published_time" content="2026-12-01T10:00:00Z">
        <h1>Show de BTS no MorumBIS</h1>
        <article>O show de BTS no MorumBIS acontece em 20 de dezembro.
        Os ingressos estão disponíveis para o público nas bilheterias oficiais.
        <a href="https://example.com/original">Fonte</a></article>
        """
        with patch("scraper.shows.fetch", return_value=Mock(text=html)):
            article = _fetch_article(Mock(), "https://example.com", "Leia agora")
        self.assertIsNotNone(article)
        self.assertEqual("Show de BTS no MorumBIS", article.title)
        self.assertEqual(2026, article.published_at.year)
        self.assertIn("https://example.com/original", article.links)
        with patch("scraper.shows.date_cls") as clock:
            clock.today.return_value = date(2026, 12, 7)
            self.assertEqual(
                [date(2026, 12, 20)],
                _extract_dates(article.title, article.body, article.published_at),
            )

    def test_old_yearless_dates_do_not_roll_forward_with_the_run_date(self) -> None:
        body = "O show no MorumBIS acontece em 20 de janeiro. Os ingressos estão disponíveis para o público."
        with patch("scraper.shows.date_cls") as clock:
            clock.today.return_value = date(2026, 12, 7)
            self.assertEqual([], _extract_dates("Show", body, datetime(2025, 1, 1)))
            self.assertEqual([], _extract_dates("Show", body, None))
            retrospective = body.replace("acontece", "aconteceu").replace("janeiro", "janeiro de 2027")
            self.assertEqual([], _extract_dates("Show", retrospective, None))
            explicit = body.replace("janeiro", "janeiro de 2027")
            self.assertEqual([date(2027, 1, 20)], _extract_dates("Show", explicit, None))

    def test_historical_background_does_not_hide_a_new_announcement(self) -> None:
        body = (
            "O MorumBIS recebeu um grande show em 20 de janeiro. "
            "BTS fará novo show em 20 de dezembro de 2026, com venda de ingressos aberta."
        )
        with patch("scraper.shows.date_cls") as clock:
            clock.today.return_value = date(2026, 12, 7)
            self.assertEqual(
                [date(2026, 12, 20)],
                _extract_dates("BTS anuncia novo show", body, datetime(2026, 12, 1)),
            )


class ShowTrackingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.announcement = "https://www.saopaulofc.net/bts/"
        self.notice = "https://www.saopaulofc.net/bts-cancelado/"
        self.other = "https://www.saopaulofc.net/coldplay/"
        self.articles = {
            self.announcement: Article(
                "BTS no MorumBIS",
                "O show de BTS acontece em 20 de dezembro de 2026 no MorumBIS. A venda de ingressos já começou.",
                datetime(2026, 12, 1),
            ),
            self.notice: Article(
                "Show de BTS cancelado",
                "O show de BTS em 20 de dezembro de 2026 no MorumBIS foi cancelado. Os ingressos serão reembolsados.",
                datetime(2026, 12, 5),
            ),
            self.other: Article(
                "Coldplay no MorumBIS",
                "O show de Coldplay acontece em 20 de dezembro de 2026 no MorumBIS. A venda de ingressos já começou.",
                datetime(2026, 12, 1),
            ),
        }
        listing = patch("scraper.shows._fetch_listing_pages", return_value=[("Leia agora", self.other)])
        self.listing = listing.start()
        self.addCleanup(listing.stop)
        articles = patch("scraper.shows._fetch_article", side_effect=lambda session, url, title: self.articles[url])
        self.fetch_article = articles.start()
        self.addCleanup(articles.stop)
        ticketed = patch("scraper.shows.get_all_ticketed_events", return_value=[])
        self.ticketed = ticketed.start()
        self.addCleanup(ticketed.stop)
        dates = patch("scraper.shows.date_cls")
        dates.start().today.return_value = date(2026, 12, 7)
        self.addCleanup(dates.stop)

    def test_known_future_announcement_is_revalidated_outside_discovery_window(self) -> None:
        events = get_show_candidates(known_sources={self.announcement: []})
        self.assertEqual({self.announcement, self.other}, {event.source_url for event in events})

    def test_cancellation_reconciles_matching_news_and_curated_events_only(self) -> None:
        self.listing.return_value = [("Leia agora", url) for url in self.articles]
        curated = "https://example.com/bts"
        self.articles[curated] = self.articles[self.announcement]
        self.ticketed.return_value = [TicketedEvent(
            date(2026, 12, 20), "BTS", "G1", curated, "alta",
        )]
        events = get_show_candidates()
        active = [event for event in events if not event.cancelled]
        self.assertEqual([self.other], [event.source_url for event in active])
        self.assertEqual([self.notice], [event.source_url for event in events if event.cancelled])

    def test_cancellation_notice_is_rechecked_after_it_leaves_discovery_window(self) -> None:
        self.listing.return_value = [("Leia agora", self.announcement), ("Leia agora", self.notice)]
        events = get_show_candidates()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "calendar.ics"
            calendar = build_calendar([], events)
            output.write_bytes(calendar.to_ical())
            self.assertEqual([], calendar.walk("VEVENT"))
            sources = read_show_sources(str(output), date(2026, 12, 7))
            self.assertIn(self.notice, sources)
            self.listing.return_value = [("Leia agora", self.announcement)]
            events = get_show_candidates(known_sources=sources)
            self.assertTrue(all(event.cancelled for event in events))

    def test_curated_source_is_rechecked_for_cancellation(self) -> None:
        curated = "https://example.com/bts"
        self.articles[curated] = self.articles[self.notice]
        self.ticketed.return_value = [TicketedEvent(
            date(2026, 12, 20), "BTS", "G1", curated, "alta",
        )]
        events = get_show_candidates()
        self.assertFalse(any(event.title == "BTS" and not event.cancelled for event in events))
        self.assertTrue(any(event.cancelled for event in events))

    def test_denial_of_cancellation_keeps_the_show(self) -> None:
        self.articles[self.announcement] = Article(
            "BTS no MorumBIS",
            "O show de BTS em 20 de dezembro de 2026 não foi cancelado. Os ingressos continuam válidos.",
            datetime(2026, 12, 6),
        )
        self.listing.return_value = [("Leia agora", self.announcement)]
        events = get_show_candidates()
        self.assertEqual([self.announcement], [event.source_url for event in events if not event.cancelled])

    def test_later_confirmation_is_not_overridden_by_an_old_cancellation(self) -> None:
        self.articles[self.announcement].published_at = datetime(2026, 12, 6)
        self.listing.return_value = [("Leia agora", self.announcement), ("Leia agora", self.notice)]
        events = get_show_candidates()
        self.assertEqual([self.announcement], [event.source_url for event in events if not event.cancelled])

    def test_same_day_confirmations_are_ordered_by_time_and_timezone(self) -> None:
        for confirmed_at, cancelled_at, active in (
            ("2026-12-05T15:00:00", "2026-12-05T10:00:00", True),
            ("2026-12-05T15:00:00-03:00", "2026-12-05T15:00:00+00:00", True),
            ("2026-12-05T10:00:00-03:00", "2026-12-05T15:00:00+00:00", False),
            ("2026-12-05T15:00:00", "2026-12-05T15:00:00+00:00", True),
        ):
            with self.subTest(confirmed_at=confirmed_at, cancelled_at=cancelled_at):
                self.articles[self.announcement].published_at = datetime.fromisoformat(confirmed_at)
                self.articles[self.notice].published_at = datetime.fromisoformat(cancelled_at)
                self.listing.return_value = [("Leia agora", self.announcement), ("Leia agora", self.notice)]
                events = get_show_candidates()
                self.assertEqual(active, any(not event.cancelled for event in events))

    def test_linked_notice_cancels_only_its_explicit_date(self) -> None:
        self.articles[self.announcement].body = (
            "O show de BTS acontece em 20 de dezembro de 2026 no MorumBIS. "
            "Outro show acontece em 21 de dezembro de 2026 no MorumBIS."
        )
        self.articles[self.notice].links = (self.announcement,)
        self.listing.return_value = [("Leia agora", self.announcement), ("Leia agora", self.notice)]
        for known in ({}, {self.notice: [date(2026, 12, 20), date(2026, 12, 21)]}):
            with self.subTest(known=known):
                events = get_show_candidates(known_sources=known)
                self.assertEqual([date(2026, 12, 21)], [event.date for event in events if not event.cancelled])

    def test_notice_link_reconciles_a_renamed_announcement_without_a_date(self) -> None:
        self.articles[self.notice] = Article(
            "Apresentação cancelada",
            "A apresentação foi cancelada. Todos os ingressos serão reembolsados integralmente.",
            datetime(2026, 12, 5),
            links=(self.announcement,),
        )
        self.listing.return_value = [("Leia agora", self.announcement), ("Leia agora", self.notice)]
        events = get_show_candidates()
        self.assertTrue(events)
        self.assertTrue(all(event.cancelled for event in events))

    def test_saved_calendar_sources_support_legacy_and_new_events(self) -> None:
        event = ShowEvent(date(2026, 12, 20), "BTS", self.announcement, "alta")
        for legacy in (False, True):
            with self.subTest(legacy=legacy), tempfile.TemporaryDirectory() as directory:
                calendar = build_calendar([], [event])
                if legacy:
                    del calendar.walk("VEVENT")[0]["url"]
                output = Path(directory) / "calendar.ics"
                output.write_bytes(calendar.to_ical())
                self.assertEqual({self.announcement: []}, read_show_sources(str(output), date(2026, 12, 7)))
                self.assertEqual({}, read_show_sources(str(output), date(2026, 12, 21)))

    def test_dateless_cancellation_survives_a_run_without_the_original_announcement(self) -> None:
        self.articles[self.notice] = Article(
            "Apresentação cancelada",
            "A apresentação foi cancelada. Todos os ingressos serão reembolsados integralmente.",
            datetime(2026, 12, 5),
            links=(self.announcement,),
        )
        self.listing.return_value = [("Leia agora", self.announcement), ("Leia agora", self.notice)]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "calendar.ics"
            for listing in (
                [("Leia agora", self.announcement), ("Leia agora", self.notice)],
                [("Leia agora", self.other)],
                [("Leia agora", self.announcement), ("Leia agora", self.other)],
            ):
                self.listing.return_value = listing
                known = read_show_sources(str(output), date(2026, 12, 7))
                events = get_show_candidates(known_sources=known)
                self.assertFalse(any(
                    event.source_url == self.announcement and not event.cancelled
                    for event in events
                ))
                output.write_bytes(build_calendar([], events).to_ical())
                self.assertIn(self.notice, read_show_sources(str(output), date(2026, 12, 7)))

    def test_full_refresh_preserves_then_cancels_an_announcement_outside_the_window(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "calendar.ics"
            original = ShowEvent(date(2026, 12, 20), "BTS no MorumBIS", self.announcement, "alta")
            output.write_bytes(build_calendar([], [original]).to_ical())
            with (
                patch("sys.argv", ["build_ics.py", "--output", str(output)]),
                patch("build_ics.get_morumbi_games", return_value=[]),
                patch("build_ics.date") as clock,
            ):
                clock.today.return_value = date(2026, 12, 7)
                self.assertEqual(0, main())
                calendar = Calendar.from_ical(output.read_bytes())
                self.assertEqual(2, len(calendar.walk("VEVENT")))
                self.listing.return_value.append(("Leia agora", self.notice))
                self.assertEqual(0, main())
                calendar = Calendar.from_ical(output.read_bytes())
                self.assertEqual([self.other], [str(event["url"]) for event in calendar.walk("VEVENT")])
                self.assertIn(self.notice, read_show_sources(str(output), date(2026, 12, 7)))


if __name__ == "__main__":
    unittest.main()
