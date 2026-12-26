import sys
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch, Mock
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import solace_live
import live_goals as g


class Goals(TestCase):
    def setUp(self):
        self.agent = g.DesktopGoals()
        self.auth = Mock()
        self.target = self.enterContext(patch.object(g.desktop, "_target", side_effect=lambda app: SimpleNamespace(path=app.filename)))
        self.start = self.enterContext(patch.object(g.desktop, "_launch"))
        self.scan = self.enterContext(patch.object(g, "visible"))
        self.enterContext(patch.object(g.time, "sleep"))
        self.note = SimpleNamespace(key="notepad", hwnd=2)
        self.calc = SimpleNamespace(key="calculator", hwnd=3)

    def ask(self, text):
        return self.agent.handle(text, self.auth)

    def test_multi(self):
        with patch.object(g.windows,"state",side_effect=["normal","normal","maximized"]), patch.object(g.windows,"apply",return_value=True) as apply:
            self.scan.side_effect = [(x,{}) for x in ([], [self.note], [self.note], [self.note,self.calc], [self.note,self.calc], [self.note,self.calc])]
            self.assertIn("Done", self.ask("Open Notepad and Calculator, then maximize Notepad."))
            self.assertEqual(self.start.call_count, 2)
            apply.assert_called_once()
            self.assertEqual(self.agent.last,"notepad")

    def test_denied(self):
        with patch.object(g.desktop,"_enabled",return_value=False):
            self.ask("Pull up calculator")
        self.start.assert_not_called()

    def test_duplicate(self):
        self.scan.return_value = [self.note,self.note], {}
        self.assertIn("Multiple",self.ask("Open Notepad"))
        self.start.assert_not_called()

    def test_chat(self):
        for text in ("What time is it?", "Tell me about Word", "Set an alarm", "Make me a meal plan"):
            self.assertIsNone(self.ask(text))

    @patch.object(g.goal_agent,"propose",return_value='["/maximize notepad"]')
    def test_plan(self, proposal):
        with patch.object(self.agent,"execute",return_value="Done") as execute:
            self.ask("I want Notepad filling my screen")
            self.assertEqual(execute.call_args.args[0],[("/maximize","notepad")])
        self.agent.reset()
        self.assertIsNone(self.ask("yes"))
        self.start.assert_not_called()

    @patch.object(g.goal_agent,"propose",return_value='["/open excel"]')
    def test_unrequested_target(self, proposal):
        self.start.assert_not_called()
        self.ask("I want Notepad open on screen")
        self.start.assert_not_called()

if __name__ == "__main__":
    main()
