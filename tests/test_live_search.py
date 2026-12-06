"""Live search debounce and stale-result skipping (no display needed)."""
from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from oracle_viewer.live_search import LIVE_DEBOUNCE_MS, LIVE_MIN_CHARS, LiveSearch, should_live_run  # noqa: E402


class LiveSearchHelperTests(unittest.TestCase):
    def test_short_fragments_do_not_live_run_but_empty_browse_does(self):
        self.assertTrue(should_live_run(""))
        self.assertTrue(should_live_run("   "))
        self.assertFalse(should_live_run("a"))
        self.assertFalse(should_live_run("ab"))
        self.assertTrue(should_live_run("abc"))
        self.assertTrue(should_live_run("  mykes "))
        self.assertEqual(LIVE_MIN_CHARS, 3)
        self.assertEqual(LIVE_DEBOUNCE_MS, 250)

    def test_poke_coalesces_keystrokes_to_the_latest_token(self):
        live = LiveSearch(delay_ms=250)
        t1, s1 = live.poke("m")
        self.assertFalse(s1)                          # too short
        t2, s2 = live.poke("my")
        self.assertFalse(s2)
        t3, s3 = live.poke("myk")
        self.assertTrue(s3)
        t4, s4 = live.poke("myke")
        self.assertTrue(s4)
        self.assertFalse(live.token_is_current(t3))   # the earlier schedule is stale
        self.assertTrue(live.token_is_current(t4))
        self.assertGreater(t4, t3)
        self.assertGreater(t3, t2)

    def test_disabled_live_search_never_schedules(self):
        live = LiveSearch(enabled=False)
        token, schedule = live.poke("lantern")
        self.assertFalse(schedule)
        self.assertTrue(live.token_is_current(token))

    def test_stale_search_results_are_ignored(self):
        live = LiveSearch()
        first = live.begin()
        second = live.begin()
        self.assertFalse(live.is_current(first))
        self.assertTrue(live.is_current(second))
        # A late "first" answer must not overwrite "second"
        applied = []
        for seq, text in ((first, "old"), (second, "new")):
            if live.is_current(seq):
                applied.append(text)
        self.assertEqual(applied, ["new"])

    def test_begin_cancels_a_pending_debounce(self):
        live = LiveSearch()
        token, schedule = live.poke("lantern")
        self.assertTrue(schedule)
        live.begin()
        self.assertFalse(live.token_is_current(token))


if __name__ == "__main__":
    unittest.main()
