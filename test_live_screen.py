from pathlib import Path
from types import SimpleNamespace
import sys
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import solace_live
import live_screen as s


class ScreenTests(TestCase):
    def setUp(self):
        self.screen = s.Screen()
        self.auth = Mock()
        self.front = self.enterContext(patch.object(s,"foreground",return_value=(SimpleNamespace(key="sample"),{})))
        self.row = dict(text="Next",kind="Button",operation="invoke",id="a"*64)
        self.snapshot = self.enterContext(patch.object(s.reader,"_snapshot",return_value={"rows":[self.row]}))
        self.activate = self.enterContext(patch.object(s.reader,"activate",return_value=True))

    def ask(self, text):
        return self.screen.handle(text,self.auth)

    def test_direct(self):
        self.assertIn("activated",self.ask("Click on the next button"))
        self.activate.assert_called_once()

    def test_numbered_sensitive(self):
        self.row["text"] = "Save"
        self.ask("List buttons")
        self.assertIn("yes",self.ask("Click number one"))
        self.activate.assert_not_called()
        self.ask("yes")
        self.activate.assert_called_once()

    def test_private(self):
        self.front.return_value[0].title="Inbox - Gmail"
        self.assertIn("yes",self.ask("Read this page"))
        self.snapshot.assert_not_called()
        self.ask("cancel")
        self.snapshot.assert_not_called()

    def test_overview(self):
        with patch.object(s.reader,"control_context",return_value=["Button: Next"]), patch.object(s.reader,"capture") as capture:
            self.assertIn("Button: Next", self.ask("What's on my screen?"))
            capture.assert_not_called()

    def test_scroll(self):
        with patch.object(s.desktop_input,"perform",return_value=True) as send:
            self.ask("Scroll down")
            self.assertEqual(send.call_args.args[2].value,"page-down")

    def test_tab_commands(self):
        for phrase in ("Change the tab to next one", "Next tab", "Go to the next tab"):
            self.assertEqual(s.parse(phrase), ("tab", "next-tab"))
        self.assertEqual(s.parse("Switch to the previous tab"), ("tab", "previous-tab"))
        self.assertIsNone(s.parse("What is the next tab?"))
        with patch.object(s.desktop_input, "perform") as send:
            self.assertIn("browser", self.ask("Next tab"))
            send.assert_not_called()
            front = SimpleNamespace(key="chrome", pid=4, hwnd=5, title="First")
            changed = SimpleNamespace(key="chrome", pid=4, hwnd=5, title="Second")
            self.front.side_effect = [(front,{})]*3 + [(changed,{})]
            self.assertIn("Switched",self.ask("Change the tab to next one"))
            self.assertEqual(send.call_args.args[2].value,"next-tab")

    def test_field_change(self):
        with patch.object(s,"focused",side_effect=[b"1",b"2"]), patch.object(s.desktop_input,"perform") as send:
            self.ask("Type Testing")
            send.assert_not_called()

    def test_stale(self):
        self.row["text"]="Save"
        self.ask("Click Save")
        self.front.return_value=(SimpleNamespace(key="changed"),{})
        self.ask("yes")
        self.activate.assert_not_called()

    def test_deny(self):
        self.ask("Click send")
        self.snapshot.assert_not_called()
        self.assertIsNone(self.ask("What time is it?"))

    def test_duplicate(self):
        self.snapshot.return_value={"rows":[self.row,self.row]}
        self.assertIn("identify",self.ask("Press Next"))
        self.activate.assert_not_called()
