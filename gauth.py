"""GDrive sign-in from inside the app
"""

import base64
import hashlib
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from db import data_dir
from gdrive import SCOPE, TOKEN_URL

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
CREDENTIALS_PATH = data_dir() / "gdrive_credentials.json"

# OAuth client from Google Cloud console
APP_DIR = Path(__file__).resolve().parent

# How long to wait for the browser before giving up
TIMEOUT_SECONDS = 300

DONE_PAGE = b"""<!doctype html><meta name="viewport" content="width=device-width">
<body style="font-family:sans-serif;text-align:center;padding-top:20vh">
<h2>Connected to Google Drive</h2>
<p>You can close this tab</p></body>"""

FAILED_PAGE = b"""<!doctype html><meta name="viewport" content="width=device-width">
<body style="font-family:sans-serif;text-align:center;padding-top:20vh">
<h2>Google Drive connection failed</h2></body>"""


def client_config() -> dict:
    """Client id and secret"""
    matches = sorted(APP_DIR.glob("client_secret*.json"))
    if not matches:
        raise RuntimeError("Google client file (client_secret*.json) missing.")
    return json.loads(matches[0].read_text(encoding="utf-8"))["installed"]


def is_connected() -> bool:
    return CREDENTIALS_PATH.exists()


def disconnect() -> None:
    CREDENTIALS_PATH.unlink(missing_ok=True)


def sign_in(open_url) -> None:
    """Full sign in procedure
    """
    client = client_config()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)

    result: dict = {}
    arrived = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            # Browsers also ask for /favicon.ico etc, fetch from the state
            if query.get("state") != state:
                self.send_response(404)
                self.end_headers()
                return
            result.update(query)
            ok = "code" in query
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(DONE_PAGE if ok else FAILED_PAGE)
            arrived.set()

        def log_message(self, *args):  # mute console
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    redirect_uri = f"http://127.0.0.1:{server.server_port}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        open_url(
            AUTH_URL
            + "?"
            + urlencode(
                {
                    "client_id": client["client_id"],
                    "redirect_uri": redirect_uri,
                    "response_type": "code",
                    "scope": SCOPE,
                    "state": state,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    # "offline" required for Google to issue a refresh token
                    # "consent" makes it issue fresh ones even for non-fresh install
                    "access_type": "offline",
                    "prompt": "consent",
                }
            )
        )
        if not arrived.wait(TIMEOUT_SECONDS):
            raise RuntimeError("Timed out while waiting for Google sign-in.")
    finally:
        server.shutdown()
        server.server_close()

    if "code" not in result:
        raise RuntimeError(f"Google sign-in was not completed ({result.get('error', 'unknown error')}).")

    response = httpx.post(
        TOKEN_URL,
        data={
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "code": result["code"],
            "code_verifier": verifier,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    if response.status_code != 200:
        raise RuntimeError(f"Google refused the sign-in: {response.text}")
    refresh_token = response.json().get("refresh_token")
    if not refresh_token:
        raise RuntimeError("Google did not return a refresh token. Try connecting again.")

    CREDENTIALS_PATH.write_text(
        json.dumps(
            {"client_id": client["client_id"], "client_secret": client["client_secret"], "refresh_token": refresh_token},
            indent=2,
        ),
        encoding="utf-8",
    )
