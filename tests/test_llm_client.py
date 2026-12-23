"""Contract tests for hosted Llama 3.3 inference."""
import unittest
from unittest.mock import Mock, patch

import requests
from a_jent.llm_client import LlamaClient, LLMError


class TestLlamaClient(unittest.TestCase):
    def setUp(self):
        self.client = LlamaClient()
        self.client.base_url = "https://api.example.test/v1"
        self.client.api_key = "test-secret"
        self.client.model = "llama-3.3-70b-versatile"

    @patch("a_jent.llm_client.requests.post")
    def test_chat_uses_openai_compatible_contract(self, post):
        response = Mock()
        response.json.return_value = {"choices": [{"message": {"content": "  Hello from Llama  "}}]}
        post.return_value = response
        answer = self.client.chat([{"role": "user", "content": "Hello"}])
        self.assertEqual(answer, "Hello from Llama")
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.example.test/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-secret")
        self.assertEqual(kwargs["json"]["model"], "llama-3.3-70b-versatile")

    @patch("a_jent.llm_client.requests.post")
    def test_full_endpoint_is_not_duplicated(self, post):
        self.client.base_url += "/chat/completions"
        response = Mock()
        response.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        post.return_value = response
        self.client.chat([{"role": "user", "content": "Hi"}])
        self.assertEqual(post.call_args.args[0], self.client.base_url)

    @patch("a_jent.llm_client.requests.post")
    def test_local_ollama_disables_thinking(self, post):
        self.client.base_url = "http://127.0.0.1:11434/v1"
        response = Mock()
        response.json.return_value = {"message": {"content": "Ready to help."}}
        post.return_value = response

        answer = self.client.chat([{"role": "user", "content": "Hi"}], max_tokens=120)

        self.assertEqual(answer, "Ready to help.")
        args, kwargs = post.call_args
        self.assertEqual(args[0], "http://127.0.0.1:11434/api/chat")
        self.assertFalse(kwargs["json"]["think"])
        self.assertFalse(kwargs["json"]["stream"])
        self.assertEqual(kwargs["json"]["options"]["num_predict"], 120)

    def test_missing_credentials_fail_closed(self):
        self.client.api_key = ""
        with self.assertRaisesRegex(LLMError, "not configured"):
            self.client.chat([{"role": "user", "content": "Hi"}])

    @patch.dict("os.environ", {
        "LLM_PROVIDER": "transformers",
        "LLM_TRANSFORMERS_MODEL": "Qwen/Qwen3-0.6B",
    }, clear=False)
    def test_transformers_provider_loads_lazily_and_disables_thinking(self):
        client = LlamaClient()
        generated = [{
            "generated_text": [
                {"role": "user", "content": "Hello"},
                {"role": "assistant", "content": "  A local answer.  "},
            ]
        }]
        pipeline = Mock(return_value=generated)
        import sys
        from types import SimpleNamespace
        fake_transformers = SimpleNamespace(pipeline=Mock(return_value=pipeline))
        with patch.dict(sys.modules, {"transformers": fake_transformers}):
            self.assertTrue(client.configured)
            self.assertEqual(
                client.chat([{"role": "user", "content": "Hello"}], max_tokens=80),
                "A local answer.",
            )

        fake_transformers.pipeline.assert_called_once_with(
            task="text-generation",
            model="Qwen/Qwen3-0.6B",
        )
        pipeline.assert_called_once_with(
            [{"role": "user", "content": "Hello"}],
            max_new_tokens=80,
            tokenizer_encode_kwargs={"enable_thinking": False},
            do_sample=True,
            temperature=0.2,
        )

    @patch.dict("os.environ", {"LLM_PROVIDER": "transformers"}, clear=False)
    def test_transformers_provider_reports_missing_optional_dependency(self):
        import sys
        client = LlamaClient()
        with patch.dict(sys.modules, {"transformers": None}):
            with self.assertRaisesRegex(LLMError, "not installed"):
                client.chat([{"role": "user", "content": "Hello"}])

    def test_remote_http_endpoint_is_rejected(self):
        self.client.base_url = "http://provider.example/v1"
        with self.assertRaisesRegex(LLMError, "HTTPS"):
            self.client.chat([{"role": "user", "content": "Hi"}])

    def test_invalid_messages_are_rejected(self):
        with self.assertRaisesRegex(LLMError, "valid roles"):
            self.client.chat([{"role": "tool", "content": "execute"}])

    @patch("a_jent.llm_client.requests.post")
    def test_provider_http_error_does_not_expose_body_or_secret(self, post):
        response = Mock()
        response.status_code = 401
        response.raise_for_status.side_effect = requests.HTTPError(response=response)
        post.return_value = response
        with self.assertRaisesRegex(LLMError, "HTTP 401") as caught:
            self.client.chat([{"role": "user", "content": "Hi"}])
        self.assertNotIn("test-secret", str(caught.exception))

    @patch("a_jent.llm_client.requests.post")
    def test_gemini_free_tier_403_explains_billing(self, post):
        self.client.base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
        self.client.model = "gemini-4-hydrogen"
        response = Mock()
        response.status_code = 403
        response.json.return_value = [{
            "error": {
                "message": "The Gemini API free tier is not available for this project."
            }
        }]
        response.raise_for_status.side_effect = requests.HTTPError(response=response)
        post.return_value = response

        with self.assertRaisesRegex(LLMError, "free tier is unavailable.*Enable billing"):
            self.client.chat([{"role": "user", "content": "Hi"}])

    @patch("a_jent.llm_client.requests.post")
    def test_rate_limit_has_actionable_error(self, post):
        response = Mock()
        response.status_code = 429
        response.raise_for_status.side_effect = requests.HTTPError(response=response)
        post.return_value = response

        with self.assertRaisesRegex(LLMError, "rate-limited.*Wait and retry"):
            self.client.chat([{"role": "user", "content": "Hi"}])

    @patch("a_jent.llm_client.requests.post")
    def test_malformed_completion_is_rejected(self, post):
        response = Mock()
        response.json.return_value = {"choices": []}
        post.return_value = response
        with self.assertRaisesRegex(LLMError, "did not contain"):
            self.client.chat([{"role": "user", "content": "Hi"}])


if __name__ == "__main__":
    unittest.main()
