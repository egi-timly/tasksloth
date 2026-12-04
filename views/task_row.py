"""Single task row, reused by summary, area, and project views
"""

from datetime import date

import flet as ft

from models import Priority, ProgressMode, RepeatUnit, Task, TaskStatus
from recurrence import describe, parse_weekdays, short_date
from state import AppState, is_retired, progress_fraction, repeats
from views.common import date_label, show_notice
from views.dragdrop import TASK, draggable, drop_target
from views.menus import menu_target

MUTED = "#8a8a8a"
OVERDUE = "#e5484d"
_PRIORITY_COLOR = {
    Priority.none: "#9e9e9e",
    Priority.low: "#4F8EF7",
    Priority.medium: "#f5a623",
    Priority.high: "#e5484d",
}


def announce_next(page, state: AppState, before: Task, moved_to, on_change, skipped: bool = False) -> None:
    """Notice for repeating tasks date move (when ticked/skipped)
    """
    if not moved_to or page is None:
        return

    def undo(_):
        state.undo_move(before)
        on_change()

    what = "skipped" if skipped else "done"
    show_notice(page, f"{before.title} · {what}, next: {short_date(moved_to)}", action="Undo", on_action=undo)


def announce_done(page, state: AppState, before: Task, on_change) -> None:
    """Notice for completed tasks
    """
    after = next((t for t in state.tasks if t.id == before.id), None)
    if page is None or after is None or repeats(before) or before.status == TaskStatus.done:
        return
    if after.status != TaskStatus.done:
        return

    def undo(_):
        state.update_task(
            before.id,
            status=before.status,
            progress_percent=before.progress_percent,
            progress_done=before.progress_done,
        )
        on_change()

    show_notice(page, f"{before.title} done", action="Undo", on_action=undo)


def _page_of(e):
    """Which page an event came from
    Read it before re-rendering
    """
    return e.page if e is not None else None


def _moved_to(state: AppState, before: Task):
    """Where repeating task's due date went, if just moved
    """
    after = next((t for t in state.tasks if t.id == before.id), None)
    if repeats(before) and after is not None and after.due_date != before.due_date:
        return after.due_date
    return None


def build_task_row(
    state: AppState,
    task: Task,
    on_change,
    on_edit=None,
    context: str | None = None,
    narrow: bool = False,
    on_reorder=None,
    on_set_percent=None,
    on_menu=None,
) -> ft.Control:
    """`on_edit(task)` opens the editor
    `context` names task project or area

    With `on_reorder(dragged_task_id)`, another task dropped on this row reorders

    With `on_set_percent(task)`, set percentages for progress bars

    With `on_menu` (cf views/menus.py), opens menu with righ-click or long press
    """
    done = task.status == TaskStatus.done

    def toggle_done(e):
        page = _page_of(e)  # before on_change() re-renders this row away
        moved_to = state.set_task_status(task.id, TaskStatus.todo if done else TaskStatus.done)
        on_change()
        announce_next(page, state, task, moved_to, on_change)
        announce_done(page, state, task, on_change)

    meta: list[ft.Control] = []
    if task.draft:
        meta.append(ft.Text("Draft", size=11, color=MUTED, italic=True))
    if context:
        meta.append(ft.Text(context, size=11, color=MUTED))
    if task.priority != Priority.none:
        meta.append(ft.Text(task.priority.value.title(), size=11, color=_PRIORITY_COLOR[task.priority]))
    if task.status == TaskStatus.in_progress:
        meta.append(ft.Text("In progress", size=11, color=_PRIORITY_COLOR[Priority.low]))
    elif task.status == TaskStatus.background:
        meta.append(ft.Text("Background", size=11, color=MUTED))
    if task.due_date:
        overdue = not done and task.due_date < date.today()
        meta.append(ft.Text(f"Due {date_label(task.due_date)}", size=11, color=OVERDUE if overdue else MUTED))
    if repeats(task):
        weekdays = parse_weekdays(task.repeat_weekdays) if task.repeat_unit == RepeatUnit.week else []
        meta.append(
            ft.Row(
                [
                    ft.Icon(ft.Icons.REPEAT, size=12, color=MUTED),
                    ft.Text(
                        describe(task.repeat_unit, task.repeat_every, weekdays) + (" · retired" if is_retired(task) else ""),
                        size=11,
                        color=MUTED,
                    ),
                ],
                spacing=2,
                tight=True,
            )
        )

    title = ft.Text(
        task.title,
        style=ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH) if done else None,
        color=MUTED if done else None,
    )
    body = ft.Column(
        [title, ft.Row(meta, spacing=10, run_spacing=2, wrap=True)] if meta else [title],
        spacing=2,
        expand=True,
    )

    fraction = progress_fraction(task)
    progress_controls: list[ft.Control] = []
    if fraction is not None:
        if task.progress_mode == ProgressMode.items:
            def step(change):
                def pressed(e):
                    page = _page_of(e)  # before on_change() re-renders this row away
                    if change(task.id):
                        on_change()
                        # Ticking off the last item finishes the task (repeating tasks move on)
                        announce_next(page, state, task, _moved_to(state, task), on_change)
                        announce_done(page, state, task, on_change)

                return pressed

            progress_controls = [
                ft.IconButton(
                    icon=ft.Icons.REMOVE_CIRCLE_OUTLINE,
                    tooltip=None if narrow else "Untick one item",
                    on_click=step(state.decrement_task),
                    disabled=task.progress_done <= 0,
                ),
                ft.Text(f"{task.progress_done}/{task.progress_total}", size=12, color=MUTED),
                ft.IconButton(
                    icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                    tooltip=None if narrow else "Tick off one item",
                    on_click=step(state.increment_task),
                    # Nothing left to tick off
                    disabled=task.progress_done >= task.progress_total,
                ),
            ]
        else:
            progress_controls = [
                ft.TextButton(
                    content=ft.Text(f"{task.progress_percent}%", size=12),
                    tooltip=None if (narrow or not on_set_percent) else "Set progress",
                    on_click=(lambda _: on_set_percent(task)) if on_set_percent else None,
                )
            ]

    clickable = ft.Container(
        content=ft.Row([ft.Checkbox(value=done, on_change=toggle_done), body, *progress_controls]),
        on_click=(lambda _: on_edit(task)) if (on_edit and not on_menu) else None,
        ink=not on_menu,
        border_radius=6,
        # Hover hint for the mouse
        tooltip="Edit task" if (on_edit and not narrow) else None,
    )
    parts: list[ft.Control] = [clickable]
    if fraction is not None:  # only for relevant tasks
        parts.append(ft.ProgressBar(value=fraction, height=3, color=_PRIORITY_COLOR[task.priority]))
    row: ft.Control = ft.Column(parts, spacing=2)
    if on_reorder is not None:
        row = drop_target(row, TASK, on_reorder, ("task-slot", task.id), highlight=clickable)
    # cf views/dragdrop.py
    movable = draggable(row, TASK, task.id, task.title, narrow)
    if on_menu is None:
        return movable
    return menu_target(movable, on_menu, on_tap=(lambda _: on_edit(task)) if on_edit else None)
