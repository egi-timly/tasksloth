"""Sync local SQLite database with snapshot in remote storage
"""

import os
from datetime import datetime, timedelta

from sqlmodel import select
import prefs
from models import Area, Occurrence, Project, Task, field_time, new_id, synced_fields, utcnow

from db import data_dir, get_session
import state
from state import retire_orphan_tasks, roll_missed_tasks
from storage import LocalFolderBackend, SyncBackend

# Collection structure
_COLLECTIONS = (("areas", Area), ("projects", Project), ("tasks", Task), ("occurrences", Occurrence))

GDRIVE_CREDENTIALS_PATH = data_dir() / "gdrive_credentials.json"

# Time deleted records are kept
PURGE_AFTER = timedelta(days=30)
# Last successful sync on this device --> point to a file and time
LAST_SYNC_KEY = "last_sync"


def default_backend() -> SyncBackend:
    """Pick a backend locally (default) or GDrive"""
    sync_file = os.environ.get("TASKSLOTH_SYNC_FILE")
    if sync_file:
        return LocalFolderBackend(sync_file)

    if GDRIVE_CREDENTIALS_PATH.exists():
        from gdrive import GoogleDriveBackend  # only needed for Drive

        return GoogleDriveBackend(GDRIVE_CREDENTIALS_PATH)

    raise RuntimeError(
        "No sync target configured. Either connect Google Drive in Settings, "
        "or set TASKSLOTH_SYNC_FILE to a JSON file path inside a folder your "
        "Dropbox/OneDrive/Drive desktop client syncs."
    )


def is_configured() -> bool:
    """Whether there is a backend to sync to"""
    return bool(os.environ.get("TASKSLOTH_SYNC_FILE")) or GDRIVE_CREDENTIALS_PATH.exists()


def sync(backend: SyncBackend | None = None, now: datetime | None = None) -> bool:
    """One full sync roundtrip"""
    backend = backend or default_backend()
    started = now or utcnow()
    remote = backend.read() or {}
    # Sync file has an ID so the software can make sure it is always talking to the same file
    file_id = remote.get("file_id") or new_id()
    last = prefs.get(LAST_SYNC_KEY) or {}
    same_file = last.get("file") is not None and last.get("file") == remote.get("file_id")
    synced_before = datetime.fromisoformat(last["at"]) if same_file else None
    merged, changed = _merge(remote, synced_before, started)
    merged["file_id"] = file_id
    # Skip write phase if nothing changed on this device
    if _by_id(merged) != _by_id(remote) or remote.get("file_id") != file_id:
        backend.write(merged)
    prefs.put(LAST_SYNC_KEY, {"file": file_id, "at": started.isoformat()})
    return changed


def _by_id(snapshot: dict) -> dict:
    """Snapshot keyed by record id"""
    return {key: {r["id"]: r for r in snapshot.get(key, [])} for key, _ in _COLLECTIONS}


def _merge_fields(local, remote) -> bool:
    """Bring `remote`'s newer fields into `local` using the time signature on fields
    """
    names = synced_fields(type(local))
    if not local.field_times and not remote.field_times:
        # Case where neither side has per-field times
        # Newer record takes all
        if remote.updated_at <= local.updated_at:
            return False
        took = any(getattr(local, name) != getattr(remote, name) for name in names)
        for name in names:
            setattr(local, name, getattr(remote, name))
        local.updated_at = remote.updated_at
        return took

    took = False
    times = {}
    for name in names:
        mine, theirs = field_time(local, name), field_time(remote, name)
        mine_value, their_value = getattr(local, name), getattr(remote, name)
        if mine_value == their_value:
            times[name] = max(mine, theirs).isoformat()
        elif theirs > mine or (theirs == mine and str(their_value) > str(mine_value)):
            setattr(local, name, their_value)
            times[name] = theirs.isoformat()
            took = True
        else:
            times[name] = mine.isoformat()
    if times != local.field_times:
        local.field_times = times
    if remote.updated_at > local.updated_at:
        local.updated_at = remote.updated_at
    return took


def _merge(remote: dict, synced_before: datetime | None = None, now: datetime | None = None) -> tuple[dict, bool]:
    """Merge `remote` into the local database
    Returns the merged snapshot + whether the local database changed
    Deleted records are erased permanently at this stage after the purge delay
    """
    now = now or utcnow()
    cutoff = now - PURGE_AFTER
    changed = False
    with get_session() as session:
        # Values that come with their own change times
        # Don't stamp them as changed now (models._stamp_changed_fields)
        session.info["merging"] = True
        for key, model in _COLLECTIONS:
            for raw in remote.get(key, []):
                # .model_validate() (instead of model(**raw)) 
                # so ISO date/datetime strings actually get parsed
                incoming = model.model_validate(raw)
                existing = session.get(model, incoming.id)
                if existing is None:
                    session.add(incoming)
                    changed = True
                elif _merge_fields(existing, incoming):
                    changed = True
        # This device's own changes, stamped like any other
        session.flush()
        session.info["merging"] = False
        if synced_before is not None:
            for key, model in _COLLECTIONS:
                in_file = {raw["id"] for raw in remote.get(key, [])}
                for record in session.exec(select(model)):
                    if record.id not in in_file and record.updated_at <= min(synced_before, cutoff):
                        session.delete(record)
                        changed = changed or not record.is_deleted
        # Prevents orphan tasks on other devices from resurrecting
        if retire_orphan_tasks(session):
            changed = True
        # Skip-missed task synced from a device that hasn't opened
        # the app today may still be on a day that has already passed
        if roll_missed_tasks(session, state._today()):
            changed = True
        for _, model in _COLLECTIONS:  # rule 1
            for record in session.exec(select(model).where(model.is_deleted == True)):  # noqa: E712
                if field_time(record, "is_deleted") < cutoff:
                    session.delete(record)
        session.flush()
        # Also remove deleted task history
        task_ids = set(session.exec(select(Task.id)))
        for record in session.exec(select(Occurrence)):
            if record.task_id not in task_ids:
                session.delete(record)
        session.commit()

        # Snapshot of local DB (now fully merged) including graveyard
        snapshot = {
            key: [record.model_dump(mode="json") for record in session.exec(select(model))]
            for key, model in _COLLECTIONS
        }
        return snapshot, changed
