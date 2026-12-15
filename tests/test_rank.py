"""Made-up projects with verdicts we know in advance."""
import unittest

from src import llm, rank

NOTHING = dict(
    status="ok", found_in="link", points=1, stars_since_launch=2, stars_launch_days=1,
    stars_days_8_to_16=0, stars_before_launch=0, retention=0.05, commits_after_launch=0,
    active_days_after_launch=0, committers_after_launch=0, outside_contributors=0,
    outside_people_after_launch=0, outside_issues_after_launch=0, outside_prs_after_launch=0,
    stars_per_hn_point=2, forks=0, flag_new_repo=False, flag_no_commits_after_launch=True,
    flag_single_contributor=True, flag_burst=False, flag_spiky=False)

STRONG = dict(NOTHING, points=100, stars_since_launch=500, stars_launch_days=200,
              stars_days_8_to_16=150, retention=0.4, commits_after_launch=80,
              active_days_after_launch=12, committers_after_launch=3, outside_contributors=3,
              outside_people_after_launch=8, outside_issues_after_launch=10, forks=40,
              flag_no_commits_after_launch=False, flag_single_contributor=False)


class TestVerdicts(unittest.TestCase):
    def test_strong_project_is_genuine_with_high_confidence(self):
        verdict, _ = rank.decide(STRONG, "no_discussion")
        self.assertEqual(verdict, "Genuine momentum")
        self.assertEqual(rank.confidence(STRONG, verdict), "High")

    def test_big_launch_with_nothing_after_is_inflated(self):
        hype = dict(NOTHING, points=216, stars_since_launch=8)
        self.assertEqual(rank.decide(hype, "no_discussion")[0], "Inflated / short-lived")

    def test_tiny_project_is_too_early_even_if_claude_likes_it(self):
        verdict, _ = rank.decide(NOTHING, "substantive_adoption")
        self.assertEqual(verdict, "Too early to tell")
        self.assertEqual(rank.confidence(NOTHING, verdict), "Low")

    def test_comments_can_tip_only_a_mixed_case(self):
        half = dict(STRONG, active_days_after_launch=1)  # two of three questions pass
        self.assertEqual(rank.decide(half, "no_discussion")[0], "Mixed")
        self.assertEqual(rank.decide(half, "substantive_adoption"), ("Genuine momentum", True))

    def test_comments_cannot_override_a_spike_warning(self):
        spiky = dict(STRONG, active_days_after_launch=1, flag_spiky=True)
        self.assertEqual(rank.decide(spiky, "substantive_adoption")[0], "Mixed")

    def test_more_after_launch_means_a_higher_score(self):
        score = lambda row: sum(rank.WEIGHTS[k] * v for k, v in rank.part_scores(row).items())
        self.assertGreater(score(STRONG), score(NOTHING))


class TestEstablished(unittest.TestCase):
    def test_old_popular_project_is_not_a_new_launch(self):
        old = dict(STRONG, stars_before_launch=5000, repo_age_at_launch_days=900)
        young = dict(STRONG, stars_before_launch=5000, repo_age_at_launch_days=10)
        self.assertTrue(rank.established(old))
        self.assertFalse(rank.established(young))


class TestQuotes(unittest.TestCase):
    def test_invented_quote_is_removed_and_real_one_kept(self):
        comments = ["I’ve been using this daily for a week."]
        quotes = ["I've been using this daily", "This is the best tool ever made"]
        self.assertEqual(llm.real_quotes(quotes, comments), ["I've been using this daily"])


class TestNumberCheck(unittest.TestCase):
    def test_a_number_claude_was_not_given_is_caught(self):
        facts = "Stars: 1990. Days with code changes: 12"
        self.assertEqual(llm.unsupported_numbers("1,990 stars over 12 days.", facts), set())
        self.assertEqual(llm.unsupported_numbers("About 5000 users.", facts), {"5000"})


if __name__ == "__main__":
    unittest.main()
