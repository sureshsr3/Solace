from google import genai
from privacy import check
from recovery import SERVICES


class GeminiProvider:

    def __init__(self, api_key, model, client=None):

        self.client = (
            client if client is not None
            else genai.Client(api_key=api_key, http_options=genai.types.HttpOptions(
                timeout=60000, retry_options=genai.types.HttpRetryOptions(attempts=1)
            ))
        )

        self.model = model

        self.requests = 0
        self.successful_requests = 0
        self.failed_requests = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.total_tokens = 0

    def generate(self, contents, config):

        check(contents)
        return SERVICES["cloud"].call(lambda: self._request(contents, config))

    def _request(self, contents, config):
        self.requests += 1

        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=config
            )

        except Exception:
            self.failed_requests += 1
            raise

        self.successful_requests += 1

        usage = response.usage_metadata

        if usage:
            self.input_tokens += (
                usage.prompt_token_count or 0
            )

            self.output_tokens += (
                usage.candidates_token_count or 0
            )

            self.total_tokens += (
                usage.total_token_count or 0
            )

        return response

    def get_usage(self):

        return {
            "model": self.model,
            "requests": self.requests,
            "successful_requests": self.successful_requests,
            "failed_requests": self.failed_requests,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens
        }
