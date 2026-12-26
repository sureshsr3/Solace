import sys
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch, Mock
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent))
import solace_live
import live_browser as b


class BrowserTests(TestCase):
    def setUp(self):
        self.browser = b.Browser()
        self.auth = Mock()
        self.launch = self.enterContext(patch.object(b, "launch"))
        self.profiles = self.enterContext(patch.object(b, "profiles", return_value=[
            ("Default", "Personal"), ("Profile 10", "Work")]))
    def ask(self, text):
        return self.browser.handle(text, self.auth)

    def test_movies(self):
        self.profiles.return_value = [("Default","Self"),("Profile 2","Movies"),
                                      ("Profile 3","Work"),("Profile 5","Work")]
        for phrase in ("2. movies", "Two, Movies.", "Movies", "the second one",
                       "number two", "profile 2", "open the movies profile"):
            self.ask("Open Chrome")
            self.ask(phrase)
            self.launch.assert_called_once_with("Profile 2","")
            self.launch.reset_mock()
        self.ask("Open Chrome")
        self.assertIn("3 or 4",self.ask("Work"))
        self.ask("3 Movies")
        self.ask("unmatched")
        self.assertFalse(self.browser.stage)
        self.launch.assert_not_called()

    def test_full(self):
        self.assertIn("Which", self.ask("Open Chrome."))
        self.launch.assert_not_called()
        self.ask("Profile two.")
        self.launch.assert_called_once_with("Profile 10", "")
        self.ask("Now open a Gmail.")
        self.launch.assert_called_with("Profile 10", b.GMAIL)
        self.launch.reset_mock()
        self.assertIn("address", self.ask("Write a mail to John"))
        self.assertIn("subject", self.ask("john dot doe at example dot com"))
        self.ask("Project update")
        self.ask("Tuesday & Wednesday?")
        self.ask("Change subject.")
        self.assertIn("john dot doe at example dot com", self.ask("Meeting"))
        self.ask("yes")
        self.ask("Send it")
        self.launch.assert_not_called()
        self.ask("Open draft.")
        self.launch.assert_called_once()
        folder,url = self.launch.call_args.args
        self.assertEqual(folder,"Profile 10")
        self.assertEqual(urlparse(url).hostname,"mail.google.com")
        self.assertEqual(parse_qs(urlparse(url).query), dict(to=["john.doe@example.com"],su=["Meeting"],
                           body=["Tuesday & Wednesday?"],view=["cm"],fs=["1"]))
        self.assertFalse(self.browser.body)

    @patch.object(b, "ConversationalProvider")
    def test_assisted(self, provider):
        provider.return_value.generate.return_value = "Can we meet Friday?"
        self.ask("Write an email to test@example.com")
        self.ask("Work")
        self.ask("Meeting")
        self.assertIn("Can we meet Friday?", self.ask("Draft for me a meeting request for Friday"))
        self.launch.assert_not_called()
        self.ask("Cancel")
        self.assertFalse(self.browser.body)

    def test_cancel(self):
        self.ask("Open Chrome and open Gmail and write an email to test@example.com")
        self.assertIn("subject", self.ask("Work"))
        self.ask("Cancel")
        self.assertFalse(self.browser.to)
        self.ask("Open draft")
        self.launch.assert_not_called()

    def test_changed_profile(self):
        self.ask("Open Chrome")
        self.profiles.return_value = []
        self.ask("Work")
        self.launch.assert_not_called()

    def test_other(self):
        self.assertIsNone(self.ask("What time is it?"))
        self.assertIsNone(self.ask("Open Calculator"))
        self.assertFalse(b.address("john@example.com&bcc=someone@example.com"))
        self.ask("Open Gmail")
        self.browser.reset()
        self.ask("Yes")
        self.launch.assert_not_called()

if __name__ == "__main__":
    main()
