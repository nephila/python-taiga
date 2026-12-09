from __future__ import annotations

import json
import os
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from taiga.mcp_server import cli
from taiga.mcp_server.auth import ConfigError

runner = CliRunner()

# --- _env_bool ------------------------------------------------------------------------------


def test_env_bool_default_when_unset():
    with patch.dict("os.environ", {}, clear=False):
        os.environ.pop("TAIGA_TLS_VERIFY", None)
        assert cli._env_bool("TAIGA_TLS_VERIFY", True) is True
        assert cli._env_bool("TAIGA_TLS_VERIFY", False) is False


def test_env_bool_falsy_values():
    for value in ("0", "false", "No", "OFF", " off "):
        with patch.dict("os.environ", {"TAIGA_TLS_VERIFY": value}):
            assert cli._env_bool("TAIGA_TLS_VERIFY", True) is False


def test_env_bool_truthy_values():
    for value in ("1", "true", "yes", "anything-else"):
        with patch.dict("os.environ", {"TAIGA_TLS_VERIFY": value}):
            assert cli._env_bool("TAIGA_TLS_VERIFY", False) is True


# --- _env_number ----------------------------------------------------------------------------


def test_env_number_default_when_unset():
    with patch.dict("os.environ", {}, clear=False):
        os.environ.pop("TAIGA_TIMEOUT", None)
        assert cli._env_number("TAIGA_TIMEOUT", 30.0, float, 0.0) == 30.0


def test_env_number_parses_value():
    with patch.dict("os.environ", {"TAIGA_TIMEOUT": "5"}):
        assert cli._env_number("TAIGA_TIMEOUT", 30.0, float, 0.0) == 5.0
    with patch.dict("os.environ", {"TAIGA_RETRIES": "2"}):
        assert cli._env_number("TAIGA_RETRIES", 3, int, 0) == 2


@pytest.mark.parametrize(
    ("name", "value", "cast", "minimum"),
    [
        ("TAIGA_TIMEOUT", "abc", float, 0.0),
        ("TAIGA_TIMEOUT", "-1", float, 0.0),
        ("TAIGA_RETRIES", "x", int, 0),
        ("TAIGA_RETRIES", "-1", int, 0),
        ("TAIGA_RETRIES", "1.5", int, 0),
    ],
)
def test_env_number_invalid_raises_naming_variable(name, value, cast, minimum):
    with patch.dict("os.environ", {name: value}), pytest.raises(ConfigError, match=name):
        cli._env_number(name, 1, cast, minimum)


@pytest.mark.parametrize("value", ["inf", "-inf", "Infinity", "nan", "1e300", "86400.5"])
def test_resolve_credentials_rejects_non_finite_or_huge_timeout(value):
    with (
        patch.dict("os.environ", {"TAIGA_TIMEOUT": value}),
        pytest.raises(ConfigError, match="TAIGA_TIMEOUT") as excinfo,
    ):
        _resolve()
    assert value in str(excinfo.value)


def test_resolve_credentials_accepts_timeout_cap():
    with patch.dict("os.environ", {"TAIGA_TIMEOUT": "86400"}):
        assert _resolve().timeout == 86400.0


def test_env_number_rejects_above_maximum():
    with (
        patch.dict("os.environ", {"TAIGA_TIMEOUT": "86401"}),
        pytest.raises(ConfigError, match=r"TAIGA_TIMEOUT must be <= 86400"),
    ):
        cli._env_number("TAIGA_TIMEOUT", 30.0, float, 0.0, 86400.0)


def test_env_number_non_finite_message():
    with (
        patch.dict("os.environ", {"TAIGA_TIMEOUT": "inf"}),
        pytest.raises(ConfigError, match=r"TAIGA_TIMEOUT must be a finite number, got 'inf'"),
    ):
        cli._env_number("TAIGA_TIMEOUT", 30.0, float, 0.0)


@pytest.mark.parametrize("value", ["3.0", "2.5", "x", "1e300"])
def test_env_number_int_reports_must_be_integer(value):
    with (
        patch.dict("os.environ", {"TAIGA_RETRIES": value}),
        pytest.raises(ConfigError, match=r"TAIGA_RETRIES must be an integer"),
    ):
        cli._env_number("TAIGA_RETRIES", 3, int, 0)


def test_env_number_float_reports_must_be_number():
    with (
        patch.dict("os.environ", {"TAIGA_TIMEOUT": "abc"}),
        pytest.raises(ConfigError, match=r"TAIGA_TIMEOUT must be a number"),
    ):
        cli._env_number("TAIGA_TIMEOUT", 30.0, float, 0.0)


def _resolve():
    return cli._resolve_credentials(None, "tok", None, None, None, None)


def test_resolve_credentials_timeout_retries_defaults():
    with patch.dict("os.environ", {}, clear=False):
        os.environ.pop("TAIGA_TIMEOUT", None)
        os.environ.pop("TAIGA_RETRIES", None)
        credentials = _resolve()
    assert credentials.timeout == 30.0
    assert credentials.retries == 3


def test_resolve_credentials_timeout_and_retries_from_env():
    with patch.dict("os.environ", {"TAIGA_TIMEOUT": "5", "TAIGA_RETRIES": "0"}):
        credentials = _resolve()
    assert credentials.timeout == 5.0
    assert credentials.retries == 0


def test_resolve_credentials_timeout_zero_disables():
    with patch.dict("os.environ", {"TAIGA_TIMEOUT": "0"}):
        assert _resolve().timeout is None


def test_resolve_credentials_invalid_timeout_raises():
    with (
        patch.dict("os.environ", {"TAIGA_TIMEOUT": "abc"}),
        pytest.raises(ConfigError, match="TAIGA_TIMEOUT"),
    ):
        _resolve()
    with (
        patch.dict("os.environ", {"TAIGA_TIMEOUT": "-1"}),
        pytest.raises(ConfigError, match="TAIGA_TIMEOUT"),
    ):
        _resolve()


def test_resolve_credentials_invalid_retries_raises():
    for value in ("-1", "x"):
        with (
            patch.dict("os.environ", {"TAIGA_RETRIES": value}),
            pytest.raises(ConfigError, match="TAIGA_RETRIES"),
        ):
            _resolve()


# --- serve ------------------------------------------------------------------------------


@patch("taiga.mcp_server.server.mcp")
@patch("taiga.mcp_server.cli.configure")
def test_serve_configures_from_token_argv(mock_configure, mock_mcp):
    result = runner.invoke(cli.app, ["serve", "--host", "https://example.com", "--token", "tok", "--no-tls-verify"])

    assert result.exit_code == 0
    mock_configure.assert_called_once()
    credentials = mock_configure.call_args.args[0]
    assert credentials.host == "https://example.com"
    assert credentials.token == "tok"
    assert credentials.tls_verify is False
    mock_mcp.run.assert_called_once_with(transport="stdio")


@patch("taiga.mcp_server.server.mcp")
@patch("taiga.mcp_server.cli.configure")
def test_serve_configures_from_username_password_argv(mock_configure, mock_mcp):
    runner.invoke(cli.app, ["serve", "--username", "alice", "--password", "secret", "--tls-verify"])

    credentials = mock_configure.call_args.args[0]
    assert credentials.username == "alice"
    assert credentials.password == "secret"
    assert credentials.token is None
    assert credentials.tls_verify is True


@patch("taiga.mcp_server.server.mcp")
@patch("taiga.mcp_server.cli.configure")
def test_serve_reads_credentials_from_env(mock_configure, mock_mcp):
    env = {
        "TAIGA_HOST": "https://env.example.com",
        "TAIGA_TOKEN": "env-tok",
        "TAIGA_TOKEN_TYPE": "Basic",
    }
    with patch.dict("os.environ", env):
        result = runner.invoke(cli.app, ["serve"])

    assert result.exit_code == 0
    credentials = mock_configure.call_args.args[0]
    assert credentials.host == "https://env.example.com"
    assert credentials.token == "env-tok"
    assert credentials.token_type == "Basic"


@patch("taiga.mcp_server.server.mcp")
@patch("taiga.mcp_server.cli.configure")
def test_serve_falls_back_to_tls_verify_env_var(mock_configure, mock_mcp):
    with patch.dict("os.environ", {"TAIGA_TLS_VERIFY": "false"}):
        runner.invoke(cli.app, ["serve", "--token", "tok"])

    assert mock_configure.call_args.args[0].tls_verify is False


@patch("taiga.mcp_server.server.mcp")
@patch("taiga.mcp_server.cli.configure")
def test_serve_defaults_tls_verify_true_without_env_or_flag(mock_configure, mock_mcp):
    with patch.dict("os.environ", {}, clear=False):
        os.environ.pop("TAIGA_TLS_VERIFY", None)
        runner.invoke(cli.app, ["serve", "--token", "tok"])

    assert mock_configure.call_args.args[0].tls_verify is True


# --- list-tools ---------------------------------------------------------------------------


def test_list_tools_lists_all_tool_names():
    result = runner.invoke(cli.app, ["list-tools"])

    assert result.exit_code == 0
    assert "whoami" in result.output
    assert "list_user_stories" in result.output
    assert "create_issue" in result.output


def test_list_tools_includes_create_custom_attribute():
    result = runner.invoke(cli.app, ["list-tools"])

    assert result.exit_code == 0
    assert "create_custom_attribute" in result.output


def test_list_tools_default_excludes_schema():
    result = runner.invoke(cli.app, ["list-tools"])

    assert result.exit_code == 0
    assert '"properties"' not in result.output


def test_list_tools_verbose_includes_schema():
    result = runner.invoke(cli.app, ["list-tools", "--verbose"])

    assert result.exit_code == 0
    assert '"properties"' in result.output


# --- call: success path --------------------------------------------------------------------


@patch("taiga.mcp_server.auth._client", None)
@patch("taiga.mcp_server.auth._credentials", None)
def test_call_success_prints_structured_json_result(monkeypatch):
    import taiga.mcp_server.server as server_mod

    monkeypatch.setattr(
        server_mod, "get_client", lambda: type("C", (), {"me": lambda self: {"id": 1, "username": "demo"}})()
    )

    result = runner.invoke(cli.app, ["call", "whoami", "--json", "{}"])

    assert result.exit_code == 0
    assert json.loads(result.output) == {"id": 1, "username": "demo"}


# --- call: error matrix ---------------------------------------------------------------------


def test_call_invalid_json_errors():
    result = runner.invoke(cli.app, ["call", "whoami", "--json", "{not valid"])

    assert result.exit_code == 1
    assert "Invalid JSON in --json" in result.output


@patch("taiga.mcp_server.auth._client", None)
@patch("taiga.mcp_server.auth._credentials", None)
def test_call_unknown_tool_errors():
    result = runner.invoke(cli.app, ["call", "this_tool_does_not_exist", "--json", "{}"])

    assert result.exit_code == 1
    assert "Unknown tool: this_tool_does_not_exist" in result.output


@patch("taiga.mcp_server.auth._client", None)
@patch("taiga.mcp_server.auth._credentials", None)
def test_call_missing_required_argument_errors():
    result = runner.invoke(cli.app, ["call", "get_project", "--json", "{}"])

    assert result.exit_code == 1
    assert "Invalid arguments for get_project" in result.output


@patch("taiga.mcp_server.auth._client", None)
@patch("taiga.mcp_server.auth._credentials", None)
def test_call_tool_internal_exception_errors(monkeypatch):
    for var in ("TAIGA_TOKEN", "TAIGA_USERNAME", "TAIGA_PASSWORD"):
        monkeypatch.delenv(var, raising=False)

    result = runner.invoke(cli.app, ["call", "whoami", "--json", "{}"])

    assert result.exit_code == 1
    assert "Error calling whoami" in result.output
    assert "credentials" in result.output


# --- bare invocation (breaking change) ---------------------------------------------------


@patch("taiga.mcp_server.server.mcp")
@patch("taiga.mcp_server.cli.configure")
def test_bare_invocation_no_longer_serves(mock_configure, mock_mcp):
    result = runner.invoke(cli.app, [])

    assert "serve" in result.output
    assert result.exit_code != 0
    mock_configure.assert_not_called()
    mock_mcp.run.assert_not_called()


# --- --version --------------------------------------------------------------------------


def test_version_flag_prints_version_and_exits():
    from taiga import __version__

    result = runner.invoke(cli.app, ["--version"])

    assert result.exit_code == 0
    assert __version__ in result.output


@patch("taiga.mcp_server.auth._credentials", None)
def test_call_static_token_401_prints_renewal_hint(monkeypatch):
    from unittest.mock import MagicMock

    import taiga.mcp_server.server as server_mod
    from taiga.exceptions import TaigaRestException

    client = MagicMock()
    client.raw_request.on_unauthorized = None
    client.me.side_effect = TaigaRestException("http://x", 401, '{"detail": "Given token not valid"}', "GET")
    from taiga.mcp_server import auth as auth_mod

    def fake_get_client():
        # like the real get_client: `call` resets the cached client, the first use rebuilds it
        auth_mod._client = client
        return client

    monkeypatch.setattr(auth_mod, "_client", None)
    monkeypatch.setattr(server_mod, "get_client", fake_get_client)

    result = runner.invoke(cli.app, ["call", "whoami", "--json", "{}"])

    assert result.exit_code == 1
    assert "Error calling whoami" in result.output
    assert "static tokens cannot be renewed" in result.output


@pytest.mark.parametrize(
    "args",
    [["serve", "--token", "tok"], ["list-tools", "--token", "tok"], ["call", "whoami", "--token", "tok"]],
)
@patch("taiga.mcp_server.cli.configure")
def test_invalid_env_config_exits_cleanly(mock_configure, args):
    with patch.dict("os.environ", {"TAIGA_TIMEOUT": "abc"}):
        result = runner.invoke(cli.app, args)

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "TAIGA_TIMEOUT must be a number, got 'abc'." in result.output
    mock_configure.assert_not_called()
