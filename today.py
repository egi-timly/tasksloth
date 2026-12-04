"""Today page sections
"""

import random
from dataclasses import dataclass
from datetime import date, timedelta

from models import Priority, RepeatUnit, Task, TaskStatus

# For "Monthly & Yearly", "Coming up"
SOON_DAYS = 7
# Displayed tasks in "From your projects" section
PROJECT_TASKS = 5
# "Do next" section is topped up with suggestions to this many
DO_NEXT_MIN = 3
# Due equivalence for priorities
PRIORITY_DAYS = {Priority.high: 3, Priority.medium: 1, Priority.low: 0, Priority.none: 0}
_RANK = {Priority.high: 3, Priority.medium: 2, Priority.low: 1, Priority.none: 0}
ROUTINE_UNITS = {RepeatUnit.day, RepeatUnit.week}
SEASONAL_UNITS = {RepeatUnit.month, RepeatUnit.year}


# Sections that can be turned off in settings
HIDEABLE = {
    "seasonal": "Monthly & yearly",
    "overdue": "Overdue",
    "due_today": "Due today",
    "routines": "Routines",
    "ongoing": "Ongoing",
    "do_next": "Do next",
    "tomorrow": "Due tomorrow",
    "projects": "From your projects",
    "coming_up": "Coming up",
}


@dataclass(frozen=True)
class Options:
    """(views/settings.today_options)
    """

    soon_days: int = SOON_DAYS 
    project_tasks: int = PROJECT_TASKS 
    suggestions: bool = True 
    hidden: frozenset = frozenset() 


@dataclass
class Section:
    key: str  # stable, e.g. "overdue" or "pinned:<id>": for tests and styling
    title: str
    tasks: list[Task]
    pinned: bool = False


def urgency(item):
    """Sort key for tasks/projects
    Effective due date + priority equivalence
    """
    name = getattr(item, "title", None) or getattr(item, "name", "")
    if item.due_date is None:
        return (1, date.max, -_RANK[item.priority], name.lower())
    effective = item.due_date - timedelta(days=PRIORITY_DAYS[item.priority])
    return (0, effective, -_RANK[item.priority], name.lower())


def is_routine(task: Task) -> bool:
    return task.repeat_unit in ROUTINE_UNITS


def sections(state, today: date, project_statuses, options: Options = Options()) -> list[Section]:
    """Today page sections in order"""
    soon = today + timedelta(days=options.soon_days)
    tomorrow = today + timedelta(days=1)
    status_of = {p.id: p.status for p in state.projects}
    drafts = [t for t in state.drafts() if t.status != TaskStatus.done]
    candidates = [
        t
        for t in state.tasks
        if not t.draft
        and t.status != TaskStatus.done
        and (t.project_id is None or status_of.get(t.project_id) in project_statuses)
    ]
    placed: set[str] = set()

    def take(fits, routines: bool = False, limit: int | None = None, order=urgency, section: str | None = None) -> list[Task]:
        """Place tasks that fit, now placed
        Routines only taken by the Routines section
        Hidden sections takes none
        """
        if section in options.hidden:
            return []
        tasks = sorted(
            (t for t in candidates if t.id not in placed and is_routine(t) == routines and fits(t)), key=order
        )
        tasks = tasks[:limit] if limit is not None else tasks
        placed.update(t.id for t in tasks)
        return tasks

    def due(t: Task, start: date | None = None, end: date | None = None) -> bool:
        return t.due_date is not None and (start is None or t.due_date >= start) and (end is None or t.due_date <= end)

    found: dict[str, Section] = {}

    def add(key: str, title: str, tasks: list[Task], pinned: bool = False) -> None:
        if tasks:
            found[key] = Section(key, title, tasks, pinned)

    def suggestible(t: Task) -> bool:
        """For suggestion sections: no Background and no Repeats"""
        return t.status != TaskStatus.background and t.repeat_unit == RepeatUnit.none

    # Evaluation order
    # Suggestions last so they don't steal from other mandatory categories
    add("drafts", "Drafts", drafts)
    add("seasonal", "Monthly & yearly", take(lambda t: t.repeat_unit in SEASONAL_UNITS and due(t, end=soon), section="seasonal"))
    add("overdue", "Overdue", take(lambda t: due(t, end=today - timedelta(days=1)), section="overdue"))
    add("due_today", "Due today", take(lambda t: due(t, today, today), section="due_today"))
    add("routines", "Routines", take(lambda t: due(t, end=today), routines=True, section="routines"))
    add("ongoing", "Ongoing", take(lambda t: t.status == TaskStatus.in_progress, section="ongoing"))
    do_next = take(lambda t: t.priority == Priority.high, section="do_next")
    add("tomorrow", "Due tomorrow", take(lambda t: due(t, tomorrow, tomorrow), section="tomorrow"))

    # Pinned in sidebar order
    # Pinned projects go before area for consistency
    pinned: list[str] = []
    pinned_projects = {p.id for p in state.projects if p.on_today and p.status in project_statuses}
    pinned_areas = {a.id for a in state.areas if a.on_today}

    def pin(key, title, tasks):
        if tasks:
            pinned.append(key)
            add(key, title, tasks, pinned=True)

    for area in state.areas:
        for project in state.projects_in_area(area.id):
            if project.id in pinned_projects:
                pin(f"pinned:{project.id}", project.name, take(lambda t, pid=project.id: t.project_id == pid))
        if area.id in pinned_areas:
            area_projects = {p.id for p in state.projects_in_area(area.id)}
            pin(
                f"pinned:{area.id}",
                area.name,
                take(lambda t, aid=area.id, ps=area_projects: t.area_id == aid or t.project_id in ps),
            )
    for project in state.projects_without_area():
        if project.id in pinned_projects:
            pin(f"pinned:{project.id}", project.name, take(lambda t, pid=project.id: t.project_id == pid))

    add("coming_up", "Coming up", take(lambda t: due(t, tomorrow, soon), section="coming_up"))

    # From your projects
    from_projects: list[Task] = []
    for project in sorted(
        (
            p for p in state.projects
            if p.status in project_statuses and p.id not in pinned_projects and p.area_id not in pinned_areas
        ),
        key=urgency,
    ):
        room = options.project_tasks - len(from_projects)
        if room <= 0:
            break
        from_projects += take(
            lambda t, pid=project.id: t.project_id == pid and suggestible(t), limit=room, section="projects"
        )
    add("projects", "From your projects", from_projects)

    # Do next + top-ups
    suggestions: list[Task] = []
    if options.suggestions and "do_next" not in options.hidden and len(do_next) < DO_NEXT_MIN:
        shuffle = random.Random(today.toordinal())
        daily = {t.id: shuffle.random() for t in sorted(candidates, key=lambda t: t.id)}
        suggestions = take(
            lambda t: t.due_date is None and suggestible(t),
            limit=DO_NEXT_MIN - len(do_next),
            order=lambda t: (-_RANK[t.priority], daily[t.id]),
        )
    add("do_next", "Do next", do_next + suggestions)

    #Display order
    display = ["drafts", "seasonal", "overdue", "due_today", "routines", "ongoing"]
    display += ["do_next"] if do_next else []
    display += ["tomorrow", "projects", *pinned, "coming_up"]
    display += [] if do_next else ["do_next"]
    return [found[key] for key in display if key in found]
