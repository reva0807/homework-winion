from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import requests


class GoogleAuthError(RuntimeError):
    """Raised when no working Google access token can be obtained."""


DEFAULT_CLIENT_PATH = Path(".codex_secrets/google_oauth_client.json")
DEFAULT_TOKEN_PATH = Path(".codex_secrets/google_oauth_token.json")
AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
DEFAULT_SCOPES = [
    "https://www.googleapis.com/auth/presentations.readonly",
    "https://www.googleapis.com/auth/documents.readonly",
]


def get_google_access_token(interactive: bool = False) -> str:
    env_token = os.getenv("GOOGLE_OAUTH_ACCESS_TOKEN") or os.getenv("GOOGLE_ACCESS_TOKEN")
    if env_token:
        return env_token

    token_path = _token_path()
    if token_path.exists():
        token_data = json.loads(token_path.read_text())
        access_token = token_data.get("access_token")
        expires_at = token_data.get("expires_at", 0)
        if access_token and expires_at > time.time() + 60:
            return access_token

        refresh_token = token_data.get("refresh_token")
        if refresh_token:
            refreshed = _refresh_access_token(refresh_token)
            _write_token_cache({**token_data, **refreshed, "refresh_token": refresh_token})
            return refreshed["access_token"]

    if interactive:
        token_data = _run_installed_app_oauth()
        _write_token_cache(token_data)
        return token_data["access_token"]

    gcloud_python = os.getenv("CLOUDSDK_PYTHON")
    commands = [
        ["gcloud", "auth", "print-access-token"],
        ["gcloud", "auth", "application-default", "print-access-token"],
    ]

    errors: list[str] = []
    for command in commands:
        try:
            completed = subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                env=os.environ.copy(),
            )
            token = completed.stdout.strip()
            if token:
                return token
        except FileNotFoundError:
            errors.append(f"{' '.join(command)}: command not found")
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            errors.append(f"{' '.join(command)}: {stderr or 'failed'}")

    hint = (
        "Set GOOGLE_OAUTH_ACCESS_TOKEN, or add desktop OAuth client credentials at "
        f"{_client_path()} and rerun with interactive login enabled, or fix gcloud auth. "
        "If gcloud is installed but broken, try setting CLOUDSDK_PYTHON to a working Python before rerunning."
    )
    if gcloud_python:
        hint += f" Current CLOUDSDK_PYTHON={gcloud_python!r}."
    raise GoogleAuthError(hint + " Errors: " + " | ".join(errors))


def login_with_google_oauth() -> Path:
    token_data = _run_installed_app_oauth()
    token_path = _write_token_cache(token_data)
    return token_path


def _run_installed_app_oauth() -> dict:
    client_config = _load_client_config()
    port = _find_open_port()
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    state = secrets.token_urlsafe(24)
    auth_url = _build_auth_url(client_config["client_id"], redirect_uri, state)

    auth_response = _receive_oauth_callback(port, auth_url, state)
    if "error" in auth_response:
        raise GoogleAuthError(f"Google OAuth returned an error: {auth_response['error']}")
    code = auth_response.get("code")
    if not code:
        raise GoogleAuthError("Google OAuth did not return an authorization code.")

    token_response = requests.post(
        TOKEN_ENDPOINT,
        data={
            "code": code,
            "client_id": client_config["client_id"],
            "client_secret": client_config["client_secret"],
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    if not token_response.ok:
        raise GoogleAuthError(
            f"OAuth token exchange failed with {token_response.status_code}: {token_response.text}"
        )
    token_data = token_response.json()
    return _normalize_token_data(token_data)


def _refresh_access_token(refresh_token: str) -> dict:
    client_config = _load_client_config()
    token_response = requests.post(
        TOKEN_ENDPOINT,
        data={
            "refresh_token": refresh_token,
            "client_id": client_config["client_id"],
            "client_secret": client_config["client_secret"],
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if not token_response.ok:
        raise GoogleAuthError(
            f"OAuth token refresh failed with {token_response.status_code}: {token_response.text}"
        )
    return _normalize_token_data(token_response.json())


def _normalize_token_data(token_data: dict) -> dict:
    expires_in = int(token_data.get("expires_in", 3600))
    return {
        "access_token": token_data["access_token"],
        "refresh_token": token_data.get("refresh_token"),
        "scope": token_data.get("scope"),
        "token_type": token_data.get("token_type", "Bearer"),
        "expires_at": int(time.time()) + expires_in,
    }


def _load_client_config() -> dict[str, str]:
    client_path = _client_path()
    if not client_path.exists():
        raise GoogleAuthError(
            "Missing desktop OAuth client credentials. "
            f"Create a Google OAuth Desktop App client and save the JSON at {client_path}."
        )
    payload = json.loads(client_path.read_text())
    installed = payload.get("installed") or payload.get("web")
    if not installed:
        raise GoogleAuthError(
            f"OAuth client file at {client_path} must contain an 'installed' client config."
        )
    return {
        "client_id": installed["client_id"],
        "client_secret": installed["client_secret"],
    }


def _build_auth_url(client_id: str, redirect_uri: str, state: str) -> str:
    query = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(DEFAULT_SCOPES),
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
        }
    )
    return f"{AUTHORIZATION_ENDPOINT}?{query}"


def _receive_oauth_callback(port: int, auth_url: str, expected_state: str) -> dict[str, str]:
    class OAuthHandler(BaseHTTPRequestHandler):
        response_payload: dict[str, str] = {}

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query)
            OAuthHandler.response_payload = {
                key: values[0] for key, values in params.items() if values
            }
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body><h1>Google login complete</h1><p>You can close this tab and return to the terminal.</p></body></html>"
            )

        def log_message(self, format: str, *args) -> None:  # noqa: A003
            return

    server = HTTPServer(("127.0.0.1", port), OAuthHandler)
    server.timeout = 300
    opened = webbrowser.open(auth_url)
    if not opened:
        print(f"Open this URL in your browser to continue Google login:\n{auth_url}")
    server.handle_request()
    response = OAuthHandler.response_payload
    state = response.get("state")
    if state != expected_state:
        raise GoogleAuthError("OAuth state mismatch. Please retry login.")
    return response


def _find_open_port() -> int:
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _write_token_cache(token_data: dict) -> Path:
    token_path = _token_path()
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(json.dumps(token_data, indent=2))
    return token_path


def _client_path() -> Path:
    return Path(os.getenv("GOOGLE_OAUTH_CLIENT_PATH", DEFAULT_CLIENT_PATH))


def _token_path() -> Path:
    return Path(os.getenv("GOOGLE_OAUTH_TOKEN_PATH", DEFAULT_TOKEN_PATH))
