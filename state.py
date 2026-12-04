"""In-memory app state backed by local SQLite database
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlmodel import select

from models import (
    Area, Occurrence, Outcome, Priority, ProgressMode, Project, ProjectStatus, RepeatMode, RepeatUnit, Task,
    TaskStatus, occurrence_id, utcnow,
)
from recurrence import next_occurrence, parse_weekdays

from db import get_session

SelectionKind = str  # "today" | "area" | "project"

_PROGRESS_FIELDS = {"progress_enabled", "progress_mode", "progress_percent", "progress_total", "progress_done"}
_REPEAT_FIELDS = {
    "repeat_unit", "repeat_every", "repeat_weekdays", "repeat_mode", "repeat_anchor",
}
_TASK_UPDATABLE_FIELDS = {
    "title", "notes", "due_date", "priority", "status", "project_id", "area_id", "position",
    *_PROGRESS_FIELDS, *_REPEAT_FIELDS,
}
_PROJECT_UPDATABLE_FIELDS = {
    "name", "description", "area_id", "due_date", "priority", "position", "status", "on_today", "color",
}
_AREA_UPDATABLE_FIELDS = {"name", "on_today", "color"}  # all area dialog edits


def progress_fraction(task: Task) -> float | None:
    """Task progress bar progress"""
    if not task.progress_enabled:
        return None
    if task.progress_mode == ProgressMode.items:
        return task.progress_done / task.progress_total if task.progress_total > 0 else 0.0
    return task.progress_percent / 100


def status_after_progress(status: TaskStatus, before: float | None, after: float | None) -> TaskStatus:
    """Task completion logic for tasks with progress bars"""
    if after is None or after == before:
        return status
    if after >= 1:
        return TaskStatus.done
    if status == TaskStatus.done:
        return TaskStatus.in_progress if after > 0 else TaskStatus.todo
    if status == TaskStatus.todo and after > 0:
        return TaskStatus.in_progress
    return status


def check_progress(percent: int, total: int, done: int) -> None:
    """Validate requested progress"""
    if not 0 <= percent <= 100:
        raise ValueError("A percentage is between 0 and 100")
    if total < 0:
        raise ValueError("A task can't have a negative number of items")
    if not 0 <= done <= total:
        raise ValueError("Items done must be between 0 and the number of items")


def _today() -> date:
    """Today's date"""
    return date.today()


def repeats(task: Task) -> bool:
    return task.repeat_unit != RepeatUnit.none


def is_retired(task: Task) -> bool:
    """Retired repeating tasks"""
    return repeats(task) and task.status == TaskStatus.done


def _resume(task: Task, today: date) -> None:
    """Resuming a repeating task"""
    if task.due_date is not None and task.due_date < today:
        task.due_date = _next_date(task, today - timedelta(days=1))


def _schedule(task: Task) -> tuple:
    """Schedule of a repeating task"""
    return (task.due_date, task.repeat_unit, task.repeat_every, task.repeat_weekdays)


def _settle_repeat(task: Task, schedule_before: tuple | None, today: date, anchor_given: bool = False) -> None:
    """Keep repeating task dates consistent after creation or edition"""
    if not repeats(task):
        return
    task.repeat_every = max(1, task.repeat_every)
    if task.due_date is None:
        task.due_date = today
    if not anchor_given and (task.repeat_anchor is None or _schedule(task) != schedule_before):
        task.repeat_anchor = task.due_date


def _next_date(task: Task, after: date) -> date:
    weekdays = parse_weekdays(task.repeat_weekdays) if task.repeat_unit == RepeatUnit.week else []
    return next_occurrence(task.repeat_unit, task.repeat_every, weekdays, task.repeat_anchor, after)


def _start_next_round(task: Task, due: date) -> None:
    task.due_date = due
    task.status = TaskStatus.todo
    task.progress_percent = 0
    task.progress_done = 0


def _record(session, task: Task, due: date, outcome: Outcome, automatic: bool, today: date) -> None:
    """Write the record of an occurrence"""
    record = session.get(Occurrence, occurrence_id(task.id, due))
    if record is None:
        record = Occurrence(id=occurrence_id(task.id, due), task_id=task.id, due_date=due, outcome=outcome, resolved_on=today)
    record.outcome = outcome
    record.automatic = automatic
    record.resolved_on = today
    record.is_deleted = False
    record.updated_at = utcnow()
    session.add(record)


def _move_on(session, task: Task, outcome: Outcome, today: date, missed: bool = False) -> date:
    """Produce the current occurrence's outcome and move to the next schedule"""
    current = task.due_date
    after = today - timedelta(days=1) if missed else max(current, today)
    next_due = _next_date(task, after)
    _record(session, task, current, outcome, automatic=missed, today=today)
    jumped = _next_date(task, current)
    while jumped < next_due:
        _record(session, task, jumped, Outcome.skipped, automatic=True, today=today)
        jumped = _next_date(task, jumped)
    _start_next_round(task, next_due)
    return next_due


def _advance_if_finished(session, task: Task, status_before: TaskStatus, today: date) -> date | None:
    """Advance a finished repeating task"""
    if not repeats(task) or task.status != TaskStatus.done or status_before == TaskStatus.done:
        return None
    return _move_on(session, task, Outcome.done, today)


def roll_missed_tasks(session, today: date) -> int:
    """Handle skip-missed repeating tasks"""
    rolled = 0
    candidates = session.exec(
        select(Task).where(
            Task.is_deleted == False,  # noqa: E712
            Task.repeat_mode == RepeatMode.skip_missed,
            Task.repeat_unit != RepeatUnit.none,
        )
    )
    for task in candidates:
        if task.due_date is None or task.due_date >= today or task.status == TaskStatus.done:
            continue
        if task.repeat_anchor is None:
            task.repeat_anchor = task.due_date
        _move_on(session, task, Outcome.skipped, today, missed=True)
        task.updated_at = utcnow()
        session.add(task)
        rolled += 1
    return rolled


@dataclass
class Deletion:
    """Handles Undo function by keeping a record of deletions"""

    name: str
    records: list[tuple[type, str]] = field(default_factory=list)
    selection: tuple[str, str | None] = ("today", None)

    def describe(self) -> str:
        went_with = [kind for kind, _ in self.records[1:]]
        counts = [(went_with.count(Project), "project"), (went_with.count(Task), "task")]
        extra = [f"{n} {noun}{'' if n == 1 else 's'}" for n, noun in counts if n]
        return f"“{self.name}”" + (", with " + " and ".join(extra) if extra else "")


def _tombstone(session, record, now, deletion: Deletion) -> None:
    """Soft-delete `record` and note it in `deletion`"""
    if record is None or record.is_deleted:
        return
    record.is_deleted = True
    record.updated_at = now
    session.add(record)
    deletion.records.append((type(record), record.id))


def _has_live_parent(task: Task, live_project_ids: set[str], live_area_ids: set[str]) -> bool:
    """Check that a task has a live parent (required everywhere except drafts)"""
    if task.draft and task.project_id is None and task.area_id is None:
        return True
    in_project = task.project_id is not None and task.project_id in live_project_ids
    in_area = task.area_id is not None and task.area_id in live_area_ids
    return in_project != in_area


def take_slot(ordered_ids: list[str], moving_id: str, target_id: str) -> list[str]:
    """New order after dropping `moving_id` onto `target_id`"""
    target_index = ordered_ids.index(target_id)
    result = [i for i in ordered_ids if i != moving_id]
    result.insert(target_index, moving_id)
    return result


def retire_orphan_tasks(session) -> int:
    """Soft-delete every live task that lacks a live parent"""
    live_projects = {p.id for p in session.exec(select(Project).where(Project.is_deleted == False))}  # noqa: E712
    live_areas = {a.id for a in session.exec(select(Area).where(Area.is_deleted == False))}  # noqa: E712
    now = utcnow()
    retired = 0
    for task in session.exec(select(Task).where(Task.is_deleted == False)):  # noqa: E712
        if not _has_live_parent(task, live_projects, live_areas):
            task.is_deleted = True
            task.updated_at = now
            session.add(task)
            retired += 1
    return retired


class AppState:
    def __init__(self) -> None:
        self.areas: list[Area] = []
        self.projects: list[Project] = []
        self.tasks: list[Task] = []
        self.selected_kind: SelectionKind = "today"
        self.selected_id: str | None = None
        # Only consulted by the narrow layout
        self.showing_detail: bool = False
        # Day when missed tasks were last rolled forward (cf refresh)
        self._rolled_on: date | None = None
        # Call after every change is saved for autosync
        self.on_saved = None
        # Call after every delete to handle Undo
        self.on_deleted = None
        # Call with task id when draft is filed
        self.on_filed = None
        # Projects and areas with open "Completed (N)" sections
        self.completed_open: set[str] = set()
        with get_session() as session:
            if retire_orphan_tasks(session):
                session.commit()
        self.refresh()

    def refresh(self, saved: bool = True) -> None:
        """Reload everything from the database"""
        with get_session() as session:
            # On launch + once per day
            today = _today()
            if today != self._rolled_on:
                if roll_missed_tasks(session, today):
                    session.commit()
                self._rolled_on = today
            self.areas = list(
                session.exec(select(Area).where(Area.is_deleted == False).order_by(Area.position, Area.created_at))  # noqa: E712
            )
            self.projects = list(
                session.exec(
                    select(Project).where(Project.is_deleted == False).order_by(Project.position, Project.created_at)  # noqa: E712
                )
            )
            self.tasks = list(
                session.exec(select(Task).where(Task.is_deleted == False).order_by(Task.position, Task.created_at))  # noqa: E712
            )
        if saved and self.on_saved is not None:
            self.on_saved()

    # -- selection ---------------------------------------------------------

    def select_today(self) -> None:
        self.selected_kind = "today"
        self.selected_id = None
        self.showing_detail = True

    def select_area(self, area_id: str) -> None:
        self.selected_kind = "area"
        self.selected_id = area_id
        self.showing_detail = True

    def select_project(self, project_id: str) -> None:
        self.selected_kind = "project"
        self.selected_id = project_id
        self.showing_detail = True

    def go_back(self) -> None:
        """(Narrow layout only) Go from detail pane to sidebar"""
        self.showing_detail = False

    def go_forward(self) -> None:
        """(Narrow layout only) Reopen whatever the sidebar was left from"""
        self.showing_detail = True

    def _reset_selection(self) -> None:
        """Behavior after deleting selection"""
        self.selected_kind = "today"
        self.selected_id = None
        self.showing_detail = False

    # -- queries -------------------------------------------------------------

    def projects_without_area(self, include_archived: bool = True) -> list[Project]:
        return [
            p for p in self.projects
            if p.area_id is None and (include_archived or p.status != ProjectStatus.archived)
        ]

    def projects_in_area(self, area_id: str, include_archived: bool = True) -> list[Project]:
        return [
            p for p in self.projects
            if p.area_id == area_id and (include_archived or p.status != ProjectStatus.archived)
        ]

    def archived_count(self) -> int:
        return sum(1 for p in self.projects if p.status == ProjectStatus.archived)

    def tasks_in_project(self, project_id: str) -> list[Task]:
        return [t for t in self.tasks if t.project_id == project_id]

    def toggle_completed(self, pane_id: str) -> None:
        self.completed_open ^= {pane_id}

    def tasks_in_area(self, area_id: str) -> list[Task]:
        return [t for t in self.tasks if t.area_id == area_id and t.project_id is None]

    # -- Today page ---------------------------------------------------

    def set_on_today(self, kind: str, item_id: str, shown: bool) -> None:
        """Pin funnction"""
        if kind == "area":
            self.update_area(item_id, on_today=shown)
        else:
            self.update_project(item_id, on_today=shown)

    def drafts(self) -> list[Task]:
        return sorted((t for t in self.tasks if t.draft), key=lambda t: t.created_at, reverse=True)

    def add_draft(self, title: str) -> str | None:
        """Create a new draft"""
        title = title.strip()
        if not title:
            return None
        task = Task(title=title, draft=True)
        task_id = task.id  # read before commit, which expires the object
        with get_session() as session:
            session.add(task)
            session.commit()
        self.refresh()
        return task_id

    def task_context(self, task: Task) -> str | None:
        """Which project/area the task is in"""
        if task.project_id is not None:
            project = next((p for p in self.projects if p.id == task.project_id), None)
            return project.name if project else None
        if task.area_id is not None:
            area = next((a for a in self.areas if a.id == task.area_id), None)
            return area.name if area else None
        return None


    # -- areas ---------------------------------------------------------------

    def add_area(self, name: str, color: str | None = None) -> str | None:
        name = name.strip()
        if not name:
            return None
        area = Area(name=name, position=len(self.areas), **({"color": color} if color else {}))
        area_id = area.id  # read before commit
        with get_session() as session:
            session.add(area)
            session.commit()
        self.refresh()
        return area_id

    def update_area(self, area_id: str, **fields) -> None:
        unknown = set(fields) - _AREA_UPDATABLE_FIELDS
        if unknown:
            raise ValueError(f"Cannot update area fields: {unknown}")
        with get_session() as session:
            area = session.get(Area, area_id)
            if area:
                for key, value in fields.items():
                    setattr(area, key, value)
                area.updated_at = utcnow()  # for sync merge
                session.add(area)
                session.commit()
        self.refresh()

    def delete_area(self, area_id: str) -> Deletion:
        """Affects contained projects/tasks recursively"""
        affected_project_ids: set[str] = set()
        with get_session() as session:
            now = utcnow()
            area = session.get(Area, area_id)
            deletion = Deletion(area.name if area else "", selection=(self.selected_kind, self.selected_id))
            _tombstone(session, area, now, deletion)
            for project in session.exec(select(Project).where(Project.area_id == area_id)):
                affected_project_ids.add(project.id)
                _tombstone(session, project, now, deletion)
                for task in session.exec(select(Task).where(Task.project_id == project.id)):
                    _tombstone(session, task, now, deletion)
            for task in session.exec(select(Task).where(Task.area_id == area_id)):
                _tombstone(session, task, now, deletion)
            session.commit()
        # Also clear selection if it was a project inside this area
        if (self.selected_kind == "area" and self.selected_id == area_id) or (
            self.selected_kind == "project" and self.selected_id in affected_project_ids
        ):
            self._reset_selection()
        self.refresh()
        return self._deleted(deletion)

    def _deleted(self, deletion: Deletion) -> Deletion:
        if deletion.records and self.on_deleted is not None:
            self.on_deleted(deletion)
        return deletion

    def undo_delete(self, deletion: Deletion) -> None:
        """Undo function"""
        with get_session() as session:
            now = utcnow()
            for model, record_id in deletion.records:
                record = session.get(model, record_id)
                if record is not None and record.is_deleted:
                    record.is_deleted = False
                    record.updated_at = now
                    session.add(record)
            # Case where task can't come back because its parent has been deleted
            retire_orphan_tasks(session)
            session.commit()
        self.refresh()
        kind, selected_id = deletion.selection
        if self.selected_kind == "today" and kind == "area" and any(a.id == selected_id for a in self.areas):
            self.select_area(selected_id)
        elif self.selected_kind == "today" and kind == "project" and any(p.id == selected_id for p in self.projects):
            self.select_project(selected_id)

    # -- projects --------------------------------------------------------

    def add_project(
        self,
        name: str,
        area_id: str | None = None,
        priority: Priority = Priority.none,
        due_date: date | None = None,
        description: str | None = None,
        on_today: bool = False,
        color: str | None = None,
    ) -> str | None:
        name = name.strip()
        if not name:
            return None
        siblings = self.projects_in_area(area_id) if area_id else self.projects_without_area()
        project = Project(
            name=name,
            area_id=area_id,
            position=len(siblings),
            priority=priority,
            due_date=due_date,
            description=description or None,
            on_today=on_today,
            **({"color": color} if color else {}),
        )
        project_id = project.id
        with get_session() as session:
            session.add(project)
            session.commit()
        self.refresh()
        return project_id

    def update_project(self, project_id: str, **fields) -> None:
        unknown = set(fields) - _PROJECT_UPDATABLE_FIELDS
        if unknown:
            raise ValueError(f"Cannot update project fields: {unknown}")
        with get_session() as session:
            project = session.get(Project, project_id)
            if project:
                for key, value in fields.items():
                    setattr(project, key, value)
                project.updated_at = utcnow()
                session.add(project)
                session.commit()
        self.refresh()

    def delete_project(self, project_id: str) -> Deletion:
        with get_session() as session:
            now = utcnow()
            project = session.get(Project, project_id)
            deletion = Deletion(project.name if project else "", selection=(self.selected_kind, self.selected_id))
            _tombstone(session, project, now, deletion)
            for task in session.exec(select(Task).where(Task.project_id == project_id)):
                _tombstone(session, task, now, deletion)
            session.commit()
        if self.selected_kind == "project" and self.selected_id == project_id:
            self._reset_selection()
        self.refresh()
        return self._deleted(deletion)

    # -- tasks -------------------------------------------------------------

    def _require_live_parent(self, project_id: str | None, area_id: str | None, draft: bool = False) -> None:
        probe = Task(title="", project_id=project_id, area_id=area_id, draft=draft)
        if not _has_live_parent(probe, {p.id for p in self.projects}, {a.id for a in self.areas}):
            raise ValueError("A task needs exactly one project or area to live in")

    def add_task(
        self,
        title: str,
        project_id: str | None = None,
        area_id: str | None = None,
        priority: Priority = Priority.none,
        due_date: date | None = None,
        notes: str | None = None,
        **extra,
    ) -> None:
        """`extra` takes the task's progress_* and repeat_* fields (see models.Task)."""
        title = title.strip()
        if not title:
            return
        self._require_live_parent(project_id, area_id)
        unknown = set(extra) - _PROGRESS_FIELDS - _REPEAT_FIELDS
        if unknown:
            raise ValueError(f"Not progress or repeat fields: {unknown}")
        with get_session() as session:
            if project_id:
                position = len(self.tasks_in_project(project_id))
            else:
                position = len(self.tasks_in_area(area_id))
            task = Task(
                project_id=project_id,
                area_id=area_id,
                title=title,
                position=position,
                priority=priority,
                due_date=due_date,
                notes=notes or None,
                **extra,
            )
            check_progress(task.progress_percent, task.progress_total, task.progress_done)
            # May start part-way through, or even finished
            task.status = status_after_progress(task.status, None, progress_fraction(task))
            _settle_repeat(task, None, _today(), anchor_given="repeat_anchor" in extra)
            session.add(task)
            session.commit()
        self.refresh()

    def update_task(self, task_id: str, **fields) -> date | None:
        unknown = set(fields) - _TASK_UPDATABLE_FIELDS
        if unknown:
            raise ValueError(f"Cannot update task fields: {unknown}")
        moved_to = None
        with get_session() as session:
            task = session.get(Task, task_id)
            if task:
                before = progress_fraction(task)
                status_before = task.status
                schedule_before = _schedule(task)
                for key, value in fields.items():
                    setattr(task, key, value)
                # Check after applying
                check_progress(task.progress_percent, task.progress_total, task.progress_done)
                task.status = status_after_progress(task.status, before, progress_fraction(task))
                today = _today()
                _settle_repeat(task, schedule_before, today, anchor_given="repeat_anchor" in fields)
                moved_to = _advance_if_finished(session, task, status_before, today)
                if task.draft and (task.project_id or task.area_id):
                    task.draft = False
                # Checked after applying
                self._require_live_parent(task.project_id, task.area_id, task.draft)
                task.updated_at = utcnow()
                session.add(task)
                session.commit()
        self.refresh()
        return moved_to

    def set_task_percent(self, task_id: str, percent: int) -> None:
        self.update_task(task_id, progress_percent=percent)

    def increment_task(self, task_id: str) -> bool:
        """+ button in item mode"""
        task = next((t for t in self.tasks if t.id == task_id), None)
        if task is None or task.progress_done >= task.progress_total:
            return False
        self.update_task(task_id, progress_done=task.progress_done + 1)
        return True

    def decrement_task(self, task_id: str) -> bool:
        """-  button in item mode"""
        task = next((t for t in self.tasks if t.id == task_id), None)
        if task is None or task.progress_done <= 0:
            return False
        self.update_task(task_id, progress_done=task.progress_done - 1)
        return True

    def set_project_status(self, project_id: str, status: ProjectStatus) -> bool:
        project = next((p for p in self.projects if p.id == project_id), None)
        if project is None or project.status == status:
            return False
        self.update_project(project_id, status=status)
        return True

    def move_task(self, task_id: str, project_id: str | None = None, area_id: str | None = None) -> bool:
        """Accessed via drag and drop"""
        task = next((t for t in self.tasks if t.id == task_id), None)
        if task is None or (task.project_id, task.area_id) == (project_id, area_id):
            return False
        siblings = self.tasks_in_project(project_id) if project_id else self.tasks_in_area(area_id)
        self.update_task(task_id, project_id=project_id, area_id=area_id, position=len(siblings))
        if task.draft and self.on_filed is not None:
            self.on_filed(task_id)
        return True

    def move_project(self, project_id: str, area_id: str | None) -> bool:
        """Move a project in/out of area"""
        project = next((p for p in self.projects if p.id == project_id), None)
        if project is None or project.area_id == area_id:
            return False
        if area_id is not None and area_id not in {a.id for a in self.areas}:
            raise ValueError("Can't move a project into an area that doesn't exist")
        siblings = self.projects_in_area(area_id) if area_id else self.projects_without_area()
        self.update_project(project_id, area_id=area_id, position=len(siblings))
        return True

    # -- reordering --

    def _apply_order(self, model, ordered_ids: list[str], moved_id: str, **moved_fields) -> bool:
        """Reindex items for positioning"""
        now = utcnow()
        changed = False
        with get_session() as session:
            for index, item_id in enumerate(ordered_ids):
                record = session.get(model, item_id)
                if record is None:
                    continue
                updates = {"position": index, **(moved_fields if item_id == moved_id else {})}
                if all(getattr(record, key) == value for key, value in updates.items()):
                    continue
                for key, value in updates.items():
                    setattr(record, key, value)
                record.updated_at = now
                session.add(record)
                changed = True
            if changed:
                session.commit()
        self.refresh()
        return changed

    def place_area(self, area_id: str, onto_area_id: str) -> bool:
        if area_id == onto_area_id:
            return False
        order = take_slot([a.id for a in self.areas], area_id, onto_area_id)
        return self._apply_order(Area, order, area_id)

    def place_project(self, project_id: str, onto_project_id: str) -> bool:
        onto = next((p for p in self.projects if p.id == onto_project_id), None)
        if onto is None or project_id == onto_project_id:
            return False
        siblings = self.projects_in_area(onto.area_id) if onto.area_id else self.projects_without_area()
        order = take_slot([p.id for p in siblings], project_id, onto_project_id)
        return self._apply_order(Project, order, project_id, area_id=onto.area_id)

    def place_task(self, task_id: str, onto_task_id: str) -> bool:
        onto = next((t for t in self.tasks if t.id == onto_task_id), None)
        if onto is None or task_id == onto_task_id:
            return False
        siblings = self.tasks_in_project(onto.project_id) if onto.project_id else self.tasks_in_area(onto.area_id)
        order = take_slot([t.id for t in siblings], task_id, onto_task_id)
        return self._apply_order(Task, order, task_id, project_id=onto.project_id, area_id=onto.area_id)

    def set_task_status(self, task_id: str, status: TaskStatus) -> date | None:
        """Checkbox"""
        moved_to = None
        with get_session() as session:
            task = session.get(Task, task_id)
            if task:
                status_before = task.status
                task.status = status
                moved_to = _advance_if_finished(session, task, status_before, _today())
                if repeats(task) and status_before == TaskStatus.done and status != TaskStatus.done:
                    _resume(task, _today())  # unticking a retired task
                task.updated_at = utcnow()
                session.add(task)
                session.commit()
        self.refresh()
        return moved_to

    def skip_task(self, task_id: str) -> date | None:
        """Skip repeating task current occurrence"""
        moved_to = None
        with get_session() as session:
            task = session.get(Task, task_id)
            if task and repeats(task):
                moved_to = _move_on(session, task, Outcome.skipped, _today())
                task.updated_at = utcnow()
                session.add(task)
                session.commit()
        self.refresh()
        return moved_to

    def retire_task(self, task_id: str) -> bool:
        """Retire repeating task"""
        with get_session() as session:
            task = session.get(Task, task_id)
            if task is None or not repeats(task) or task.status == TaskStatus.done:
                return False
            task.status = TaskStatus.done
            task.updated_at = utcnow()
            session.add(task)
            session.commit()
        self.refresh()
        return True

    def resume_task(self, task_id: str) -> None:
        """Resume retired repeating task"""
        self.set_task_status(task_id, TaskStatus.todo)

    def undo_move(self, before: Task) -> None:
        """Undo a tick or skip on a repeating task"""
        with get_session() as session:
            task = session.get(Task, before.id)
            if task is None or task.due_date == before.due_date:
                return
            recorded = session.exec(
                select(Occurrence).where(
                    Occurrence.task_id == task.id,
                    Occurrence.due_date >= before.due_date,
                    Occurrence.due_date < task.due_date,
                )
            )
            now = utcnow()
            for record in recorded:
                # Soft deletion
                record.is_deleted = True
                record.updated_at = now
                session.add(record)
            for field in ("status", "due_date", "repeat_anchor", "progress_percent", "progress_done"):
                setattr(task, field, getattr(before, field))
            task.updated_at = now
            session.add(task)
            session.commit()
        self.refresh()

    def occurrences(self, task_id: str) -> list[Occurrence]:
        """Repeating task history of occurrences"""
        with get_session() as session:
            return list(
                session.exec(
                    select(Occurrence)
                    .where(Occurrence.task_id == task_id, Occurrence.is_deleted == False)  # noqa: E712
                    .order_by(Occurrence.due_date)
                )
            )

    def delete_task(self, task_id: str) -> Deletion:
        with get_session() as session:
            task = session.get(Task, task_id)
            deletion = Deletion(task.title if task else "", selection=(self.selected_kind, self.selected_id))
            _tombstone(session, task, utcnow(), deletion)
            session.commit()
        self.refresh()
        return self._deleted(deletion)
