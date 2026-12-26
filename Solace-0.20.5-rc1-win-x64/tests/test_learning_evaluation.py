import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import learning
from router import RequestRouter


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "learning.db"
        self.enterContext(patch.object(learning, "PATH", self.path))
        self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.router = RequestRouter(Mock())
        self.router.local.generate = Mock(return_value="private output")
        self.learn = self.router.learning.command

    def test_disabled_and_unrated(self):
        self.router.run("/local test")
        self.assertIn("on first", self.learn("analytics"))
        self.learn("on")
        self.router.run("hello")
        self.router.run("Tell a joke")
        self.assertIn("0 requests", self.learn("analytics"))
        self.router.run("/local test")
        report = self.learn("analytics")
        self.assertIn("Rating coverage: 0/1", report)
        self.assertIn("Helpful this session: no data", report)
        self.assertNotIn("percentage points", report)
        self.assertFalse(self.path.exists())

    def test_outcomes_are_disjoint_and_private(self):
        self.learn("on")
        self.router.local.generate.side_effect = ["4", "8", "", RuntimeError("private"),
                                                  "private output", "private output"]
        for prompt in ("2+2", "2*3", "empty", "offline", "secret question"):
            self.router.run("/local " + prompt)
        self.learn("mistake")
        self.router.run("/local secret question")
        self.learn("correct Cedar")
        self.router.run("/local secret question")
        report = self.learn("analytics")
        self.assertIn("7 requests", report)
        self.assertIn("Model answers 2 | correction matches 1 | withheld 3 | unavailable 1", report)
        self.assertIn("Numeric checks passed: 1/2 (50%)", report)
        self.assertIn("repeated mistakes 1 | user flags 1", report)
        for text in ("private", "Cedar", "secret question", "2+2"):
            self.assertNotIn(text, report)
        self.assertEqual(self.router.local.generate.call_count, 6)

    def test_fixed_baseline_and_restart(self):
        self.learn("on")
        for _ in range(5):
            self.router.run("/local Q")
            self.learn("helpful")
        self.learn("save")
        self.assertIn("before this session: no data", self.learn("analytics"))
        self.learn("off")
        self.learn("on")
        for i in range(5):
            self.router.run("/local Q")
            self.learn("helpful" if i < 3 else "unhelpful")
        self.learn("save")
        self.learn("on")
        report = self.learn("analytics")
        self.assertIn("before this session: 5/5", report)
        self.assertIn("change: -40.0 percentage points", report)
        self.assertIn("Compare /learn ratings", report)
        self.learn("undo")
        self.assertIn("Trend needs", self.learn("analytics"))
        self.learn("forget")
        self.learn("on")
        self.assertIn("0 requests", self.learn("analytics"))
        self.assertIn("before this session: no data", self.learn("analytics"))

    def test_rating_attribution_survives_mode_changes(self):
        self.learn("on")
        self.router.learning.ratings = {(0,0,0):(1,4), (0,0,1):(4,4)}
        self.learn("adaptive on")
        self.router.run("/local one")
        self.learn("adaptive off")
        self.learn("helpful")
        self.learn("undo")
        self.learn("unhelpful")
        self.router.run("/local two")
        self.learn("adaptive on")
        self.learn("helpful")
        report = self.learn("analytics")
        self.assertIn("Manual style | answers 1 | helpful 1/1", report)
        self.assertIn("Adapted style | answers 1 | helpful 0/1", report)
        self.assertIn("Helpful this session: 1/2", report)
