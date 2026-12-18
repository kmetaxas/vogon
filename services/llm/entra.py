"""Entra ID (Azure AD) authentication for OpenAI-compatible LLM gateways.

Provides service-principal (client-credentials) authentication via a client
secret, with automatic bearer-token refresh, plus explicit system-CA trust
for both the gateway HTTP client and the Entra token endpoint.

The token endpoint and gateway are authenticated against the operating system
trust store (not certifi), so enterprise CA certificates installed in the
container system store are honoured. A supplementary CA bundle can be supplied
via ``LLM_EXTRA_CA_FILE`` and is loaded *alongside* system roots, never
replacing them.
"""

from __future__ import annotations

import ssl
from collections.abc import Awaitable, Callable
from typing import Any

from django.conf import settings

DEFAULT_AUTHORITY = "https://login.microsoftonline.com"

# Configuration keys understood in LLMProvider.auth_config for Entra auth.
ENTRA_REQUIRED_KEYS = ("tenant_id", "client_id", "scopes")
ENTRA_ALLOWED_KEYS = ("tenant_id", "client_id", "scopes", "authority")


def default_authority() -> str:
    return getattr(settings, "LLM_ENTRA_AUTHORITY", "") or DEFAULT_AUTHORITY


def extra_ca_file() -> str | None:
    value = (getattr(settings, "LLM_EXTRA_CA_FILE", "") or "").strip()
    return value or None


def build_ssl_context(extra_ca: str | None = None) -> ssl.SSLContext:
    """Build an SSL context rooted in the system trust store.

    ``ssl.create_default_context()`` loads the operating system CA store (not
    certifi). Any additional deployment-managed CA bundle is added on top.
    """
    ctx = ssl.create_default_context()
    if extra_ca:
        ctx.load_verify_locations(cafile=extra_ca)
    return ctx


def build_gateway_http_client(ssl_context: ssl.SSLContext, timeout: float | None):
    """Build an httpx2 async client configured to trust the given CA context."""
    import httpx2

    return httpx2.AsyncClient(verify=ssl_context, timeout=timeout)


def validate_entra_config(auth_config: dict | None) -> dict:
    """Validate an Entra auth_config, returning a normalized copy.

    Raises ValueError on missing/invalid fields so callers fail clearly rather
    than silently authenticating with the wrong credentials.
    """
    config = auth_config or {}
    unknown = set(config) - set(ENTRA_ALLOWED_KEYS)
    if unknown:
        raise ValueError(f"Unknown Entra auth_config keys: {sorted(unknown)}")

    missing = [k for k in ENTRA_REQUIRED_KEYS if not config.get(k)]
    if missing:
        raise ValueError(f"Missing Entra auth_config keys: {missing}")

    scopes = config.get("scopes")
    if not isinstance(scopes, (list, tuple)) or not scopes:
        raise ValueError("Entra auth_config 'scopes' must be a non-empty list")

    normalized = {
        "tenant_id": str(config["tenant_id"]).strip(),
        "client_id": str(config["client_id"]).strip(),
        "scopes": [str(s) for s in scopes],
    }
    authority = (config.get("authority") or "").strip()
    if authority:
        normalized["authority"] = authority
    return normalized


class EntraClientSecretAuth:
    """Async client-credentials credential exposed as a bearer-token callable.

    The instance is awaitable-callable (``await auth()`` returns a fresh token)
    and owns the underlying credential, so ``close()`` must be called to
    release the aiohttp transport when it is no longer needed.

    The credential and its aiohttp transport are constructed lazily on first
    use: ``aiohttp.TCPConnector`` binds to a running event loop, which does not
    exist when ``get_llm_client`` runs inside ``sync_to_async``.
    """

    def __init__(
        self,
        *,
        tenant_id: str,
        client_id: str,
        client_secret: str,
        scopes: list[str],
        authority: str | None = None,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        self._tenant_id = tenant_id
        self._client_id = client_id
        self._client_secret = client_secret
        self._scopes = scopes
        self._authority = authority or default_authority()
        self._ssl_context = ssl_context
        self._credential: Any = None
        self._token_provider: Callable[[], Awaitable[str]] | None = None

    def _ensure(self) -> Callable[[], Awaitable[str]]:
        provider = self._token_provider
        if provider is None:
            from azure.identity.aio import get_bearer_token_provider

            self._credential = self._make_credential()
            provider = get_bearer_token_provider(self._credential, *self._scopes)
            self._token_provider = provider
        return provider

    def _make_credential(self) -> Any:
        from azure.identity.aio import ClientSecretCredential

        kwargs: dict = {"authority": self._authority}
        if self._ssl_context is not None:
            import aiohttp
            from azure.core.pipeline.transport import AioHttpTransport

            connector = aiohttp.TCPConnector(ssl=self._ssl_context)
            session = aiohttp.ClientSession(connector=connector)
            kwargs["transport"] = AioHttpTransport(session=session, session_owner=True)
        return ClientSecretCredential(
            self._tenant_id, self._client_id, self._client_secret, **kwargs
        )

    async def __call__(self) -> str:
        return await self._ensure()()

    async def close(self) -> None:
        if self._credential is not None:
            await self._credential.close()


def build_entra_auth(
    *,
    auth_config: dict | None,
    client_secret: str,
    ssl_context: ssl.SSLContext,
) -> EntraClientSecretAuth:
    """Build an EntraClientSecretAuth from a provider's auth_config."""
    config = validate_entra_config(auth_config)
    return EntraClientSecretAuth(
        tenant_id=config["tenant_id"],
        client_id=config["client_id"],
        client_secret=client_secret,
        scopes=config["scopes"],
        authority=config.get("authority"),
        ssl_context=ssl_context,
    )
