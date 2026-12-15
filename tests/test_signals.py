"""A made-up project where we can work out every number by hand."""
import unittest

from src import hn, signals

DAY = signals.DAY
LAUNCH_DAY = 20780  # 23 November 2026 as a day number
SUNDAY = (LAUNCH_DAY - 1) * DAY
PROJECT = {"launch_time": LAUNCH_DAY * DAY + 3600}


def weeks(daily):
    """Build GitHub-style weeks from {days after launch: stars}."""
    result = []
    for number in range(4):
        start = SUNDAY + number * 7 * DAY
        days = [daily.get(start // DAY + i - LAUNCH_DAY, 0) for i in range(7)]
        result.append({"week": start, "days": days})
    return result


class TestStars(unittest.TestCase):
    def test_known_numbers(self):
        daily = {0: 10, 1: 10}                      # 20 stars in the launch days
        daily.update({d: 1 for d in range(2, 16)})  # then 1 a day for 14 days
        daily[18] = 100                             # outside the 16-day window
        info = {"stargazers_count": 139}            # 20 + 14 + 100, plus 5 from before
        result = signals.star_signals(PROJECT, info, weeks(daily), (LAUNCH_DAY + 22) * DAY)
        self.assertEqual(result["stars_launch_days"], 20)
        self.assertEqual(result["stars_since_launch"], 34)
        self.assertEqual(result["stars_before_launch"], 5)
        self.assertEqual(result["retention"], 0.086)  # (14+1)/14 a day vs (20+5)/2 a day
        self.assertEqual(result["days_with_stars"], 16)
        self.assertEqual(result["burst_share"], round(20 / 34, 3))

    def test_no_stars_does_not_divide_by_zero(self):
        result = signals.star_signals(PROJECT, {"stargazers_count": 0}, weeks({}), (LAUNCH_DAY + 20) * DAY)
        self.assertIsNone(result["retention"])
        self.assertIsNone(result["burst_share"])


class TestPeople(unittest.TestCase):
    def test_bots_ai_and_team_are_not_outsiders(self):
        def person(who, kind="User"):
            return {"who": who, "type": kind, "contributions": 50 if who == "sam" else 1}

        def issue(who, role="NONE", kind="User", day=1):
            date = "2026-11-%02dT12:00:00Z" % (23 + day)
            return {"who": who, "type": kind, "association": role, "created_at": date, "is_pr": False}

        data = {
            "info": {"owner": "sam"},
            "contributors": [person("sam"), person("bob"), person("claude"),
                             person("dependabot[bot]", "Bot"), person("anon-123", "Anonymous")],
            "issues": [issue("eve"), issue("sam", "OWNER"), issue("tom", "MEMBER"),
                       issue("renovate[bot]", kind="Bot"), issue("late", day=-3)],
            "issues_capped": False,
        }
        result = signals.engagement_signals(PROJECT, data)
        self.assertEqual(result["outside_contributors"], 1)          # only bob
        self.assertEqual(result["outside_issues_after_launch"], 1)   # only eve


class TestComments(unittest.TestCase):
    def test_authors_words_are_left_out_but_replies_to_them_are_kept(self):
        item = {"author": "sam", "children": [
            {"author": "sam", "text": "My intro", "children": [
                {"author": "eve", "text": "I use this &amp; like it"},
                {"author": "sam", "text": "thanks"}]},
            {"author": "bob", "text": "<p>Looks neat</p>"},
            {"author": "x", "text": None}]}
        self.assertEqual(hn.pick_comments(item), ["I use this & like it", "Looks neat"])


if __name__ == "__main__":
    unittest.main()
