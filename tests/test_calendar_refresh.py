import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import requests
from icalendar import Calendar

from build_ics import main
from scraper.games import parse_calendar_html
from scraper.ics_writer import build_calendar, write_ics
from scraper.shows import ShowEvent


class CalendarRefreshTest(unittest.TestCase):
    def test_description_records_successful_check_time(self) -> None:
        checked_at = datetime(2026, 12, 7, 16, 0, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))
        with patch("scraper.ics_writer.datetime") as clock:
            clock.now.return_value = checked_at
            calendar = Calendar.from_ical(build_calendar([], []).to_ical())

        self.assertIn(
            "Última verificação bem-sucedida: 2026-12-07T16:00:00-03:00",
            str(calendar["x-wr-caldesc"]),
        )

    def test_successful_refresh_removes_absent_events_even_when_empty(self) -> None:
        fixture = Path(__file__).with_name("fixture_calendar.html").read_text()
        games = parse_calendar_html(fixture)
        upcoming = ShowEvent(date(2026, 12, 10), "Show", "https://example.com", "alta")
        for shows in ([], [upcoming]):
            with self.subTest(shows=shows), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "calendar.ics"
                output.write_bytes(build_calendar(games, []).to_ical())
                with (
                    patch("sys.argv", ["build_ics.py", "--output", str(output)]),
                    patch("build_ics.date") as clock,
                    patch("build_ics.get_morumbi_games", return_value=games),
                    patch("build_ics.get_show_candidates", return_value=shows),
                ):
                    clock.today.return_value = date(2026, 12, 7)
                    self.assertEqual(0, main())

                calendar = Calendar.from_ical(output.read_bytes())
                self.assertEqual(len(shows), len(calendar.walk("VEVENT")))
                self.assertIn("Última verificação", str(calendar["x-wr-caldesc"]))
                if shows:
                    self.assertIn("Show", str(calendar.walk("VEVENT")[0]["summary"]))

    def test_source_failure_preserves_entire_previous_file(self) -> None:
        upcoming = ShowEvent(date(2026, 12, 10), "Show", "https://example.com", "alta")
        failures = [
            (ValueError("Invalid source structure"), 1),
            (requests.Timeout("Timed out"), 75),
            (requests.ConnectionError("Connection lost"), 75),
            (requests.HTTPError("No response"), 1),
        ]
        for status in (408, 429, 500, 503, 599, 400, 401, 403, 404):
            response = requests.Response()
            response.status_code = status
            failures.append((
                requests.HTTPError(f"HTTP {status}", response=response),
                75 if status in (408, 429, 500, 503, 599) else 1,
            ))
        for source in ("get_morumbi_games", "get_show_candidates"):
            for failure, expected_code in failures:
                with (
                    self.subTest(source=source, failure=failure),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    output = Path(directory) / "calendar.ics"
                    previous = build_calendar([], [upcoming]).to_ical()
                    output.write_bytes(previous)
                    with (
                        patch("sys.argv", ["build_ics.py", "--output", str(output)]),
                        patch("build_ics.get_morumbi_games", return_value=[]),
                        patch("build_ics.get_show_candidates", return_value=[upcoming]),
                        patch(f"build_ics.{source}", side_effect=failure),
                        self.assertLogs("morumbi_ical", level="ERROR"),
                    ):
                        self.assertEqual(expected_code, main())
                    self.assertEqual(previous, output.read_bytes())

    def test_serialization_failure_does_not_truncate_previous_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "calendar.ics"
            previous = build_calendar([], []).to_ical()
            output.write_bytes(previous)
            calendar = build_calendar([], [])
            with patch.object(calendar, "to_ical", side_effect=ValueError("Invalid calendar")):
                with self.assertRaises(ValueError):
                    write_ics(calendar, str(output))
            self.assertEqual(previous, output.read_bytes())


if __name__ == "__main__":
    unittest.main()
