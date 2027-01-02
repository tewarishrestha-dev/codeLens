import unittest
from unittest import mock

import requests

from backend.app.services import llm_service


def reply(payload):
    response = mock.Mock()
    response.json.return_value = payload
    return response


class ProviderTests(unittest.TestCase):
    def test_gemini_key_is_sent_in_a_header_not_the_url(self):
        payload = {"candidates": [{"content": {"parts": [
            {"text": "thinking", "thought": True}, {"text": "Hello"}]}}]}
        with mock.patch.object(llm_service.requests, "post", return_value=reply(payload)) as post:
            answer = llm_service._invoke_model("q", {"provider": "gemini", "api_key": "secret"})
        self.assertEqual(answer, "Hello")
        self.assertNotIn("secret", post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["headers"]["x-goog-api-key"], "secret")

    def test_bad_model_name_is_rejected_before_any_request(self):
        with mock.patch.object(llm_service.requests, "post") as post:
            answer = llm_service._invoke_model(
                "q", {"provider": "gemini", "api_key": "k", "model": "../files?x="})
        post.assert_not_called()
        self.assertIn("Invalid Gemini model name", answer)

    def test_retired_model_gets_a_clear_message(self):
        response = reply({})
        response.raise_for_status.side_effect = requests.exceptions.HTTPError(
            response=mock.Mock(status_code=404))
        with mock.patch.object(llm_service.requests, "post", return_value=response):
            answer = llm_service._invoke_model("q", {"provider": "groq", "api_key": "k"})
        self.assertIn("retired", answer)


if __name__ == "__main__":
    unittest.main()
