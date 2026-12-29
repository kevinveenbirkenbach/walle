import unittest

from tests.check.needed._origin import Origin

GROWING = "scripts/pi/grow/part"
PAGE = "docs/page.md"


class LongTest(Origin):
    step = "journey"

    def test_a_push_of_several_commits_is_compared_from_its_first_one(self):
        self.commit(GROWING)
        self.commit("docs/other.md")
        self.commit(PAGE)
        self.assertEqual(self.needed("push"), "needed=true")

    def test_a_push_that_leaves_growing_alone_skips_the_long_test(self):
        self.commit("docs/other.md")
        self.commit(PAGE)
        self.assertEqual(self.needed("push"), "needed=false")

    def test_a_push_of_one_commit(self):
        self.commit(GROWING)
        self.assertEqual(self.needed("push"), "needed=true")

    def test_a_push_of_a_merged_pull_request(self):
        self.merged(GROWING, PAGE)
        self.assertEqual(self.needed("push"), "needed=true")

    def test_a_push_that_makes_the_branch_runs_the_long_test(self):
        self.commit(PAGE)
        self.before = "0" * 40
        self.assertEqual(self.needed("push"), "needed=true")

    def test_a_pull_request_is_compared_with_the_main_it_is_merged_into(self):
        self.merged(PAGE)
        self.assertEqual(self.needed("pull_request"), "needed=false")


del Origin


if __name__ == "__main__":
    unittest.main()
