# python-taiga
# Copyright 2015 Nephila
# See LICENSE for details.

from __future__ import annotations

import asyncio
import json
import math
import os

import typer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from pydantic import ValidationError as PydanticValidationError

from .. import __version__
from .auth import (
    DEFAULT_HOST,
    DEFAULT_RETRIES,
    DEFAULT_TIMEOUT,
    DEFAULT_TOKEN_TYPE,
    ConfigError,
    Credentials,
    configure,
    renewal_hint,
)

MAX_TIMEOUT = 86400.0  # one day: anything larger is a typo, and huge values overflow `requests`

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Taiga MCP server & CLI. Prefer TAIGA_TOKEN/TAIGA_PASSWORD env vars over "
    "--token/--password, which can be visible in the process list.",
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"taiga-mcp-server (python-taiga {__version__})")
        raise typer.Exit()


@app.callback()
def _main(
    version: bool | None = typer.Option(
        None, "--version", callback=_version_callback, is_eager=True, help="Show the version and exit."
    ),
) -> None:
    """Taiga MCP server & CLI."""


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() not in ("0", "false", "no", "off")


def _env_number(name: str, default, cast, minimum, maximum=None):
    """Read a numeric env var; raise :class:`ConfigError` naming it unless ``minimum <= value <= maximum``.

    Infinity and NaN are refused: ``requests`` cannot use them as a timeout.
    """
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = cast(raw.strip())
    except ValueError:
        kind = "an integer" if cast is int else "a number"
        raise ConfigError(f"{name} must be {kind}, got {raw!r}.") from None
    if isinstance(value, float) and not math.isfinite(value):
        raise ConfigError(f"{name} must be a finite number, got {raw!r}.")
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {raw!r}.")
    if maximum is not None and value > maximum:
        raise ConfigError(f"{name} must be <= {maximum}, got {raw!r}.")
    return value


def _resolve_credentials(
    host: str | None,
    token: str | None,
    token_type: str | None,
    username: str | None,
    password: str | None,
    tls_verify: bool | None,
) -> Credentials:
    timeout = _env_number("TAIGA_TIMEOUT", DEFAULT_TIMEOUT, float, 0.0, MAX_TIMEOUT)
    return Credentials(
        host=host or os.environ.get("TAIGA_HOST", DEFAULT_HOST),
        tls_verify=_env_bool("TAIGA_TLS_VERIFY", True) if tls_verify is None else tls_verify,
        token=token or os.environ.get("TAIGA_TOKEN"),
        token_type=token_type or os.environ.get("TAIGA_TOKEN_TYPE", DEFAULT_TOKEN_TYPE),
        username=username or os.environ.get("TAIGA_USERNAME"),
        password=password or os.environ.get("TAIGA_PASSWORD"),
        timeout=timeout or None,
        retries=_env_number("TAIGA_RETRIES", DEFAULT_RETRIES, int, 0),
    )


def _configure_from(*args) -> None:
    """Resolve the credentials and configure the server; on a bad setting print it and exit with status 1."""
    try:
        credentials = _resolve_credentials(*args)
    except ConfigError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    configure(credentials)


HostOption = typer.Option(None, help="Taiga instance host (default: TAIGA_HOST env var, or https://api.taiga.io).")
TokenOption = typer.Option(None, help="Taiga auth token (default: TAIGA_TOKEN env var).")
TokenTypeOption = typer.Option(None, help="Type of the auth token (default: TAIGA_TOKEN_TYPE env var, or Bearer).")
UsernameOption = typer.Option(None, help="Taiga username (default: TAIGA_USERNAME env var).")
PasswordOption = typer.Option(None, help="Taiga password (default: TAIGA_PASSWORD env var).")
TlsVerifyOption = typer.Option(
    None,
    "--tls-verify/--no-tls-verify",
    help="Verify TLS certificates (default: TAIGA_TLS_VERIFY env var, or true).",
)


@app.command()
def serve(
    host: str | None = HostOption,
    token: str | None = TokenOption,
    token_type: str | None = TokenTypeOption,
    username: str | None = UsernameOption,
    password: str | None = PasswordOption,
    tls_verify: bool | None = TlsVerifyOption,
) -> None:
    """Run the MCP server over stdio.

    Credentials can be passed as flags or read from the TAIGA_HOST/TAIGA_TOKEN
    or TAIGA_HOST/TAIGA_USERNAME/TAIGA_PASSWORD environment variables. Passing
    --token/--password on the command line can expose them via the process
    list; prefer the environment variables where possible.
    """
    _configure_from(host, token, token_type, username, password, tls_verify)

    from .server import mcp

    mcp.run(transport="stdio")


@app.command("list-tools")
def list_tools(
    host: str | None = HostOption,
    token: str | None = TokenOption,
    token_type: str | None = TokenTypeOption,
    username: str | None = UsernameOption,
    password: str | None = PasswordOption,
    tls_verify: bool | None = TlsVerifyOption,
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Include each tool's JSON input schema."),
) -> None:
    """List every tool exposed by the MCP server."""
    _configure_from(host, token, token_type, username, password, tls_verify)

    from .server import mcp

    tools = asyncio.run(mcp.list_tools())
    for tool in sorted(tools, key=lambda t: t.name):
        dumped = tool.model_dump(by_alias=True, exclude_none=True)
        typer.echo(f"{dumped['name']}\t{dumped.get('description', '')}")
        if verbose:
            typer.echo(json.dumps(dumped["inputSchema"], indent=2))


@app.command()
def call(
    tool_name: str = typer.Argument(..., help="Tool name, as shown by list-tools."),
    arguments: str = typer.Option("{}", "--json", "-j", help="JSON object of arguments for the tool."),
    host: str | None = HostOption,
    token: str | None = TokenOption,
    token_type: str | None = TokenTypeOption,
    username: str | None = UsernameOption,
    password: str | None = PasswordOption,
    tls_verify: bool | None = TlsVerifyOption,
) -> None:
    """Call a single tool directly, bypassing an MCP client.

    Prefer the TAIGA_TOKEN/TAIGA_PASSWORD environment variables over
    --token/--password, which can be visible in the process list.
    """
    try:
        parsed_arguments = json.loads(arguments)
    except json.JSONDecodeError as exc:
        typer.echo(f"Invalid JSON in --json: {exc}", err=True)
        raise typer.Exit(1) from exc

    _configure_from(host, token, token_type, username, password, tls_verify)

    from .server import mcp

    try:
        result = asyncio.run(mcp.call_tool(tool_name, parsed_arguments))
    except ToolError as exc:
        cause = exc.__cause__
        message = str(exc)
        if message.startswith("Unknown tool: "):
            typer.echo(message, err=True)
        elif isinstance(cause, PydanticValidationError):
            typer.echo(f"Invalid arguments for {tool_name}: {cause}", err=True)
        else:
            detail = f"{cause}{renewal_hint(cause)}" if cause is not None else exc
            typer.echo(f"Error calling {tool_name}: {detail}", err=True)
        raise typer.Exit(1) from exc
    except MCPError as exc:
        typer.echo(f"Error calling {tool_name}: {exc}", err=True)
        raise typer.Exit(1) from exc

    payload = result.structured_content if result.structured_content is not None else result.content
    typer.echo(json.dumps(payload, indent=2, default=str))


def main() -> None:
    """Entry point for the ``taiga-mcp-server`` console script."""
    app()


if __name__ == "__main__":
    main()
