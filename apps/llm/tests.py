# pyright: reportAttributeAccessIssue=false

from unittest.mock import patch

from django.test import TestCase

from apps.core.models import Organization, OrganizationMembership, User
from apps.llm.models import LLMProvider


class LLMToolTests(TestCase):
    def test_llm_tool_in_standard_tools(self):
        from services.llm.tools import STANDARD_TOOLS

        self.assertIn("raise_notification", {tool.name for tool in STANDARD_TOOLS})

    def test_llm_tool_schema_no_operational_fields(self):
        from services.llm.tools import STANDARD_TOOLS

        tool = next(tool for tool in STANDARD_TOOLS if tool.name == "raise_notification")
        properties = tool.parameters["properties"]

        self.assertEqual(
            set(properties),
            {
                "severity",
                "attention",
                "title",
                "summary",
                "details",
                "source_type",
                "source_id",
                "context",
            },
        )
        self.assertTrue(
            {
                "channel",
                "provider",
                "webhook",
                "webhook_url",
                "email",
                "credentials",
                "policy_name",
            }.isdisjoint(properties)
        )


class LLMRegistryTests(TestCase):
    @patch("services.llm.registry.OpenAICompatibleClient")
    def test_get_llm_client_explicit_provider_id(self, mock_client):
        from services.llm.registry import get_llm_client

        org = Organization.objects.create(name="Reg", slug="reg")
        provider = LLMProvider.objects.create(
            organization=org,
            name="Explicit",
            provider_type=LLMProvider.ProviderType.OPENAI_COMPAT,
            base_url="http://explicit:11434/v1",
            model="explicit-model",
        )
        LLMProvider.objects.create(
            organization=org,
            name="Default",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            base_url="http://default:11434/v1",
            model="default-model",
            is_default=True,
        )

        get_llm_client(organization_id=str(org.id), provider_id=str(provider.id))

        call_kwargs = mock_client.call_args.kwargs
        self.assertEqual(call_kwargs["base_url"], "http://explicit:11434/v1")
        self.assertEqual(call_kwargs["model"], "explicit-model")

    @patch("services.llm.registry.OpenAICompatibleClient")
    def test_get_llm_client_no_provider_id_uses_org_default(self, mock_client):
        from services.llm.registry import get_llm_client

        org = Organization.objects.create(name="Reg2", slug="reg2")
        LLMProvider.objects.create(
            organization=org,
            name="Default",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            base_url="http://default:11434/v1",
            model="default-model",
            is_default=True,
        )

        get_llm_client(organization_id=str(org.id))

        call_kwargs = mock_client.call_args.kwargs
        self.assertEqual(call_kwargs["base_url"], "http://default:11434/v1")
        self.assertEqual(call_kwargs["model"], "default-model")

    @patch("services.llm.registry.OpenAICompatibleClient")
    def test_get_llm_client_invalid_provider_id_falls_back_to_default(self, mock_client):
        from services.llm.registry import get_llm_client

        org = Organization.objects.create(name="Reg3", slug="reg3")
        LLMProvider.objects.create(
            organization=org,
            name="Default",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            base_url="http://default:11434/v1",
            model="default-model",
            is_default=True,
        )

        get_llm_client(organization_id=str(org.id), provider_id="nonexistent-uuid")

        call_kwargs = mock_client.call_args.kwargs
        self.assertEqual(call_kwargs["base_url"], "http://default:11434/v1")
        self.assertEqual(call_kwargs["model"], "default-model")

    @patch("services.llm.jev_client.JEVClient")
    @patch("services.llm.registry.OpenAICompatibleClient")
    def test_get_llm_client_uses_is_jev_field(self, mock_openai, mock_jev):
        from services.llm.registry import get_llm_client

        org = Organization.objects.create(name="JEV", slug="jev")
        LLMProvider.objects.create(
            organization=org,
            name="JEV Provider",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            base_url="http://ollama:11434/v1/systemone",
            model="nimble",
            is_default=True,
            is_jev=True,
        )

        client = get_llm_client(organization_id=str(org.id))

        mock_jev.assert_called_once()
        call_kwargs = mock_jev.call_args.kwargs
        self.assertEqual(call_kwargs["base_url"], "http://ollama:11434")
        self.assertEqual(call_kwargs["model"], "nimble")
        mock_openai.assert_not_called()
        self.assertIs(client, mock_jev.return_value)

    @patch("services.llm.jev_client.JEVClient")
    @patch("services.llm.registry.OpenAICompatibleClient")
    def test_get_llm_client_non_jev_url_without_is_jev(self, mock_openai, mock_jev):
        from services.llm.registry import get_llm_client

        org = Organization.objects.create(name="NonJEV", slug="non-jev")
        LLMProvider.objects.create(
            organization=org,
            name="Non JEV Provider",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            base_url="http://ollama:11434/v1/systemone",
            model="nimble",
            is_default=True,
            is_jev=False,
        )

        client = get_llm_client(organization_id=str(org.id))

        mock_jev.assert_not_called()
        mock_openai.assert_called_once()
        self.assertIs(client, mock_openai.return_value)

    @patch("services.llm.jev_client.JEVClient")
    @patch("services.llm.registry.OpenAICompatibleClient")
    def test_get_llm_client_explicit_jev_provider_id(self, mock_openai, mock_jev):
        from services.llm.registry import get_llm_client

        org = Organization.objects.create(name="JEV4", slug="jev4")
        provider = LLMProvider.objects.create(
            organization=org,
            name="JEV Explicit",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            base_url="http://jev:11434/v1/systemone",
            model="nimble",
            is_jev=True,
        )
        LLMProvider.objects.create(
            organization=org,
            name="Default",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            base_url="http://default:11434/v1",
            model="default-model",
            is_default=True,
        )

        client = get_llm_client(organization_id=str(org.id), provider_id=str(provider.id))

        mock_jev.assert_called_once()
        call_kwargs = mock_jev.call_args.kwargs
        self.assertEqual(call_kwargs["base_url"], "http://jev:11434")
        self.assertEqual(call_kwargs["model"], "nimble")
        mock_openai.assert_not_called()
        self.assertIs(client, mock_jev.return_value)


class LLMApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="llm_api", password="pass")
        self.organization = Organization.objects.create(name="LLM Org", slug="llm-org")
        OrganizationMembership.objects.create(
            user=self.user,
            organization=self.organization,
            role=OrganizationMembership.Role.OWNER,
        )
        self.client.force_login(self.user)

    def test_llm_provider_list_api_returns_org_providers(self):
        LLMProvider.objects.create(
            organization=self.organization,
            name="Ollama Cloud",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            base_url="https://ollama.com/v1",
            model="qwen3:latest",
        )
        response = self.client.get("/api/llm-providers/")
        self.assertEqual(response.status_code, 200)
        data = response.json()["results"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["name"], "Ollama Cloud")

    def test_llm_provider_create_api(self):
        response = self.client.post(
            "/api/llm-providers/",
            {
                "organization": str(self.organization.id),
                "name": "New Provider",
                "provider_type": "openai_compat",
                "base_url": "http://localhost:11434/v1",
                "model": "qwen3:latest",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["name"], "New Provider")

    def test_llm_provider_api_cross_org_isolation(self):
        other_org = Organization.objects.create(name="Other", slug="other")
        LLMProvider.objects.create(
            organization=other_org,
            name="Other Provider",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            base_url="https://other.com/v1",
            model="other-model",
        )
        response = self.client.get("/api/llm-providers/")
        self.assertEqual(response.status_code, 200)
        data = response.json()["results"]
        self.assertEqual(len(data), 0)

    def test_llm_provider_api_key_is_write_only(self):
        provider = LLMProvider.objects.create(
            organization=self.organization,
            name="Secret Provider",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            base_url="https://ollama.com/v1",
            api_key="super-secret-key",
            model="qwen3:latest",
        )
        response = self.client.get(f"/api/llm-providers/{provider.id}/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("api_key", response.json())

    def test_llm_provider_default_unique_constraint(self):
        LLMProvider.objects.create(
            organization=self.organization,
            name="Default Provider",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            is_default=True,
            model="qwen3:latest",
        )
        response = self.client.post(
            "/api/llm-providers/",
            {
                "organization": str(self.organization.id),
                "name": "Another Default",
                "provider_type": "openai_compat",
                "is_default": True,
                "model": "other-model",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)


class LLMProviderEncryptionTests(TestCase):
    def test_api_key_is_encrypted_at_rest(self):
        org = Organization.objects.create(name="Enc", slug="enc")
        provider = LLMProvider.objects.create(
            organization=org,
            name="Encrypted",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            model="qwen3:latest",
        )
        provider.api_key = "my-secret-key"
        provider.save()

        provider.refresh_from_db()
        self.assertNotEqual(provider._api_key_encrypted, "my-secret-key")
        self.assertTrue(provider._api_key_encrypted.startswith("gAAAA"))

    def test_api_key_decrypts_on_read(self):
        org = Organization.objects.create(name="Dec", slug="dec")
        provider = LLMProvider.objects.create(
            organization=org,
            name="Decrypted",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            model="qwen3:latest",
        )
        provider.api_key = "another-secret"
        provider.save()

        provider.refresh_from_db()
        self.assertEqual(provider.api_key, "another-secret")

    def test_api_key_backwards_compatible_with_plaintext(self):
        org = Organization.objects.create(name="Plain", slug="plain")
        provider = LLMProvider.objects.create(
            organization=org,
            name="Plaintext",
            provider_type=LLMProvider.ProviderType.OLLAMA,
            model="qwen3:latest",
        )
        provider._api_key_encrypted = "old-plaintext-key"
        provider.save()

        provider.refresh_from_db()
        self.assertEqual(provider.api_key, "old-plaintext-key")


class LLMResponseTests(TestCase):
    def test_llm_response_default_token_fields(self):
        from services.llm.base import LLMResponse

        resp = LLMResponse(content="hi", tool_calls=[])
        self.assertEqual(resp.input_tokens, 0)
        self.assertEqual(resp.output_tokens, 0)
        self.assertIsNone(resp.model)

    def test_llm_response_populated_token_fields(self):
        from services.llm.base import LLMResponse

        resp = LLMResponse(
            content="hi", tool_calls=[], input_tokens=10, output_tokens=5, model="gpt-4o"
        )
        self.assertEqual(resp.input_tokens, 10)
        self.assertEqual(resp.output_tokens, 5)
        self.assertEqual(resp.model, "gpt-4o")


class LLMEntraAuthTests(TestCase):
    def test_auth_type_defaults_to_api_key(self):
        org = Organization.objects.create(name="EntraDefault", slug="entra-default")
        provider = LLMProvider.objects.create(
            organization=org,
            name="Defaults",
            provider_type=LLMProvider.ProviderType.OPENAI_COMPAT,
            model="m",
        )
        self.assertEqual(provider.auth_type, LLMProvider.AuthType.API_KEY)

    def test_client_secret_is_encrypted_at_rest(self):
        org = Organization.objects.create(name="EntraEnc", slug="entra-enc")
        provider = LLMProvider.objects.create(
            organization=org,
            name="Enc",
            provider_type=LLMProvider.ProviderType.OPENAI_COMPAT,
            model="m",
        )
        provider.client_secret = "my-client-secret"
        provider.save()

        provider.refresh_from_db()
        self.assertNotEqual(provider._client_secret_encrypted, "my-client-secret")
        self.assertTrue(provider._client_secret_encrypted.startswith("gAAAA"))
        self.assertEqual(provider.client_secret, "my-client-secret")


class LLMEntraConfigValidationTests(TestCase):
    def test_validate_entra_config_accepts_valid(self):
        from services.llm.entra import validate_entra_config

        config = validate_entra_config(
            {"tenant_id": "t", "client_id": "c", "scopes": ["api://x/.default"]}
        )
        self.assertEqual(config["tenant_id"], "t")
        self.assertEqual(config["client_id"], "c")
        self.assertEqual(config["scopes"], ["api://x/.default"])
        self.assertNotIn("authority", config)

    def test_validate_entra_config_rejects_missing_scopes(self):
        from services.llm.entra import validate_entra_config

        with self.assertRaises(ValueError):
            validate_entra_config({"tenant_id": "t", "client_id": "c"})

    def test_validate_entra_config_rejects_empty_scopes(self):
        from services.llm.entra import validate_entra_config

        with self.assertRaises(ValueError):
            validate_entra_config({"tenant_id": "t", "client_id": "c", "scopes": []})

    def test_validate_entra_config_rejects_unknown_keys(self):
        from services.llm.entra import validate_entra_config

        with self.assertRaises(ValueError):
            validate_entra_config(
                {"tenant_id": "t", "client_id": "c", "scopes": ["s"], "bogus": True}
            )

    def test_build_ssl_context_uses_system_and_adds_extra_ca(self):
        import datetime
        import ssl
        import tempfile
        from pathlib import Path

        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID

        from services.llm.entra import build_ssl_context

        # Generate a real self-signed CA certificate so load_verify_locations
        # accepts it, proving the context loads a supplementary CA bundle.
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test-ca")])
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.datetime.now(datetime.UTC))
            .not_valid_after(datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256())
        )
        pem = cert.public_bytes(serialization.Encoding.PEM)

        with tempfile.TemporaryDirectory() as tmp:
            ca_file = Path(tmp) / "ca.pem"
            ca_file.write_bytes(pem)
            ctx = build_ssl_context(str(ca_file))
        self.assertIsInstance(ctx, ssl.SSLContext)


class LLMEntraRegistryTests(TestCase):
    @patch("services.llm.registry.OpenAICompatibleClient")
    def test_get_llm_client_entra_passes_token_provider_and_http_client(self, mock_client):
        from services.llm.registry import get_llm_client

        org = Organization.objects.create(name="EntraReg", slug="entra-reg")
        provider = LLMProvider.objects.create(
            organization=org,
            name="Entra Gateway",
            provider_type=LLMProvider.ProviderType.OPENAI_COMPAT,
            base_url="https://gateway.example/eu/openai/v1",
            model="gpt-4",
            auth_type=LLMProvider.AuthType.ENTRA_CLIENT_SECRET,
            auth_config={
                "tenant_id": "tenant-123",
                "client_id": "client-456",
                "scopes": ["api://app/.default"],
            },
            is_default=True,
        )
        provider.client_secret = "s3cr3t"
        provider.save(update_fields=["_client_secret_encrypted"])

        client = get_llm_client(organization_id=str(org.id))

        call_kwargs = mock_client.call_args.kwargs
        self.assertEqual(call_kwargs["base_url"], "https://gateway.example/eu/openai/v1")
        self.assertIsNotNone(call_kwargs["token_provider"])
        self.assertIsNotNone(call_kwargs["http_client"])
        self.assertIs(client, mock_client.return_value)

    @patch("services.llm.registry.OpenAICompatibleClient")
    def test_get_llm_client_api_key_provider_has_no_http_client(self, mock_client):
        from services.llm.registry import get_llm_client

        org = Organization.objects.create(name="ApiKeyReg", slug="apikey-reg")
        LLMProvider.objects.create(
            organization=org,
            name="ApiKey",
            provider_type=LLMProvider.ProviderType.OPENAI_COMPAT,
            base_url="https://api.example/v1",
            model="gpt-4",
            is_default=True,
        )

        get_llm_client(organization_id=str(org.id))

        call_kwargs = mock_client.call_args.kwargs
        self.assertIsNone(call_kwargs["http_client"])
        self.assertIsNone(call_kwargs["token_provider"])


class LLMEntraSerializerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="entra_ser", password="pass")
        self.organization = Organization.objects.create(name="Entra Ser", slug="entra-ser")
        OrganizationMembership.objects.create(
            user=self.user,
            organization=self.organization,
            role=OrganizationMembership.Role.OWNER,
        )
        self.client.force_login(self.user)

    def test_entra_create_requires_client_secret(self):
        response = self.client.post(
            "/api/llm-providers/",
            {
                "organization": str(self.organization.id),
                "name": "Entra No Secret",
                "provider_type": "openai_compat",
                "base_url": "https://gateway.example/global/openai/v1",
                "model": "gpt-4",
                "auth_type": "entra_client_secret",
                "auth_config": {
                    "tenant_id": "tenant-123",
                    "client_id": "client-456",
                    "scopes": ["api://app/.default"],
                },
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("client_secret", response.json())

    def test_entra_create_requires_scopes(self):
        response = self.client.post(
            "/api/llm-providers/",
            {
                "organization": str(self.organization.id),
                "name": "Entra No Scopes",
                "provider_type": "openai_compat",
                "base_url": "https://gateway.example/global/openai/v1",
                "model": "gpt-4",
                "auth_type": "entra_client_secret",
                "client_secret": "s3cr3t",
                "auth_config": {"tenant_id": "tenant-123", "client_id": "client-456"},
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("auth_config", response.json())

    def test_client_secret_is_write_only(self):
        provider = LLMProvider.objects.create(
            organization=self.organization,
            name="Entra WriteOnly",
            provider_type=LLMProvider.ProviderType.OPENAI_COMPAT,
            base_url="https://gateway.example/global/openai/v1",
            model="gpt-4",
            auth_type=LLMProvider.AuthType.ENTRA_CLIENT_SECRET,
            auth_config={
                "tenant_id": "tenant-123",
                "client_id": "client-456",
                "scopes": ["api://app/.default"],
            },
        )
        provider.client_secret = "s3cr3t"
        provider.save(update_fields=["_client_secret_encrypted"])

        response = self.client.get(f"/api/llm-providers/{provider.id}/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("client_secret", response.json())
        self.assertEqual(response.json()["auth_type"], "entra_client_secret")
