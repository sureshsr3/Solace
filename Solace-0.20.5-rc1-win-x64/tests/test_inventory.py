"""Keep the owner-facing feature inventory in sync with registered interfaces."""
import ast
from pathlib import Path
import re
import unittest

from permissions import COMMANDS

ROOT = Path(__file__).resolve().parents[1]


class TestInventory(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "FEATURES.md").read_text(encoding="utf-8")

    def test_terminal_commands(self):
        section = self.text.split("## HTTP surface")[0]
        self.assertEqual(set(re.findall(r"`(/[\w-]+)`", section)), COMMANDS)

    def test_authenticated_routes(self):
        routes = set()
        tree = ast.parse((ROOT / "api.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call):
                    continue
                method = decorator.func
                if (isinstance(method, ast.Attribute) and isinstance(method.value, ast.Name)
                        and method.value.id in {"owner", "private"}):
                    routes.add(method.attr.upper() + " " + decorator.args[0].value)
        section = self.text.split("## HTTP surface")[1].split("Public laptop routes")[0]
        self.assertEqual(set(re.findall(r"`([A-Z]+ /[^`]+)`", section)), routes)
