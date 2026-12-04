"""Right-hand panel: renders whatever is selected (today / area / project)
"""

import flet as ft

from models import Area, Priority, Project, ProjectStatus, TaskStatus, field_time
from state import AppState, is_retired, repeats
from views.common import (
    CARD_BG,
    PROJECT_STATUS_LABELS,
    bold,
    date_label,
    detail_header,
    new_button,
    project_opacity,
    project_status_icon,
    show_notice,
)
from views.editor import open_percent_dialog, open_project_editor, open_task_editor
from views.menus import Menus, menu_target
from views.settings import show_archived
from views.summary_view import build_summary_view
from views.task_row import MUTED, announce_next, build_task_row


def _task_list(
    state: AppState, pane_id: str, tasks: list, on_change, on_edit, on_set_percent, narrow: bool, task_menu
) -> ft.Control:
    """Selected pane's tasks
    """

    def reorder_onto(onto_task_id: str):
        def dropped(task_id: str) -> None:
            if state.place_task(task_id, onto_task_id):
                on_change()

        return dropped

    def row(task, reorder=None):
        return build_task_row(
            state, task, on_change, on_edit=on_edit, narrow=narrow, on_reorder=reorder,
            on_set_percent=on_set_percent, on_menu=task_menu(task),
        )

    to_do = [t for t in tasks if t.status != TaskStatus.done]
    done = sorted((t for t in tasks if t.status == TaskStatus.done), key=lambda t: field_time(t, "status"), reverse=True)
    rows: list[ft.Control] = [row(t, reorder_onto(t.id)) for t in to_do]
    if done and not to_do:
        rows.append(ft.Text("Nothing left to do", color=MUTED, italic=True))
    if done:
        is_open = pane_id in state.completed_open

        def toggle(_):
            state.toggle_completed(pane_id)
            on_change()

        rows.append(
            ft.Container(
                content=ft.Row(
                    [
                        ft.Icon(ft.Icons.EXPAND_MORE if is_open else ft.Icons.CHEVRON_RIGHT, size=18, color=MUTED),
                        ft.Text(f"Completed ({len(done)})", size=13, **bold(), color=MUTED),
                    ],
                    spacing=4,
                ),
                padding=ft.Padding.symmetric(vertical=6),
                on_click=toggle,
                data="completed-toggle",
            )
        )
        if is_open:
            rows += [row(t) for t in done]

    return ft.Column(rows, scroll=ft.ScrollMode.AUTO, expand=True)


def _project_meta(project: Project) -> list[str]:
    meta = []
    if project.status != ProjectStatus.active:
        meta.append(PROJECT_STATUS_LABELS[project.status])
    if project.priority != Priority.none:
        meta.append(f"{project.priority.value.title()} priority")
    if project.due_date:
        meta.append(f"Due {date_label(project.due_date)}")
    return meta


def _project_summary_row(state: AppState, project: Project, on_change, narrow: bool) -> ft.Control:
    def select(_):
        state.select_project(project.id)
        on_change()

    meta = [ft.Text(m, size=12, color=MUTED) for m in _project_meta(project)] or [
        ft.Text("No due date", size=12, color=MUTED)
    ]
    name = ft.Row(
        [*project_status_icon(project), ft.Text(project.name, **bold(), expand=not narrow)],
        spacing=6,
        expand=not narrow,
    )
    header = (
        # Stack name and metadata
        ft.Column([name, ft.Row(meta, spacing=12, wrap=True)], spacing=2)
        if narrow
        else ft.Row([name, *meta])
    )

    return ft.Container(
        content=header,
        padding=10,
        border_radius=8,
        bgcolor=CARD_BG,
        on_click=select,
        opacity=project_opacity(project),
    )


def _build_area(page, state: AppState, area: Area, on_change, narrow: bool, on_back, task_menu) -> ft.Control:
    projects = state.projects_in_area(area.id, include_archived=show_archived())
    tasks = state.tasks_in_area(area.id)

    def edit_task(task):
        open_task_editor(page, state, on_change, task=task)

    def set_percent(task):
        open_percent_dialog(page, state, task, on_change)

    return ft.Container(
        expand=True,
        padding=20,
        content=ft.Column(
            [
                detail_header(area.name, narrow, on_back),
                ft.Row(
                    [
                        new_button("New task", lambda _: open_task_editor(page, state, on_change, area_id=area.id)),
                        new_button(
                            "New project",
                            lambda _: open_project_editor(page, state, on_change, area_id=area.id),
                            icon=ft.Icons.CREATE_NEW_FOLDER_OUTLINED,
                        ),
                    ],
                    wrap=True,
                ),
                ft.Text("Projects", size=14, **bold(), color=MUTED),
                *(
                    [_project_summary_row(state, p, on_change, narrow) for p in projects]
                    or [ft.Text("No projects yet", color=MUTED)]
                ),
                ft.Divider(),
                ft.Text("Tasks", size=14, **bold(), color=MUTED),
                _task_list(state, area.id, tasks, on_change, edit_task, set_percent, narrow, task_menu),
            ],
            expand=True,
            scroll=ft.ScrollMode.AUTO,
        ),
    )


def _build_project(page, state: AppState, project: Project, on_change, narrow: bool, on_back, task_menu) -> ft.Control:
    tasks = state.tasks_in_project(project.id)

    def edit_task(task):
        open_task_editor(page, state, on_change, task=task)

    def set_percent(task):
        open_percent_dialog(page, state, task, on_change)

    edit_project = ft.IconButton(
        icon=ft.Icons.EDIT_OUTLINED,
        tooltip="Edit project",
        on_click=lambda _: open_project_editor(page, state, on_change, project=project),
    )

    details: list[ft.Control] = []
    meta = _project_meta(project)
    if meta:
        details.append(ft.Row([ft.Text(m, size=13, color=MUTED) for m in meta], spacing=16, wrap=True))
    if project.description:
        details.append(ft.Text(project.description, size=13))

    return ft.Container(
        expand=True,
        padding=20,
        content=ft.Column(
            [
                detail_header(project.name, narrow, on_back, actions=[edit_project]),
                *details,
                ft.Divider(),
                new_button("New task", lambda _: open_task_editor(page, state, on_change, project_id=project.id)),
                _task_list(state, project.id, tasks, on_change, edit_task, set_percent, narrow, task_menu),
            ],
            expand=True,
        ),
    )


def build_main_view(page, state: AppState, on_change, narrow: bool = False, on_back=None) -> ft.Control:
    """Main pane
    """
    menus = Menus(page)

    def delete_task(task_id: str) -> None:
        state.delete_task(task_id)
        on_change()

    def skip_task(task):
        moved_to = state.skip_task(task.id)
        on_change()
        announce_next(page, state, task, moved_to, on_change, skipped=True)

    def retire_task(task):
        if not state.retire_task(task.id):
            return
        on_change()

        def undo(_):
            state.update_task(task.id, status=task.status)
            on_change()

        show_notice(page, f"{task.title} retired", action="Undo", on_action=undo)

    def resume_task(task):
        state.resume_task(task.id)
        on_change()

    def task_menu(task):
        actions = [("Edit task", ft.Icons.EDIT_OUTLINED, lambda: open_task_editor(page, state, on_change, task=task))]
        if is_retired(task):
            actions.append(("Resume", ft.Icons.REPLAY, lambda: resume_task(task)))
        elif repeats(task):
            # On to the next date without completing this one
            actions.append(("Skip to next date", ft.Icons.SKIP_NEXT_OUTLINED, lambda: skip_task(task)))
            # Cf AppState.retire_task
            actions.append(("Retire", ft.Icons.EVENT_BUSY_OUTLINED, lambda: retire_task(task)))
        actions.append(("Delete task", ft.Icons.DELETE_OUTLINE, lambda: delete_task(task.id)))
        return menus.menu_for(actions)

    pane_actions = None
    pane = None
    if state.selected_kind == "area":
        area = next((a for a in state.areas if a.id == state.selected_id), None)
        if area is not None:
            pane = _build_area(page, state, area, on_change, narrow, on_back, task_menu)
            pane_actions = [
                ("New task", ft.Icons.ADD, lambda: open_task_editor(page, state, on_change, area_id=area.id)),
                (
                    "New project",
                    ft.Icons.CREATE_NEW_FOLDER_OUTLINED,
                    lambda: open_project_editor(page, state, on_change, area_id=area.id),
                ),
            ]
    elif state.selected_kind == "project":
        project = next((p for p in state.projects if p.id == state.selected_id), None)
        if project is not None:
            pane = _build_project(page, state, project, on_change, narrow, on_back, task_menu)
            pane_actions = [
                ("New task", ft.Icons.ADD, lambda: open_task_editor(page, state, on_change, project_id=project.id)),
            ]
    if pane is None:
        pane = build_summary_view(page, state, on_change, narrow, on_back, task_menu=task_menu)

    if pane_actions:
        pane = menu_target(pane, menus.menu_for(pane_actions), expand=True, data="pane-menu")
    return pane
