"""Pretend GitHub answers, so we can test without the internet."""
import unittest
from unittest import mock

from src import github, normalize


class FakeResponse:
    def __init__(self, status, headers=None, data=None, text="", next_url=None):
        self.status_code, self.headers, self.text = status, headers or {}, text
        self.data = data
        self.links = {"next": {"url": next_url}} if next_url else {}

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeSession:
    def __init__(self, *responses):
        self.responses = list(responses)

    def get(self, url, params=None, timeout=None):
        return self.responses.pop(0)


class TestLimits(unittest.TestCase):
    def test_slow_down_means_wait_that_long_then_ask_again(self):
        session = FakeSession(FakeResponse(403, {"Retry-After": "7"}), FakeResponse(200, data=[]))
        with mock.patch("time.sleep") as sleep:
            self.assertEqual(github.get(session, "x").status_code, 200)
        sleep.assert_called_once_with(7)

    def test_no_requests_left_means_wait_until_the_reset_time(self):
        refused = FakeResponse(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1100"})
        with mock.patch("time.time", return_value=1000):
            self.assertEqual(github.seconds_to_wait(refused), 101)


class TestMissingThings(unittest.TestCase):
    def test_deleted_or_private_project_is_marked_unavailable(self):
        record = github.fetch_repo(FakeSession(FakeResponse(404)), "sam/gone", 0)
        self.assertEqual(record["status"], "unavailable")

    def test_empty_project_has_zero_commits(self):
        self.assertEqual(github.get_list(FakeSession(FakeResponse(409)), "x"), ([], False))

    def test_very_long_list_is_cut_off_and_flagged(self):
        pages = [FakeResponse(200, data=[1], next_url="more") for _ in range(github.MAX_PAGES)]
        items, stopped_early = github.get_list(FakeSession(*pages), "x")
        self.assertEqual(len(items), github.MAX_PAGES)
        self.assertTrue(stopped_early)


class TestOnlyMentioned(unittest.TestCase):
    LAUNCH = 1795600000  # late November 2026

    def row(self, repo, found_in="text", title="A map tour of Texas", url="https://tour.example"):
        return {"repo": repo, "found_in": found_in, "title": title, "url": url,
                "author": "sam", "launch_time": self.LAUNCH}

    def test_old_tool_with_no_link_to_the_poster_is_dropped(self):
        self.assertTrue(normalize.is_only_mentioned(self.row("mapco/storytelling"), "2019-01-01T00:00:00Z"))

    def test_everything_else_is_kept(self):
        old, new = "2019-01-01T00:00:00Z", "2026-11-01T00:00:00Z"
        self.assertFalse(normalize.is_only_mentioned(self.row("mapco/storytelling"), new))
        self.assertFalse(normalize.is_only_mentioned(self.row("sam/oldtool"), old))
        self.assertFalse(normalize.is_only_mentioned(self.row("x/texas-map"), old))
        self.assertFalse(normalize.is_only_mentioned(self.row("x/y", found_in="link"), old))


if __name__ == "__main__":
    unittest.main()
