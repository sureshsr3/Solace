import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import configuration as config
import diagnostics
import privacy
from local_provider import LocalProvider


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / ".env"
        self.enterContext(patch.object(config, "ENV_FILE", self.path))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        for cached in (config.file_values, config.settings):
            cached.cache_clear()
            self.addCleanup(cached.cache_clear)

    def test_defaults_and_optional_cloud(self):
        self.assertEqual(config.preflight(), config.Settings("qwen2.5:3b", 11434, 120, 8000, 100))
        with self.assertRaisesRegex(SystemExit, "GEMINI_API_KEY"):
            config.preflight(cloud=True)

    def test_precedence_and_privacy(self):
        self.path.write_text("SOLACE_API_PORT=8123\nGEMINI_API_KEY=privateexample\nGEMINI_MODEL=test\n")
        os.environ["SOLACE_API_PORT"] = "8124"
        result = config.preflight(cloud=True)
        self.assertEqual(result.api_port, 8124)
        self.assertNotIn("privateexample", repr(result))
        self.assertTrue(privacy.sensitive("privateexample"))
        self.assertNotIn("GEMINI_API_KEY", os.environ)

    def test_bad_settings(self):
        for key, value in (("SOLACE_BACKUP_COPIES", "31"), ("SOLACE_TIMEOUT", "0"), ("SOLACE_MIN_FREE_MIB", "-1"),
                           ("SOLACE_API_PORT", "11434"), ("SOLACE_OLLAMA_PORT", "65536"),
                           ("SOLACE_CHAT_MODEL", "http://example.invalid")):
            with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                with self.assertRaisesRegex(SystemExit, key):
                    config.preflight()

    def test_redaction(self):
        with patch.dict(os.environ, GEMINI_API_KEY="secret string"):
            with self.assertRaises(SystemExit) as error:
                config.preflight(cloud=True)
            self.assertNotIn("secret", str(error.exception))

    def test_invalid_file(self):
        self.path.write_text('SOLACE_TIMEOUT="unfinished')
        with self.assertRaisesRegex(SystemExit, "line 1"):
            config.preflight()

    def test_shared_model_and_port(self):
        self.path.write_text("SOLACE_CHAT_MODEL=custom\nSOLACE_OLLAMA_PORT=12345\n")
        self.assertEqual(LocalProvider().model, "custom")
        with patch("diagnostics.http.client.HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"models":[{"name":"custom:latest"}]}'
            self.assertEqual(diagnostics._model(), "ok")
            connection.assert_called_once_with("127.0.0.1", 12345, timeout=2)
