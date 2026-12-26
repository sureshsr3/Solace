"""Local routing tests. No actual microphone, desktop actions or web requests."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import solace_live as live


class LiveTest(unittest.TestCase):
    def test_spoken_minutes(self):
        from live_alarm import parse_time
        now = live.datetime(2026, 12, 23, 17, 4)
        for phrase in ("5.10 pm", "5 10 p.m.", "5:10 PM", "five ten p.m."):
            self.assertEqual(parse_time(phrase, now)[0], now.replace(minute=10))
        for phrase in ("5.70 pm", "5 10", "1.5 hours"):
            self.assertIsNone(parse_time(phrase, now))

    @patch("live_alarm.threading.Timer")
    def test_alarm_dialogue(self, timer):
        alarm = live.Alarm(Mock(), lambda: True)
        def ask(text):
            return live.respond(text, self.old, None, self.authorize, False, alarm)
        self.assertIn("not monitoring", ask("Can you keep an eye on it?"))
        self.assertIn("What time", ask("Can you set the alarm?"))
        self.assertIn("No alarm", ask("No."))
        timer.assert_not_called()
        self.assertIn("Alarm set", ask("Set an alarm in ten minutes."))
        timer.assert_called_once_with(600, alarm.ring)
        timer.return_value.start.assert_called_once()
        ask("Cancel alarm")
        timer.return_value.cancel.assert_called_once()
        self.search.assert_not_called()

    @patch.object(live.audit, "start")
    @patch.object(live, "status")
    @patch.object(live.time, "sleep")
    @patch.object(live, "unlocked", side_effect=[True, False, True])
    @patch.object(live, "windows_identity")
    @patch.object(live, "run_live")
    def test_resume_after_lock(self, run, identity, unlocked, sleep, status, audit):
        def disconnect(user, audio):
            if run.call_count == 1:
                audio.reason = "Windows locked"
                raise live.auth.Locked()
        run.side_effect = disconnect
        live.main()
        sleep.assert_called_once_with(1)
        self.assertEqual(identity.call_count, 2)
        self.assertEqual(run.call_count, 2)

    @patch.object(live.auth, "Owner")
    @patch.object(live, "unlocked", return_value=False)
    def test_windows_login(self, unlocked, owner):
        with self.assertRaises(live.auth.Locked):
            live.windows_identity()
        owner.assert_not_called()
        unlocked.return_value = True
        owner.return_value._load.return_value = {"salt": "version"}
        self.assertEqual(live.windows_identity(), (owner.return_value, "version"))
        owner.return_value.login.assert_not_called()
        owner.return_value._load.side_effect = ValueError
        with self.assertRaises(ValueError):
            live.windows_identity()

    def conversation(self, inputs, expected):
        audio = Mock()
        audio.stop.is_set.return_value = False
        audio.listen.side_effect = inputs
        answers = list(live.questions(audio, self.authorize, self.old))
        self.assertEqual([c.args[0] for c in audio.listen.call_args_list], expected.split())
        return answers, audio

    def test_follow_up_then_silence(self):
        answers, audio = self.conversation(
            ["WAKE", "First", "Second", "", "WAKE", "Stop listening."],
            "wake ask follow follow wake ask")
        self.assertEqual(answers, ["First", "Second"])
        audio.say.assert_not_called()
        audio.release.assert_called_once()

    def test_brief_noise(self):
        answers, audio = self.conversation(["WAKE", "First", False, "Second", "Stop listening"],
                                           "wake ask follow follow follow")
        self.assertEqual(answers, ["First", "Second"])
        audio.say.assert_not_called()

    def test_unclear_follow_up(self):
        answers, audio = self.conversation(["WAKE", "First", None, "Second", "Stop listening"],
                                           "wake ask follow follow follow")
        self.assertEqual(answers, ["First", "Second"])
        audio.say.assert_called_once()

    def test_sleep_clears_history(self):
        answers, _ = self.conversation(
            ["WAKE", "First", "Go to sleep.", "WAKE", "Exit Solace"],
            "wake ask follow wake ask")
        self.assertEqual(answers, ["First"])
        self.assertFalse(self.old)

    def test_retry_without_wake(self):
        answers, audio = self.conversation(["WAKE", "", "First", "Stop listening"],
                                           "wake ask follow follow")
        self.assertEqual(answers, ["First"])
        audio.say.assert_called_once()

    def setUp(self):
        self.search = self.enterContext(patch.object(live, "search_answer", return_value="answer"))
        self.command = self.enterContext(patch.object(live.desktop, "command", return_value="approved"))
        self.authorize = Mock()
        self.old = [{"role": "user", "content": "unrelated old question"}]

    def ask(self, q):
        return live.respond(q, self.old, lambda text: None, self.authorize, True)

    def test_local_clock(self):
        with patch.object(live, "datetime") as clock:
            clock.now.return_value.strftime.return_value = "03:07 PM"
            for q in ("What is your current time?", "What's the time right now?",
                      "Can you tell me what time it is?", "Current time", "Time please",
                      "What’s my local time?", "What time is it now?"):
                self.assertEqual(self.ask(q), "It's 3:07 PM.", q)
        with patch.object(live, "route_allowed", return_value=False):
            self.assertIn("disabled", self.ask("What is your current time?"))
        self.search.assert_not_called()

    def test_search(self):
        for q, query in [("Search for trains", "trains"), ("Research telescopes", "telescopes"),
                         ("What is the latest news?", "What is the latest news"),
                         ("What is the current time in Tokyo?", "What is the current time in Tokyo"),
                         ("Weather in Boston", "Weather in Boston")]:
            self.ask(q)
            self.search.assert_called_with(query)

    def test_private(self):
        self.ask("Search for my password")
        self.ask("What is on my calendar today?")
        self.search.assert_not_called()

    def test_desktop(self):
        self.ask("Open Calculator.")
        self.command.assert_called_once_with("/open", "Calculator")
        self.authorize.assert_called()
        self.search.assert_not_called()

    def test_offline(self):
        self.assertEqual(self.ask("What is 3 + 6?"), "9")
        self.assertIn("It's", self.ask("What time is it?"))
        self.search.assert_not_called()

    def test_lock(self):
        with patch.object(live, "unlocked", return_value=False):
            audio = live.Audio()
            with self.assertRaises(live.auth.Locked):
                audio.start()
            self.assertIsNone(audio.ears)


if __name__ == "__main__":
    unittest.main()
