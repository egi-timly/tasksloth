"""Sync snapshot local backend
"""

import json
from pathlib import Path
from typing import Protocol


class SyncBackend(Protocol):
    def read(self) -> dict | None:
        """Return stored snapshot, or None if nothing stored"""
        ...

    def write(self, snapshot: dict) -> None:
        ...


class LocalFolderBackend:
    """JSON file on disk"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def read(self) -> dict | None:
        if not self.path.exists():
            return None
        return json.loads(self.path.read_text(encoding="utf-8"))

    def write(self, snapshot: dict) -> None:
        # Deliberately do NOT create the folder. This path is supposed to be
        # inside an existing folder that syncs to a cloud client syncs If it doesn't 
        # exist, then the path is wrong.
        # Silently creating it would write to a plain local directory that syncs 
        # nowhere (silent failure).
        folder = self.path.parent
        if not folder.is_dir():
            raise RuntimeError(
                f"Sync folder does not exist: {folder}\n"
                "TASKSLOTH_SYNC_FILE must point inside a folder that already exists "
                "and is synced by your cloud client (Google Drive for Desktop usually "
                "mounts as drive letter, e.g. G:\\My Drive)."
            )

        # Write to a temp file and rename (prevents upstreaming half-baked snapshots)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        tmp.replace(self.path)
