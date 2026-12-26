"""No test sends real desktop input."""
import unittest
from unittest.mock import patch

import desktop_input as d
from window_control import Window


class DesktopInputTests(unittest.TestCase):
    def setUp(self):
        self.window = Window(12, 43, 1, 9, "Editor", "notepad", "Draft")
        self.paths = {}
        self.send = self.enterContext(patch.object(d, "_send", side_effect=lambda n, batch, size: n))
        self.api = self.enterContext(patch.object(d, "win32api"))
        self.api.GetAsyncKeyState.return_value = 0
        self.gui = self.enterContext(patch.object(d, "gui"))
        self.gui.GetForegroundWindow.return_value = 12
        self.gui.IsIconic.return_value = False
        self.gui.GetClassName.return_value = "Edit"
        self.gui.GetWindowLong.return_value = 0
        self.gui.GetClientRect.return_value = (0, 0, 100, 100)
        self.gui.ClientToScreen.return_value = (120, 140)
        self.gui.WindowFromPoint.return_value = 12
        self.gui.IsChild.return_value = False
        self.api.GetCursorPos.return_value = (120, 140)
        self.enterContext(patch.object(d.windows, "inspect", return_value=self.window))
        self.switch = self.enterContext(patch.object(d.windows, "apply", return_value=True))

        def info(thread, ref):
            ref._obj.active = ref._obj.focus = 12
            return True
        self.enterContext(patch.object(d, "_info", side_effect=info))

    def perform(self, name, value):
        _, op = d.parse(name, "notepad " + value)
        return d.perform(self.window, self.paths, op, d.position(self.window, op))

    def test_unicode_pairs_without_enter(self):
        self.assertTrue(self.perform("/type", "Hi \u03b1\U0001f680"))
        count, batch, size = self.send.call_args.args
        self.assertEqual(count, 12)
        self.assertEqual(size, 40 if d.ct.sizeof(d.ct.c_void_p) == 8 else 28)
        self.assertEqual([e.data.keyboard.scan for e in batch[::2]], [72,105,32,945,0xd83d,0xde80])
        self.assertEqual([e.data.keyboard.flags for e in batch], [4, 6]*6)
        self.assertTrue(all(e.kind == 1 and e.data.keyboard.vk == 0 for e in batch))

    def test_shortcut_order(self):
        self.assertTrue(self.perform("/shortcut", "find"))
        keys = [event.data.keyboard for event in self.send.call_args.args[1]]
        self.assertEqual([(k.vk,k.flags) for k in keys], [(17,0),(70,0),(70,2),(17,2)])

    def test_invalid_requests(self):
        for command, value in [("/type","line\nbreak"), ("/type","a"*257),("/type","private@example.com"),
                               ("/shortcut","enter"), ("/shortcut","alt+f4"), ("/move","-1 3"),
                               ("/click","1 2 twice"), ("/click","2.5 1")]:
            with self.assertRaises(ValueError):
                d.parse(command, "notepad " + value)

    def test_move_and_click(self):
        self.assertTrue(self.perform("/move", "20 40"))
        self.api.SetCursorPos.assert_called_once_with((120, 140))
        self.send.assert_not_called()
        self.assertTrue(self.perform("/click", "20 40"))
        self.assertEqual([e.data.mouse.flags for e in self.send.call_args.args[1]], [2, 4])

    def test_invalid_bounds_and_minimized(self):
        with self.assertRaises(ValueError):
            self.perform("/move", "100 5")
        self.gui.IsIconic.return_value = True
        with self.assertRaises(ValueError):
            self.perform("/click", "1 2")
        self.switch.assert_not_called()

    def test_point_changed_or_covered(self):
        self.gui.ClientToScreen.side_effect = [(120, 140), (123, 140)]
        self.assertFalse(self.perform("/click", "20 40"))
        self.gui.ClientToScreen.side_effect = None
        self.gui.WindowFromPoint.return_value = 99
        self.assertFalse(self.perform("/click", "20 40"))
        self.api.SetCursorPos.assert_not_called()
        self.gui.WindowFromPoint.return_value = 12
        self.api.GetCursorPos.return_value = (123, 140)
        self.assertFalse(self.perform("/click", "20 40"))
        self.send.assert_not_called()

    def test_changed_foreground_password_and_held_keys(self):
        self.gui.GetForegroundWindow.return_value = 99
        self.assertFalse(self.perform("/type", "sample"))
        self.gui.GetForegroundWindow.return_value = 12
        self.gui.GetWindowLong.return_value = d.wc.ES_PASSWORD
        self.assertFalse(self.perform("/type", "sample"))
        self.api.GetAsyncKeyState.return_value = 0x8000
        self.assertFalse(self.perform("/move", "20 40"))
        self.api.SetCursorPos.assert_not_called()
        self.send.assert_not_called()

    def test_no_retry_after_short_write(self):
        self.send.side_effect = None
        self.send.return_value = 1
        self.assertFalse(self.perform("/type", "sample"))
        self.send.assert_called_once()
