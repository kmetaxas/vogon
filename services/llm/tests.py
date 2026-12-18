from unittest.mock import AsyncMock, MagicMock, patch

from django.test import TestCase

from services.llm.base import LLMMessage, LLMResponse
from services.llm.jev_client import JEVClient


def _jev_response(choice: str, probabilities: dict, confidence: float, input_tokens: int):
    resp = MagicMock()
    resp.json.return_value = {
        "model": "nimble",
        "answers": {
            "admit_or_suppress": {
                "type": "choice",
                "choice": choice,
                "probabilities": probabilities,
                "confidence": confidence,
            }
        },
        "usage": {"input_tokens": input_tokens, "output_tokens": 1},
    }
    return resp


class JEVClientTests(TestCase):
    async def test_judge_posts_to_systemone_endpoint(self):
        client = JEVClient(base_url="http://localhost:11434", model="nimble")
        resp = MagicMock()
        resp.json.return_value = {
            "model": "nimble",
            "answers": {
                "label": {
                    "type": "choice",
                    "choice": "bug",
                    "probabilities": {"billing": 0.011, "bug": 0.979, "account": 0.010},
                    "confidence": 0.892,
                }
            },
            "usage": {"input_tokens": 168, "output_tokens": 1},
        }

        with patch.object(client._client, "post", new_callable=AsyncMock, return_value=resp):
            result = await client.judge(
                state="Our checkout has returned 500 errors since 9am.",
                questions={
                    "label": {
                        "type": "choice",
                        "instructions": "Which label fits this ticket?",
                        "criteria": {"billing": None, "bug": None, "account": None},
                    }
                },
            )

        self.assertEqual(result["answers"]["label"]["choice"], "bug")
        self.assertEqual(result["usage"]["input_tokens"], 168)

    async def test_evaluate_admission_returns_llm_response(self):
        client = JEVClient(base_url="http://localhost:11434", model="nimble")
        resp = _jev_response("START", {"START": 0.95, "SUPPRESS": 0.05}, 0.95, 100)

        with patch.object(client._client, "post", new_callable=AsyncMock, return_value=resp):
            result = await client.evaluate_admission("High CPU alert on prod-db-01")

        self.assertIsInstance(result, LLMResponse)
        self.assertIn("START", result.content or "")
        self.assertEqual(result.input_tokens, 100)
        self.assertEqual(result.output_tokens, 1)
        self.assertEqual(result.model, "nimble")

    async def test_chat_extracts_context_from_messages(self):
        client = JEVClient(base_url="http://localhost:11434", model="nimble")
        resp = _jev_response("SUPPRESS", {"START": 0.1, "SUPPRESS": 0.9}, 0.9, 50)

        with patch.object(client._client, "post", new_callable=AsyncMock, return_value=resp):
            messages = [
                LLMMessage(role="system", content="You are an assistant."),
                LLMMessage(role="user", content="Disk full on staging"),
            ]
            result = await client.chat(messages, tools=[])

        self.assertIsInstance(result, LLMResponse)
        self.assertIn("SUPPRESS", result.content or "")
        self.assertEqual(result.input_tokens, 50)

    async def test_chat_ignores_non_user_system_messages_for_context(self):
        client = JEVClient(base_url="http://localhost:11434", model="nimble")
        resp = _jev_response("START", {"START": 1.0, "SUPPRESS": 0.0}, 1.0, 10)

        with patch.object(client._client, "post", new_callable=AsyncMock, return_value=resp):
            messages = [
                LLMMessage(role="assistant", content="previous answer"),
                LLMMessage(role="user", content="new alert"),
            ]
            result = await client.chat(messages)

        self.assertIsInstance(result, LLMResponse)
        self.assertIn("START", result.content or "")

    async def test_close_closes_httpx_client(self):
        client = JEVClient(base_url="http://localhost:11434", model="nimble")
        with patch.object(client._client, "aclose", new_callable=AsyncMock) as mock_close:
            await client.close()
            mock_close.assert_awaited_once()


class OpenAICompatibleClientTests(TestCase):
    async def test_token_provider_passed_as_api_key_and_closed(self):
        from services.llm.openai_compat import OpenAICompatibleClient

        token_provider = MagicMock()
        token_provider.close = AsyncMock()

        with patch("services.llm.openai_compat.AsyncOpenAI") as mock_ai:
            client = OpenAICompatibleClient(
                base_url="https://gw/v1",
                api_key="",
                model="m",
                token_provider=token_provider,
            )

        # The token provider is used as the api_key (not the empty string).
        self.assertIs(mock_ai.call_args.kwargs["api_key"], token_provider)

        with patch.object(client._client, "close", new_callable=AsyncMock) as mock_client_close:
            await client.close()
            token_provider.close.assert_awaited_once()
            mock_client_close.assert_awaited_once()

    async def test_api_key_used_when_no_token_provider(self):
        from services.llm.openai_compat import OpenAICompatibleClient

        with patch("services.llm.openai_compat.AsyncOpenAI") as mock_ai:
            OpenAICompatibleClient(base_url="https://gw/v1", api_key="sk-123", model="m")

        self.assertEqual(mock_ai.call_args.kwargs["api_key"], "sk-123")


class EntraClientSecretAuthTests(TestCase):
    async def test_creates_credential_lazily_and_returns_token(self):
        from services.llm.entra import EntraClientSecretAuth

        auth = EntraClientSecretAuth(
            tenant_id="t",
            client_id="c",
            client_secret="s",
            scopes=["api://x/.default"],
        )

        # Not yet built.
        self.assertIsNone(auth._credential)
        self.assertIsNone(auth._token_provider)

        with patch("azure.identity.aio.get_bearer_token_provider") as mock_btp:
            mock_btp.return_value = AsyncMock(return_value="fake-token")
            token = await auth()

        self.assertEqual(token, "fake-token")
        self.assertIsNotNone(auth._credential)
        mock_btp.assert_called_once()

    async def test_close_before_use_is_noop(self):
        from services.llm.entra import EntraClientSecretAuth

        auth = EntraClientSecretAuth(
            tenant_id="t",
            client_id="c",
            client_secret="s",
            scopes=["api://x/.default"],
        )
        # Should not raise even though no credential was ever built.
        await auth.close()
