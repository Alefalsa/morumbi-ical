import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from scraper.games import get_morumbi_games
from scraper.shows import Article, _extract_dates, _fetch_listing_pages, get_show_candidates
from scraper.ticketed_events import get_ticketmaster_events


class SourceFailuresTest(unittest.TestCase):
    def test_games_require_recognizable_calendar_not_upcoming_matches(self) -> None:
        fixture = Path(__file__).with_name("fixture_calendar.html").read_text()
        with patch("scraper.games.fetch", return_value=Mock(text=fixture)):
            self.assertEqual(2, len(get_morumbi_games()))
        with patch("scraper.games.fetch", return_value=Mock(text="<html>Changed</html>")):
            with self.assertRaises(ValueError):
                get_morumbi_games()

    def test_games_use_venue_heading_and_reject_missing_venue_structure(self) -> None:
        fixture = Path(__file__).with_name("fixture_calendar.html").read_text()
        extra_text = fixture.replace('<h4 class="local">', '<p>Informações da partida</p><h4 class="local">')
        with patch("scraper.games.fetch", return_value=Mock(text=extra_text)):
            self.assertEqual(2, len(get_morumbi_games()))
        changed_venue = fixture.replace('<h4 class="local">', "<p>").replace("</h4>", "</p>")
        with patch("scraper.games.fetch", return_value=Mock(text=changed_venue)):
            with self.assertRaisesRegex(ValueError, "local"):
                get_morumbi_games()

    def test_valid_away_only_schedule_is_not_a_parser_failure(self) -> None:
        fixture = Path(__file__).with_name("fixture_calendar.html").read_text()
        fixture = fixture.replace("MorumBIS", "Vila Belmiro")
        with patch("scraper.games.fetch", return_value=Mock(text=fixture)):
            self.assertEqual([], get_morumbi_games())

    def test_show_listing_failure_is_not_an_empty_schedule(self) -> None:
        with patch("scraper.shows.fetch", side_effect=requests.Timeout("Timed out")):
            with self.assertRaises(requests.Timeout):
                get_show_candidates()
        with patch("scraper.shows.fetch", return_value=Mock(text="<html>Changed</html>")):
            with self.assertRaises(ValueError):
                get_show_candidates()

    def test_show_article_failure_is_not_an_empty_schedule(self) -> None:
        for failure in (requests.Timeout("Timed out"), ""):
            article_result = (
                {"side_effect": failure} if isinstance(failure, Exception)
                else {"return_value": Mock(text=failure)}
            )
            with (
                self.subTest(failure=failure),
                patch("scraper.shows._fetch_listing_pages", return_value=[
                    ("Show anunciado", "https://example.com/show"),
                ]),
                patch("scraper.shows.fetch", **article_result),
            ):
                with self.assertRaises((requests.Timeout, ValueError)):
                    get_show_candidates()

    def test_date_parser_failure_is_not_an_empty_schedule(self) -> None:
        with patch("scraper.shows.search_dates", side_effect=ValueError("Invalid settings")):
            with self.assertRaises(ValueError):
                _extract_dates("Show", "Texto sobre o show e seus ingressos. " * 3, None)

    def test_ticketmaster_failure_reaches_calendar_refresh(self) -> None:
        with (
            patch.dict("os.environ", {"TICKETMASTER_API_KEY": "test-key"}),
            patch("requests.get", side_effect=requests.Timeout("Timed out")),
            patch("scraper.shows._fetch_listing_pages", return_value=[
                ("Show anunciado", "https://example.com/show"),
            ]),
            patch("scraper.shows._fetch_article", return_value=Article("Show anunciado", "Show anunciado")),
        ):
            with self.assertRaises(requests.Timeout):
                get_ticketmaster_events()
            with self.assertRaises(requests.Timeout):
                get_show_candidates()

    def test_only_later_listing_404_is_a_normal_pagination_end(self) -> None:
        listing = '<main><a href="https://www.saopaulofc.net/show/">Show anunciado</a></main>'
        for status in (404, 500):
            response = requests.Response()
            response.status_code = status
            error = requests.HTTPError(response=response)
            with (
                self.subTest(status=status),
                patch("scraper.shows.fetch", side_effect=[Mock(text=listing), error]),
            ):
                if status == 404:
                    self.assertEqual(1, len(_fetch_listing_pages(Mock(), 3)))
                else:
                    with self.assertRaises(requests.HTTPError):
                        _fetch_listing_pages(Mock(), 3)
            with patch("scraper.shows.fetch", side_effect=error):
                with self.assertRaises(requests.HTTPError):
                    _fetch_listing_pages(Mock(), 3)

    def test_removed_known_article_is_not_a_source_outage(self) -> None:
        for status in (404, 410, 500):
            response = requests.Response()
            response.status_code = status
            with (
                self.subTest(status=status),
                patch("scraper.shows._fetch_listing_pages", return_value=[
                    ("Show anunciado", "https://www.saopaulofc.net/show/"),
                ]),
                patch("scraper.shows.fetch", side_effect=requests.HTTPError(response=response)),
                patch("scraper.shows.get_all_ticketed_events", return_value=[]),
            ):
                if status in (404, 410):
                    self.assertEqual([], get_show_candidates())
                else:
                    with self.assertRaises(requests.HTTPError):
                        get_show_candidates()

    def test_ticketmaster_does_not_publish_cancelled_or_postponed_events(self) -> None:
        def event(status):
            return {
                "name": "BTS",
                "dates": {"start": {"localDate": "2026-12-20"}, "status": {"code": status}},
                "_embedded": {"venues": [{"name": "MorumBIS"}]},
            }

        response = Mock()
        response.json.return_value = {
            "_embedded": {"events": [event("cancelled"), event("postponed"), event("onsale")]},
        }
        with (
            patch.dict("os.environ", {"TICKETMASTER_API_KEY": "test-key"}),
            patch("requests.get", return_value=response),
        ):
            self.assertEqual(1, len(get_ticketmaster_events()))


if __name__ == "__main__":
    unittest.main()
