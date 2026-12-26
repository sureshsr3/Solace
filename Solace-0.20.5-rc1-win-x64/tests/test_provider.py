import unittest
from unittest.mock import Mock

from llm_provider import GeminiProvider


class TestProvider(unittest.TestCase):

    def test_successful_request(self):

        client = Mock()

        response = Mock()
        response.usage_metadata.prompt_token_count = 100
        response.usage_metadata.candidates_token_count = 50
        response.usage_metadata.total_token_count = 150

        client.models.generate_content.return_value = response

        provider = GeminiProvider(
            api_key="dummy",
            model="test-model",
            client=client
        )

        provider.generate(
            contents="Hello",
            config=None
        )

        usage = provider.get_usage()

        self.assertEqual(usage["requests"], 1)
        self.assertEqual(usage["successful_requests"], 1)
        self.assertEqual(usage["total_tokens"], 150)

    def test_failed_request(self):

        client = Mock()

        client.models.generate_content.side_effect = (
            RuntimeError("API unavailable")
        )

        provider = GeminiProvider(
            api_key="dummy",
            model="test-model",
            client=client
        )

        with self.assertRaises(RuntimeError):
            provider.generate(
                contents="Hello",
                config=None
            )

        self.assertEqual(provider.requests, 1)
        self.assertEqual(provider.failed_requests, 1)


if __name__ == "__main__":
    unittest.main()