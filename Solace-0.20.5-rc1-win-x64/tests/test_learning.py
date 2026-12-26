import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import learning
import main
import permissions
from router import RequestRouter
from session_cache import SessionCache, using_cache
from vault import database


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "learning.db"
        self.enterContext(patch.object(learning, "PATH", self.path))
        self.output = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.router = RequestRouter(Mock())
        self.request = self.enterContext(patch("local_provider.LocalProvider._request",
                                               return_value="private answer"))
        self.profile = self.router.learning
        self.command = self.profile.command

    def test_opt_in_and_undo(self):
        self.router.run("/local first question")
        self.assertIn("on first", self.command("shorter"))
        self.command("on")
        self.assertIn("another", self.command("shorter"))
        self.router.run("/local second question")
        self.command("shorter")
        self.assertIn("another", self.command("longer"))
        self.command("examples")
        self.command("undo")
        self.command("steps")
        self.router.run("/local third question")
        system = self.request.call_args.args[0]["messages"][0]["content"]
        self.assertIn("brief", system)
        self.assertIn("numbered steps", system)
        self.assertNotIn("concrete example", system)
        self.assertIn("No recent", self.command("undo"))
        self.assertFalse(self.path.exists())

    def test_encrypted_scores_only_and_forget(self):
        self.command("on")
        for _ in range(3):
            self.router.run("/local private question")
            self.command("longer")
        self.assertEqual(self.profile.scores, {"length": 2})
        self.command("save")
        self.assertNotIn(b"length", self.path.read_bytes())
        with database(self.path, "learning") as db:
            self.assertEqual(db.execute("SELECT * FROM preferences").fetchall(), [("length", 2)])
        fresh = learning.Learning()
        self.assertFalse(fresh.enabled)
        fresh.command("on")
        self.assertIn("in depth", fresh.instructions())
        fresh.command("forget")
        self.assertFalse(fresh.enabled)
        self.assertEqual(learning._load(), ({}, {}))

    def test_failed_request_and_corrupt_profile(self):
        self.command("on")
        self.router.run("/local private question")
        self.request.side_effect = RuntimeError()
        self.router.run("/local failed question")
        self.assertIn("another", self.command("shorter"))
        self.assertFalse(self.profile.scores)
        self.command("off")
        self.path.write_bytes(b"invalid")
        self.assertIn("unavailable", self.command("on"))
        self.assertFalse(self.profile.enabled)
        self.assertEqual(self.path.read_bytes(), b"invalid")

    def test_only_foreground_local_and_cache_separation(self):
        self.command("on")
        with using_cache(SessionCache()):
            self.router.run("/local Explain gravity")
            self.command("steps")
            self.router.run("/local Explain gravity")
            self.assertEqual(self.request.call_count, 2)
            self.assertIn("numbered steps", str(self.request.call_args))
            self.router.local.generate("document evidence")
            self.assertNotIn("numbered steps", str(self.request.call_args))
            self.router.run("hello")
            self.assertNotIn("numbered steps", str(self.request.call_args))
            self.router.run("Explain gravity")
            self.router.agent.run.assert_called_once_with("Explain gravity")
        self.assertNotIn("/learn", permissions.BACKGROUND)
        self.assertNotIn("/learn", permissions.TOOLS)

    def test_terminal_reset(self):
        commands = ["/learn on", "/local Explain gravity", "/learn examples", "/learn save",
                    "reset", "/learn profile", "exit"]
        with patch("main.terminal_input", side_effect=commands), using_cache(SessionCache()):
            main.command_loop(Mock(), Mock(), Mock())
        self.assertIn("examples | +0 | +1", self.output.getvalue())
        self.assertEqual(learning._load(), ({"examples": 1}, {}))

    def test_feedback_tracks_style_used_and_prevents_duplicate_votes(self):
        self.command("on")
        self.router.run("/local first")
        self.command("shorter")
        self.command("helpful")
        self.assertIn("another", self.command("unhelpful"))
        self.assertEqual(self.profile.ratings, {(0, 0, 0): (1, 1)})
        self.command("undo")
        self.assertFalse(self.profile.ratings)
        self.command("unhelpful")
        self.router.run("/local second")
        self.command("helpful")
        self.assertIn("-1 | +0 | +0 | 1/1 (100%) (current)", self.command("ratings"))
        self.assertIn("+0 | +0 | +0 | 0/1 (0%)", self.command("ratings"))
        self.assertFalse(self.path.exists())

    def test_rating_totals_survive_reopen_and_forget(self):
        self.command("on")
        for vote in ("helpful", "unhelpful", "helpful"):
            self.router.run("/local private prompt")
            self.command(vote)
        self.command("save")
        self.command("off")
        self.assertFalse(self.profile.ratings)
        self.command("on")
        self.assertIn("2/3 (67%)", self.command("ratings"))
        with database(self.path, "learning") as db:
            self.assertEqual(db.execute("SELECT * FROM ratings").fetchall(), [(0,0,0,2,3)])
        self.command("forget")
        self.assertEqual(learning._load(), ({}, {}))

    def test_upgrade_scores_only_and_skip_failed_answer(self):
        with database(self.path, "learning", write=True) as db:
            db.execute("CREATE TABLE preferences(dimension TEXT PRIMARY KEY, score INTEGER)")
            db.execute("INSERT INTO preferences VALUES ('format', 1)")
        self.command("on")
        self.assertEqual(self.profile.scores, {"format": 1})
        self.router.run("/local one")
        self.request.side_effect = RuntimeError()
        self.router.run("/local two")
        self.assertIn("another", self.command("helpful"))
        self.command("save")
        self.assertEqual(learning._load(), ({"format": 1}, {}))

    def test_recommendation_is_a_preview_until_enabled(self):
        self.command("on")
        self.profile.ratings = {(0, 0, 0): (1, 4), (-1, 1, 1): (4, 4)}
        self.assertIn("4/4", self.command("recommend"))
        self.assertEqual(self.profile.instructions(), "")
        self.command("adaptive on")
        self.assertIn("brief", self.profile.instructions())
        self.assertIn("numbered steps", self.profile.instructions())
        self.assertIn("concrete example", self.profile.instructions())
        self.assertIn("4/4 (100%) (current)", self.command("ratings"))
        self.assertFalse(self.profile.scores)
        self.command("adaptive off")
        self.assertEqual(self.profile.instructions(), "")
        self.assertFalse(self.path.exists())

    def test_sparse_conflicting_and_low_ratings_keep_manual_style(self):
        self.command("on")
        self.command("adaptive on")
        for ratings in ({}, {(0,0,0):(0,2), (1,0,0):(10,10)},
                        {(0,0,0):(0,3), (1,0,0):(2,2)},
                        {(0,0,0):(1,4), (1,0,0):(3,5)},
                        {(0,0,0):(8,10), (1,0,0):(9,10)},
                        {(0,0,0):(0,3), (1,0,0):(5,5), (-1,0,0):(5,5)},
                        {(0,0,0):(10,10), (1,0,0):(3,4)}):
            with self.subTest(ratings=ratings):
                self.profile.ratings = ratings
                self.assertEqual(self.profile.style(), (0,0,0))

    def test_saved_history_and_session_only_opt_in(self):
        self.command("on")
        for i in range(3):
            self.router.run("/local question")
            self.command("unhelpful")
        self.command("shorter")
        for i in range(3):
            self.router.run("/local question")
            self.command("helpful")
        self.command("longer")
        self.command("save")
        other = RequestRouter(Mock())
        other.learning.command("on")
        self.assertFalse(other.learning.adaptive)
        other.learning.command("adaptive on")
        other.run("/local new question")
        self.assertIn("Keep the answer brief", str(self.request.call_args))
        other.learning.command("save")
        scores, ratings = learning._load()
        self.assertEqual(scores["length"], 0)
        self.assertEqual(ratings[(-1, 0, 0)], (3, 3))
        other.learning.command("forget")
        self.assertFalse(other.learning.adaptive)
        self.assertEqual(learning._load(), ({}, {}))

    def test_adaptive_feedback_recomputes_and_attributes_original_style(self):
        self.command("on")
        self.profile.ratings = {(0,0,0):(1,4), (-1,0,1):(3,4)}
        self.command("adaptive on")
        self.router.run("/local question")
        self.command("unhelpful")
        self.assertEqual(self.profile.ratings[(-1,0,1)], (3,5))
        self.assertEqual(self.profile.style(), (0,0,0))
        self.command("undo")
        self.assertEqual(self.profile.style(), (-1,0,1))
        self.command("longer")
        self.assertFalse(self.profile.adaptive)
        self.assertEqual(self.profile.style(), (0,0,1))
        self.command("helpful")
        self.assertEqual(self.profile.ratings[(-1,0,1)], (4,5))
        self.command("undo")
        self.command("undo")
        self.assertEqual(self.profile.style(), (0,0,0))
