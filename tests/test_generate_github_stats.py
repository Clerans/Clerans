"""Unit tests for GitHub contribution streak calculation and SVG generation."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import generate_github_stats as ggs


class StreakCalculationTests(unittest.TestCase):
    def test_consecutive_dates_including_today(self) -> None:
        today = date(2026, 12, 11)
        counts = {
            date(2026, 12, 9): 1,
            date(2026, 12, 10): 5,
            date(2026, 12, 11): 3,
        }
        result = ggs.calculate_streaks(counts, today)
        self.assertEqual(result["current_streak"], 3)
        self.assertEqual(result["longest_streak"], 3)
        self.assertEqual(result["last_contribution_date"], date(2026, 12, 11))
        self.assertEqual(result["total_contribution_days"], 3)

    def test_contributions_yesterday_only_keeps_current_streak_alive(self) -> None:
        today = date(2026, 12, 11)
        counts = {
            date(2026, 12, 8): 2,
            date(2026, 12, 9): 4,
            date(2026, 12, 10): 1,
            date(2026, 12, 11): 0,
        }
        result = ggs.calculate_streaks(counts, today)
        self.assertEqual(result["current_streak"], 3)
        self.assertEqual(result["current_start"], date(2026, 12, 8))
        self.assertEqual(result["current_end"], date(2026, 12, 10))
        self.assertEqual(result["longest_streak"], 3)
        self.assertEqual(result["last_contribution_date"], date(2026, 12, 10))

    def test_no_recent_contributions_resets_current_streak(self) -> None:
        today = date(2026, 12, 11)
        counts = {
            date(2026, 12, 5): 3,
            date(2026, 12, 6): 2,
            date(2026, 12, 7): 4,
            date(2026, 12, 8): 1,
            date(2026, 12, 9): 2,
            date(2026, 12, 10): 0,
            date(2026, 12, 11): 0,
        }
        result = ggs.calculate_streaks(counts, today)
        self.assertEqual(result["current_streak"], 0)
        self.assertIsNone(result["current_start"])
        self.assertIsNone(result["current_end"])
        self.assertEqual(result["longest_streak"], 5)
        self.assertEqual(result["last_contribution_date"], date(2026, 12, 9))

    def test_gaps_and_missing_dates_break_streaks_across_all_history(self) -> None:
        today = date(2026, 12, 11)
        # Historical 6-day streak in 2024 across year boundary + missing days in 2026.
        counts = {
            date(2024, 12, 29): 1,
            date(2024, 12, 30): 2,
            date(2024, 12, 31): 1,
            date(2025, 1, 1): 4,
            date(2025, 1, 2): 3,
            date(2025, 1, 3): 1,
            # Missing 2026-12-09 intentionally omitted
            date(2026, 12, 8): 5,
            date(2026, 12, 10): 2,
            date(2026, 12, 11): 1,
        }
        result = ggs.calculate_streaks(counts, today)
        self.assertEqual(result["longest_streak"], 6)
        self.assertEqual(result["longest_start"], date(2024, 12, 29))
        self.assertEqual(result["longest_end"], date(2025, 1, 3))
        self.assertEqual(result["current_streak"], 2)
        self.assertEqual(result["total_contribution_days"], 9)

    def test_zero_contributions_scenario(self) -> None:
        today = date(2026, 12, 11)
        result = ggs.calculate_streaks({date(2026, 12, 10): 0, date(2026, 12, 11): 0}, today)
        self.assertEqual(result["current_streak"], 0)
        self.assertEqual(result["longest_streak"], 0)
        self.assertIsNone(result["last_contribution_date"])
        self.assertEqual(result["total_contribution_days"], 0)

    def test_flatten_calendar_days_deduplicates_and_filters_future_dates(self) -> None:
        weeks = [
            {
                "contributionDays": [
                    {"date": "2026-12-10", "contributionCount": 2},
                    {"date": "2026-12-11", "contributionCount": 4},
                ]
            },
            {
                "contributionDays": [
                    {"date": "2026-12-10", "contributionCount": 5},
                    {"date": "2026-12-12", "contributionCount": 9},
                ]
            },
        ]
        counts = ggs.flatten_calendar_days(weeks, max_date=date(2026, 12, 11))
        self.assertEqual(counts, {date(2026, 12, 10): 5, date(2026, 12, 11): 4})


class AuthTimezoneAndSvgTests(unittest.TestCase):
    def test_default_and_custom_timezone(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(str(ggs.resolve_timezone()), "Asia/Colombo")
        with mock.patch.dict(os.environ, {"STREAK_TIMEZONE": "UTC"}, clear=True):
            self.assertEqual(str(ggs.resolve_timezone()), "UTC")
        with self.assertRaises(ValueError):
            ggs.resolve_timezone("Invalid/Timezone")

    def test_missing_token_fails_clearly_without_generating_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {}, clear=True):
                with mock.patch.object(sys, "argv", ["generate_github_stats.py", "--assets-dir", tmp]):
                    exit_code = ggs.main()
            self.assertEqual(exit_code, 2)
            self.assertFalse((Path(tmp) / "contribution-streak.svg").exists())

    def test_svg_generation_and_validation_with_real_and_zero_data(self) -> None:
        today = date(2026, 12, 11)
        streak = ggs.calculate_streaks(
            {
                date(2026, 12, 9): 1,
                date(2026, 12, 10): 5,
                date(2026, 12, 11): 2,
            },
            today,
        )
        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / "contribution-streak.svg"
            ggs.generate_streak_card(streak, today, svg_path)
            ggs.validate_svg(svg_path)
            content = svg_path.read_text(encoding="utf-8")
            root = ET.fromstring(content)
            self.assertTrue(root.tag.endswith("svg"))
            self.assertIn("3 days", content)
            self.assertIn("December 11, 2026", content)
            self.assertIn("3 ACTIVE DAYS", content)

            zero_svg = Path(tmp) / "zero.svg"
            ggs.generate_streak_card(ggs.calculate_streaks({}, today), today, zero_svg)
            ggs.validate_svg(zero_svg)
            zero_content = zero_svg.read_text(encoding="utf-8")
            self.assertIn("0 days", zero_content)
            self.assertIn("No contributions yet", zero_content)

    def test_get_contribution_history_queries_every_year(self) -> None:
        tz = ggs.resolve_timezone("Asia/Colombo")
        responses = [
            {
                "user": {
                    "createdAt": "2024-06-16T05:20:49Z",
                    "contributionsCollection": {"contributionYears": [2026, 2025, 2024]},
                }
            },
            {
                "user": {
                    "contributionsCollection": {
                        "contributionCalendar": {
                            "weeks": [{"contributionDays": [{"date": "2024-12-31", "contributionCount": 2}]}]
                        }
                    }
                }
            },
            {
                "user": {
                    "contributionsCollection": {
                        "contributionCalendar": {
                            "weeks": [{"contributionDays": [{"date": "2025-01-01", "contributionCount": 3}]}]
                        }
                    }
                }
            },
            {
                "user": {
                    "contributionsCollection": {
                        "contributionCalendar": {
                            "weeks": [{"contributionDays": [{"date": "2026-12-11", "contributionCount": 4}]}]
                        }
                    }
                }
            },
        ]
        with mock.patch.object(ggs, "graphql_request", side_effect=responses) as mocked_gql:
            counts, today_local = ggs.get_contribution_history(
                "Clerans",
                "dummy-token",
                tz,
                now=datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc),
            )
        self.assertEqual(mocked_gql.call_count, 4)
        self.assertEqual(today_local, date(2026, 12, 11))
        streak = ggs.calculate_streaks(counts, today_local)
        self.assertEqual(streak["longest_streak"], 2)
        self.assertEqual(streak["current_streak"], 1)
        self.assertEqual(streak["last_contribution_date"], date(2026, 12, 11))

    def test_readme_references_streak_svg_below_stats_gif(self) -> None:
        readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
        gif_pos = readme.find("./assets/github-stats.gif")
        streak_pos = readme.find("./assets/contribution-streak.svg")
        self.assertNotEqual(gif_pos, -1)
        self.assertNotEqual(streak_pos, -1)
        self.assertGreater(streak_pos, gif_pos)
        self.assertNotIn("contribution-graph.svg", readme)


if __name__ == "__main__":
    unittest.main()
