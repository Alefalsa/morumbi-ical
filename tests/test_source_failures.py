import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from scraper.games import get_morumbi_games
from scraper.shows import _extract_dates, get_show_candidates
from scraper.ticketed_events import get_ticketmaster_events


class SourceFailuresTest(unittest.TestCase):
    def test_games_require_recognizable_calendar_not_upcoming_matches(self) -> None:
        fixture = Path(__file__).with_name("fixture_calendar.html").read_text()
        with patch("scraper.games.fetch", return_value=Mock(text=fixture)):
            self.assertEqual(2, len(get_morumbi_games()))
        with patch("scraper.games.fetch", return_value=Mock(text="<html>Changed</html>")):
            with self.assertRaises(ValueError):
                get_morumbi_games()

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
                else {"return_value": failure}
            )
            with (
                self.subTest(failure=failure),
                patch("scraper.shows._fetch_listing_pages", return_value=[
                    ("Show anunciado", "https://example.com/show"),
                ]),
                patch("scraper.shows._article_text", **article_result),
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
            patch("scraper.shows._article_text", return_value="Show anunciado"),
        ):
            with self.assertRaises(requests.Timeout):
                get_ticketmaster_events()
            with self.assertRaises(requests.Timeout):
                get_show_candidates()


if __name__ == "__main__":
    unittest.main()
