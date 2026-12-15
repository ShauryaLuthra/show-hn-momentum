"""Checks with known right answers.   Run:  python -m unittest discover tests"""
import unittest
from datetime import datetime, timezone

from src import cache, hn


def utc(day, hour=0, minute=0, second=0):
    return int(datetime(2026, 11, day, hour, minute, second, tzinfo=timezone.utc).timestamp())


class TestWindow(unittest.TestCase):
    def test_week_is_seven_days_with_no_gap_or_overlap(self):
        windows = hn.day_windows()
        self.assertEqual(len(windows), 7)
        self.assertEqual(windows[0][0], utc(23))
        self.assertEqual(windows[-1][1], utc(30))
        for (_, end), (next_start, _) in zip(windows, windows[1:]):
            self.assertEqual(end, next_start)

    def test_post_at_midnight_is_counted_exactly_once(self):
        midnight = utc(24)
        matches = [1 for start, end in hn.day_windows() if start <= midnight < end]
        self.assertEqual(len(matches), 1)

    def test_post_outside_the_week_is_rejected(self):
        with self.assertRaises(RuntimeError):
            hn.check_posts([{"objectID": "1", "created_at_i": utc(22, 23, 59, 59)}])

    def test_same_post_twice_is_rejected(self):
        post = {"objectID": "1", "created_at_i": utc(25)}
        with self.assertRaises(RuntimeError):
            hn.check_posts([post, post])


class TestRemoveEmails(unittest.TestCase):
    def test_email_is_removed_even_inside_lists(self):
        cleaned = cache.remove_emails({"a": ["write to jo.bloggs@example.com now"]})
        self.assertEqual(cleaned, {"a": ["write to [email removed] now"]})

    def test_code_links_and_version_numbers_are_kept(self):
        for text in ["git@github.com:owner/repo", "react@18.2.0"]:
            self.assertEqual(cache.remove_emails(text), text)


if __name__ == "__main__":
    unittest.main()
