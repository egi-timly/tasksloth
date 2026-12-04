"""Data models
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from enum import Enum

from sqlalchemy import JSON, event, inspect
from sqlmodel import Field, Session, SQLModel


def new_id() -> str:
    """Generated on-device and offline"""
    return str(uuid.uuid4())


def utcnow() -> datetime:
    """Timezone-aware UTC now (SQLModel rejects naive datetimes for storage)"""
    return datetime.now(timezone.utc)


class TaskStatus(str, Enum):
    todo = "todo"
    in_progress = "in_progress"
    background = "background"
    done = "done"


class ProjectStatus(str, Enum):

    active = "active"
    on_hold = "on_hold"
    archived = "archived"


class ProgressMode(str, Enum):
    """For progress bar enabled tasks"""

    percent = "percent"
    items = "items"


class RepeatUnit(str, Enum):
    """For repeating tasks"""

    none = "none"
    day = "day"
    week = "week"
    month = "month"
    year = "year"


class RepeatMode(str, Enum):
    """For repeating tasks"""

    until_done = "until_done"
    skip_missed = "skip_missed"


class Priority(str, Enum):
    none = "none"
    low = "low"
    medium = "medium"
    high = "high"


class SyncedModel(SQLModel):
    """Common fields needed by every syncable record
    Sync is driven by field_times to keep several devices updated in the correct order
    """

    id: str = Field(default_factory=new_id, primary_key=True)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    is_deleted: bool = Field(default=False)
    field_times: dict[str, str] = Field(default_factory=dict, sa_type=JSON)


# Fields ommitted from merge at sync
_BOOKKEEPING = {"id", "created_at", "updated_at", "field_times"}


def synced_fields(model) -> list[str]:
    return [name for name in model.model_fields if name not in _BOOKKEEPING]


def field_time(record: SyncedModel, name: str, default: datetime | None = None) -> datetime:
    stamp = (record.field_times or {}).get(name)
    if stamp:
        return datetime.fromisoformat(stamp)
    return default if default is not None else record.updated_at


@event.listens_for(Session, "before_flush")
def _stamp_changed_fields(session, _flush_context, _instances) -> None:
    """On every save, note when each field that changed did"""
    if session.info.get("merging"):
        return
    now = utcnow()
    for record in session.dirty:
        if not isinstance(record, SyncedModel):
            continue
        attrs = inspect(record).attrs
        names = synced_fields(type(record))
        changed = {name for name in names if attrs[name].history.has_changes()}
        if not changed:
            continue
        previous = attrs["updated_at"].history.deleted
        before = previous[0] if previous else record.updated_at
        # SQLAlchemy only notices JSON column changes when value is replaced
        record.field_times = {
            name: now.isoformat() if name in changed else field_time(record, name, before).isoformat()
            for name in names
        }
        record.updated_at = now


class Area(SyncedModel, table=True):
    """Area in code = Theme in display"""

    name: str
    color: str = Field(default="#4F8EF7")
    description: str | None = Field(default=None)
    position: int = Field(default=0)  # sidebar order
    on_today: bool = Field(default=False)  # wether pinned theme


class Project(SyncedModel, table=True):
    area_id: str | None = Field(default=None, foreign_key="area.id", index=True)
    name: str
    color: str = Field(default="#4F8EF7")
    description: str | None = Field(default=None)
    due_date: date | None = Field(default=None)
    priority: Priority = Field(default=Priority.none)
    position: int = Field(default=0)  # order in area project group
    status: ProjectStatus = Field(default=ProjectStatus.active)
    on_today: bool = Field(default=False)  # whether pinned project


class Task(SyncedModel, table=True):
    # Drafts are quickly written actions to later convert to full tasks
    draft: bool = Field(default=False)
    project_id: str | None = Field(default=None, foreign_key="project.id", index=True)
    area_id: str | None = Field(default=None, foreign_key="area.id", index=True)
    title: str
    notes: str | None = Field(default=None)
    status: TaskStatus = Field(default=TaskStatus.todo)
    due_date: date | None = Field(default=None)
    priority: Priority = Field(default=Priority.none)
    position: int = Field(default=0)
    # Optional progress bar
    progress_enabled: bool = Field(default=False)
    progress_mode: ProgressMode = Field(default=ProgressMode.percent)
    progress_percent: int = Field(default=0)  # 0-100 percent mode
    progress_total: int = Field(default=0)  # items mode
    progress_done: int = Field(default=0)  # ticked off items
    # Repeating tasks (recurrence.py)
    repeat_unit: RepeatUnit = Field(default=RepeatUnit.none)
    repeat_every: int = Field(default=1)  # every N units
    # Weekly only: specific day repetition
    repeat_weekdays: str = Field(default="")
    repeat_mode: RepeatMode = Field(default=RepeatMode.until_done)
    # Anchor for the schedule to count from
    repeat_anchor: date | None = Field(default=None)

class Outcome(str, Enum):
    done = "done"
    skipped = "skipped"


def occurrence_id(task_id: str, due_date: date) -> str:
    return f"{task_id}:{due_date.isoformat()}"


class Occurrence(SyncedModel, table=True):
    """Past occurrences of repeating tasks (for keeping track of schedules)
    """

    task_id: str = Field(foreign_key="task.id", index=True)
    due_date: date  # which occurrence
    outcome: Outcome
    automatic: bool = Field(default=False)  # only if auto-skip
    resolved_on: date
