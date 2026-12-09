# python-taiga
# Copyright 2015 Nephila
# See LICENSE for details.

from __future__ import annotations

from dataclasses import dataclass

from ..client import TaigaAPI
from ..exceptions import TaigaException, TaigaRestException

DEFAULT_HOST = "https://api.taiga.io"
DEFAULT_TOKEN_TYPE = "Bearer"
DEFAULT_TIMEOUT = 30.0
DEFAULT_RETRIES = 3
STATIC_TOKEN_HINT = (
    "token expired or invalid; static tokens cannot be renewed - "
    "restart with a fresh TAIGA_TOKEN or use TAIGA_USERNAME/TAIGA_PASSWORD"
)


class ConfigError(TaigaException):
    """Raised when there isn't enough information to authenticate, or the server wasn't configured."""


@dataclass
class Credentials:
    host: str = DEFAULT_HOST
    tls_verify: bool = True
    token: str | None = None
    token_type: str = DEFAULT_TOKEN_TYPE
    username: str | None = None
    password: str | None = None
    timeout: float | None = DEFAULT_TIMEOUT
    retries: int = DEFAULT_RETRIES


def build_client(credentials: Credentials) -> TaigaAPI:
    """
    Build and authenticate a :class:`TaigaAPI` client from the given credentials.

    A token takes precedence over username/password if both are set.
    """
    if credentials.token:
        return TaigaAPI(
            host=credentials.host,
            token=credentials.token,
            token_type=credentials.token_type,
            tls_verify=credentials.tls_verify,
            timeout=credentials.timeout,
            retries=credentials.retries,
            raise_server_errors=True,
        )

    if credentials.username and credentials.password:

        def relogin() -> str:
            # Runs while the shared client's RequestMaker lock is held: log in with a throwaway
            # client (plain ``requests.post``), never through the shared RequestMaker.
            fresh = TaigaAPI(host=credentials.host, tls_verify=credentials.tls_verify, timeout=credentials.timeout)
            fresh.auth(credentials.username, credentials.password)
            api.token = fresh.token
            api.token_refresh = fresh.token_refresh
            return fresh.token

        api = TaigaAPI(
            host=credentials.host,
            tls_verify=credentials.tls_verify,
            timeout=credentials.timeout,
            retries=credentials.retries,
            on_unauthorized=relogin,
            raise_server_errors=True,
        )
        api.auth(credentials.username, credentials.password)
        return api

    raise ConfigError("Missing Taiga credentials: provide a token, or both a username and a password.")


_credentials: Credentials | None = None
_client: TaigaAPI | None = None


def configure(credentials: Credentials) -> None:
    """Store the credentials used to lazily build the Taiga client on first use."""
    global _credentials, _client
    _credentials = credentials
    _client = None


def get_client() -> TaigaAPI:
    """Return a lazily-built, process-wide :class:`TaigaAPI` client."""
    global _client
    if _client is None:
        if _credentials is None:
            raise ConfigError("The Taiga MCP server has not been configured with any credentials.")
        _client = build_client(_credentials)
    return _client


def renewal_hint(exc: BaseException) -> str:
    """Return `` (<hint>)`` for a 401 that a static ``TAIGA_TOKEN`` cannot recover from, else ``""``.

    A static-token client has no ``on_unauthorized`` callback, so an expired token keeps
    failing until the server is restarted; in username/password mode the 401 was already
    retried after a fresh login. Reads the cached client only: never builds one.
    """
    if not (isinstance(exc, TaigaRestException) and exc.status_code == 401):
        return ""
    raw_request = getattr(_client, "raw_request", None)
    if raw_request is None or raw_request.on_unauthorized is not None:
        return ""
    return f" ({STATIC_TOKEN_HINT})"
