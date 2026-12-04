"""Google Drive storage backend
"""

import json
from pathlib import Path

import httpx

TOKEN_URL = "https://oauth2.googleapis.com/token"
FILES_URL = "https://www.googleapis.com/drive/v3/files"
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"

# drive.file scope is conveniently non-sensitive
SCOPE = "https://www.googleapis.com/auth/drive.file"

DEFAULT_FILENAME = "tasksloth.json"


class GoogleDriveBackend:
    def __init__(self, credentials_path: str | Path, filename: str = DEFAULT_FILENAME) -> None:
        creds = json.loads(Path(credentials_path).read_text(encoding="utf-8"))
        self.client_id = creds["client_id"]
        self.client_secret = creds["client_secret"]
        self.refresh_token = creds["refresh_token"]
        self.filename = filename

    def _access_token(self, client: httpx.Client) -> str:
        response = client.post(
            TOKEN_URL,
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if response.status_code == 400:
            raise RuntimeError(
                "Google rejected the refresh token. If your OAuth consent screen is still "
                "in 'Testing' mode, Google revokes refresh tokens after 7 days. Publish "
                "to production, then connect Google Drive again in Settings."
            )
        response.raise_for_status()
        return response.json()["access_token"]

    def _find_file_id(self, client: httpx.Client, token: str) -> str | None:
        response = client.get(
            FILES_URL,
            params={"q": f"name = '{self.filename}' and trashed = false", "fields": "files(id)"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response.raise_for_status()
        files = response.json().get("files", [])
        return files[0]["id"] if files else None

    def read(self) -> dict | None:
        with httpx.Client(timeout=30) as client:
            token = self._access_token(client)
            file_id = self._find_file_id(client, token)
            if file_id is None:
                return None
            response = client.get(
                f"{FILES_URL}/{file_id}",
                params={"alt": "media"},
                headers={"Authorization": f"Bearer {token}"},
            )
            response.raise_for_status()
            return response.json()

    def write(self, snapshot: dict) -> None:
        body = json.dumps(snapshot, indent=2)
        with httpx.Client(timeout=30) as client:
            token = self._access_token(client)
            auth = {"Authorization": f"Bearer {token}"}
            file_id = self._find_file_id(client, token)

            if file_id is None:
                # Create empty file first, then upload content
                created = client.post(FILES_URL, headers=auth, json={"name": self.filename})
                created.raise_for_status()
                file_id = created.json()["id"]

            uploaded = client.patch(
                f"{UPLOAD_URL}/{file_id}",
                params={"uploadType": "media"},
                headers={**auth, "Content-Type": "application/json"},
                content=body.encode("utf-8"),
            )
            uploaded.raise_for_status()
