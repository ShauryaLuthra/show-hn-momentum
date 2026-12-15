"""Tricky links with known right answers."""
import unittest

from src import normalize


class TestCleanLink(unittest.TestCase):
    def test_messy_forms_of_one_project_all_give_the_same_name(self):
        for link in ["https://GitHub.com/Sam/Tool",
                     "http://www.github.com/sam/tool/",
                     "https://github.com/sam/tool.git",
                     "github.com/sam/tool/tree/main",
                     "https://github.com/sam/tool/blob/main/README.md",
                     "https://github.com/sam/tool?ref=hn#readme",
                     "https://github.com/sam/tool."]:
            self.assertEqual(normalize.clean_link(link), ("sam/tool", None), link)

    def test_things_that_are_not_projects(self):
        for link in ["https://gist.github.com/sam/abc123",
                     "https://sam.github.io/tool/",
                     "https://github.com/sam",
                     "https://github.com/orgs/some-company/repositories",
                     "https://github.com/topics/python",
                     "https://github.com/"]:
            repo, reason = normalize.clean_link(link)
            self.assertIsNone(repo, link)
            self.assertTrue(reason, link)


class TestLinksInPostText(unittest.TestCase):
    def test_hidden_slashes_are_decoded_and_shortened_words_ignored(self):
        text = ('Code: <a href="https:&#x2F;&#x2F;github.com&#x2F;sam&#x2F;very-long-name" rel="nofollow">'
                'https:&#x2F;&#x2F;github.com&#x2F;sam&#x2F;very-lo...</a>')
        self.assertEqual(normalize.links_in_text(text), ["https://github.com/sam/very-long-name"])

    def test_posters_own_project_beats_a_library_they_mention(self):
        links = ["https://github.com/big/library", "https://github.com/sam/tool"]
        repo, left_out = normalize.pick_from_text(links, "Sam")
        self.assertEqual(repo, "sam/tool")
        self.assertEqual(len(left_out), 1)

    def test_pull_request_in_someone_elses_project_is_ignored(self):
        repo, _ = normalize.pick_from_text(["https://github.com/big/library/pull/12"], "sam")
        self.assertIsNone(repo)

    def test_two_strangers_projects_means_we_do_not_guess(self):
        links = ["https://github.com/a/one", "https://github.com/b/two"]
        repo, left_out = normalize.pick_from_text(links, "sam")
        self.assertIsNone(repo)
        self.assertEqual(len(left_out), 2)


class TestSameOwner(unittest.TestCase):
    def test_parts_of_one_persons_project_take_the_first(self):
        links = ["https://github.com/alex/app", "https://github.com/alex/app-android"]
        repo, _ = normalize.pick_from_text(links, "someone-else")
        self.assertEqual(repo, "alex/app")

    def test_the_project_named_in_the_post_wins_over_the_first_link(self):
        links = ["https://github.com/sam/old-thing", "https://github.com/sam/kanly"]
        repo, _ = normalize.pick_from_text(links, "sam", "Learn kanji https://sam.dev/kanly/")
        self.assertEqual(repo, "sam/kanly")


class TestMerge(unittest.TestCase):
    def test_same_project_posted_twice_becomes_one_row(self):
        def post(post_id, time, points):
            return {"objectID": post_id, "created_at_i": time, "points": points,
                    "num_comments": 1, "title": post_id, "author": "sam"}

        rows = normalize.merge([("sam/tool", "link", post("second", 200, 5)),
                                ("sam/tool", "link", post("first", 100, 3))])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["launch_post_id"], "first")  # the earliest is the launch
        self.assertEqual(rows[0]["points"], 5)        # best single post, not 8
        self.assertEqual(rows[0]["total_points"], 8)  # still recorded
        self.assertEqual(rows[0]["posts"], 2)


if __name__ == "__main__":
    unittest.main()
