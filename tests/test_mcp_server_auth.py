from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from taiga.exceptions import TaigaNetworkError, TaigaRestException
from taiga.mcp_server import auth

from .tools import MockResponse

# --- build_client -------------------------------------------------------------------------


@patch("taiga.mcp_server.auth.TaigaAPI")
def test_build_client_with_token(mock_taiga_api):
    credentials = auth.Credentials(host="https://example.com", token="tok", token_type="Bearer", tls_verify=False)

    result = auth.build_client(credentials)

    mock_taiga_api.assert_called_once_with(
        host="https://example.com",
        token="tok",
        token_type="Bearer",
        tls_verify=False,
        timeout=auth.DEFAULT_TIMEOUT,
        retries=auth.DEFAULT_RETRIES,
        raise_server_errors=True,
    )
    assert result is mock_taiga_api.return_value


@patch("taiga.mcp_server.auth.TaigaAPI")
def test_build_client_prefers_token_over_username_password(mock_taiga_api):
    credentials = auth.Credentials(token="tok", username="alice", password="secret")

    auth.build_client(credentials)

    mock_taiga_api.assert_called_once_with(
        host=auth.DEFAULT_HOST,
        token="tok",
        token_type=auth.DEFAULT_TOKEN_TYPE,
        tls_verify=True,
        timeout=auth.DEFAULT_TIMEOUT,
        retries=auth.DEFAULT_RETRIES,
        raise_server_errors=True,
    )
    mock_taiga_api.return_value.auth.assert_not_called()


@patch("taiga.mcp_server.auth.TaigaAPI")
def test_build_client_with_username_password(mock_taiga_api):
    mock_api = MagicMock()
    mock_taiga_api.return_value = mock_api
    credentials = auth.Credentials(host="https://example.com", username="alice", password="secret", tls_verify=True)

    result = auth.build_client(credentials)

    mock_taiga_api.assert_called_once()
    kwargs = mock_taiga_api.call_args.kwargs
    assert kwargs["host"] == "https://example.com"
    assert kwargs["tls_verify"] is True
    assert kwargs["timeout"] == auth.DEFAULT_TIMEOUT
    assert kwargs["retries"] == auth.DEFAULT_RETRIES
    assert kwargs["raise_server_errors"] is True
    assert callable(kwargs["on_unauthorized"])
    mock_api.auth.assert_called_once_with("alice", "secret")
    assert result is mock_api


def test_credentials_defaults():
    credentials = auth.Credentials()

    assert credentials.timeout == 30.0
    assert credentials.retries == 3
    assert auth.DEFAULT_TIMEOUT == 30.0
    assert auth.DEFAULT_RETRIES == 3


@patch("taiga.mcp_server.auth.TaigaAPI")
def test_build_client_passes_custom_timeout_and_retries(mock_taiga_api):
    credentials = auth.Credentials(token="tok", timeout=None, retries=0)

    auth.build_client(credentials)

    assert mock_taiga_api.call_args.kwargs["timeout"] is None
    assert mock_taiga_api.call_args.kwargs["retries"] == 0


@patch("taiga.mcp_server.auth.TaigaAPI")
def test_build_client_token_mode_has_no_on_unauthorized(mock_taiga_api):
    auth.build_client(auth.Credentials(token="tok"))

    assert "on_unauthorized" not in mock_taiga_api.call_args.kwargs


def test_build_client_token_mode_request_maker_has_no_callback():
    client = auth.build_client(auth.Credentials(token="tok"))

    assert client.raw_request.on_unauthorized is None
    assert client.raw_request.raise_server_errors is True


def test_build_client_password_mode_wires_callback_on_real_client():
    with patch("taiga.mcp_server.auth.TaigaAPI.auth"):
        client = auth.build_client(auth.Credentials(username="alice", password="secret"))

    assert client.on_unauthorized is not None
    assert client._make_request_maker("Bearer").on_unauthorized is client.on_unauthorized
    assert client._make_request_maker("Bearer").raise_server_errors is True


@patch("taiga.mcp_server.auth.TaigaAPI")
def test_on_unauthorized_relogs_in_with_throwaway_client(mock_taiga_api):
    shared = MagicMock()
    shared.token = "old"
    throwaway = MagicMock()
    throwaway.token = "new-token"
    throwaway.token_refresh = "new-refresh"
    mock_taiga_api.side_effect = [shared, throwaway]
    credentials = auth.Credentials(
        host="https://example.com", username="alice", password="secret", tls_verify=False, timeout=7.0
    )

    auth.build_client(credentials)
    callback = mock_taiga_api.call_args_list[0].kwargs["on_unauthorized"]
    result = callback()

    assert result == "new-token"
    assert mock_taiga_api.call_count == 2
    assert mock_taiga_api.call_args_list[1].kwargs == {
        "host": "https://example.com",
        "tls_verify": False,
        "timeout": 7.0,
    }
    throwaway.auth.assert_called_once_with("alice", "secret")
    # the shared client is never used to send the login request, only updated afterwards
    assert shared.auth.call_count == 1
    assert shared.token == "new-token"
    assert shared.token_refresh == "new-refresh"


@patch("taiga.mcp_server.auth.TaigaAPI")
def test_on_unauthorized_propagates_login_failure_without_credentials(mock_taiga_api):
    shared = MagicMock()
    throwaway = MagicMock()
    throwaway.auth.side_effect = RuntimeError("boom")
    mock_taiga_api.side_effect = [shared, throwaway]

    auth.build_client(auth.Credentials(username="alice", password="secret"))
    callback = mock_taiga_api.call_args_list[0].kwargs["on_unauthorized"]

    with pytest.raises(RuntimeError, match="boom") as excinfo:
        callback()
    assert "secret" not in str(excinfo.value)


def test_build_client_without_credentials_raises():
    credentials = auth.Credentials()

    with pytest.raises(auth.ConfigError, match="provide a token"):
        auth.build_client(credentials)


def test_build_client_with_only_username_raises():
    credentials = auth.Credentials(username="alice")

    with pytest.raises(auth.ConfigError, match="provide a token"):
        auth.build_client(credentials)


# --- configure ------------------------------------------------------------------------------


@patch("taiga.mcp_server.auth._client", "stale-client")
@patch("taiga.mcp_server.auth._credentials", None)
def test_configure_stores_credentials_and_resets_client():
    credentials = auth.Credentials(token="tok")

    auth.configure(credentials)

    assert auth._credentials is credentials
    assert auth._client is None


# --- get_client -----------------------------------------------------------------------------


@patch("taiga.mcp_server.auth._client", None)
@patch("taiga.mcp_server.auth._credentials", None)
def test_get_client_without_configuration_raises():
    with pytest.raises(auth.ConfigError, match="not been configured"):
        auth.get_client()


@patch("taiga.mcp_server.auth.build_client")
@patch("taiga.mcp_server.auth._client", None)
@patch("taiga.mcp_server.auth._credentials")
def test_get_client_builds_once_and_caches(mock_credentials, mock_build_client):
    mock_client = MagicMock()
    mock_build_client.return_value = mock_client

    first = auth.get_client()
    second = auth.get_client()

    assert first is mock_client
    assert second is mock_client
    mock_build_client.assert_called_once_with(mock_credentials)


@patch("taiga.mcp_server.auth._client", None)
@patch("taiga.mcp_server.auth._credentials")
@patch("taiga.mcp_server.auth.build_client")
def test_startup_failure_not_cached(mock_build_client, mock_credentials):
    mock_client = MagicMock()
    mock_build_client.side_effect = [TaigaNetworkError("url", 400, "down", "POST"), mock_client]

    with pytest.raises(TaigaNetworkError):
        auth.get_client()
    assert auth._client is None

    assert auth.get_client() is mock_client
    assert auth.get_client() is mock_client
    assert mock_build_client.call_count == 2


# --- end to end: real build_client, `requests` patched ----------------------------------------


def _login_response(token):
    return MockResponse(200, json.dumps({"auth_token": token, "refresh": f"refresh-{token}"}))


@patch("taiga.client.requests")
@patch("taiga.requestmaker.requests.get")
def test_password_mode_relogs_in_and_replays_on_401(requests_get, client_requests):
    client_requests.post.side_effect = [_login_response("t1"), _login_response("t2")]
    requests_get.side_effect = [
        MockResponse(401, '{"detail": "Given token not valid"}'),
        MockResponse(200, json.dumps({"id": 1, "username": "alice"})),
    ]

    client = auth.build_client(auth.Credentials(host="https://taiga.example", username="alice", password="pw"))
    me = client.me()

    assert me.username == "alice"
    assert client_requests.post.call_count == 2
    authorizations = [c.kwargs["headers"]["Authorization"] for c in requests_get.call_args_list]
    assert authorizations == ["Bearer t1", "Bearer t2"]
    assert client.raw_request.token == "t2"
    assert client.token == "t2"
    assert client.token_refresh == "refresh-t2"


@patch("taiga.client.requests")
@patch("taiga.requestmaker.requests.get")
def test_password_mode_failed_relogin_names_the_failure(requests_get, client_requests):
    client_requests.RequestException = requests.RequestException
    client_requests.post.side_effect = [_login_response("t1"), requests.exceptions.ConnectTimeout("pw-in-text")]
    requests_get.return_value = MockResponse(401, '{"detail": "Given token not valid"}')

    client = auth.build_client(auth.Credentials(host="https://taiga.example", username="alice", password="pw"))
    with pytest.raises(TaigaRestException) as excinfo:
        client.me()

    assert excinfo.value.status_code == 401
    assert str(excinfo.value) == (
        '{"detail": "Given token not valid"} (re-login failed: TaigaNetworkError: Network error (ConnectTimeout))'
    )
    assert "pw-in-text" not in str(excinfo.value)
    assert client.raw_request.token == "t1"


@patch("taiga.requestmaker.requests.delete")
def test_mcp_client_raises_on_proxy_error_for_writes(requests_delete):
    requests_delete.return_value = MockResponse(502, "<html>502 Bad Gateway</html>")
    client = auth.build_client(auth.Credentials(host="https://taiga.example", token="tok"))

    with pytest.raises(TaigaRestException) as excinfo:
        client.issues.delete(5)

    assert excinfo.value.status_code == 502
    assert requests_delete.call_count == 1
