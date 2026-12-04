"""Home page: day-to-day summary
"""

from datetime import date

import flet as ft

import today as today_sections
from state import AppState
from views.common import bold, detail_header
from views.editor import open_percent_dialog, open_task_editor
from views.settings import today_options, today_project_statuses
from views.task_row import MUTED, build_task_row

OVERDUE_COLOR = "#e5484d"


def _section(state: AppState, section, on_change, on_edit, on_set_percent, narrow: bool, task_menu=None) -> ft.Control:
    heading = [ft.Text(section.title, size=14, **bold(), color=OVERDUE_COLOR if section.key == "overdue" else MUTED)]
    if section.pinned:
        heading.insert(0, ft.Icon(ft.Icons.PUSH_PIN, size=14, color=MUTED, tooltip="Pinned"))
    return ft.Column(
        [
            ft.Row([*heading, ft.Text(str(len(section.tasks)), size=12, color=MUTED)], spacing=6),
            *[
                build_task_row(
                    state, t, on_change, on_edit=on_edit, context=state.task_context(t), narrow=narrow,
                    on_set_percent=on_set_percent, on_menu=task_menu(t) if task_menu else None,
                )
                for t in section.tasks
            ],
        ],
        spacing=4,
        data=section.key,
    )


def build_summary_view(
    page: ft.Page,
    state: AppState,
    on_change,
    narrow: bool = False,
    on_back=None,
    today: date | None = None,
    task_menu=None,
) -> ft.Control:
    """`task_menu(task)` gives each task row a right-click menu
    Cf today.py for displayed contents
    """
    today = today or date.today()

    def edit_task(task):
        open_task_editor(page, state, on_change, task=task)

    def set_percent(task):
        open_percent_dialog(page, state, task, on_change)

    found = today_sections.sections(state, today, today_project_statuses(), today_options())
    sections: list[ft.Control] = [
        _section(state, section, on_change, edit_task, set_percent, narrow, task_menu) for section in found
    ]
    if not sections:
        sections.append(
            ft.Container(
                content=ft.Text("Nothing due. Clear for now.", color=MUTED),
                padding=20,
            )
        )

    return ft.Container(
        expand=True,
        padding=20,
        content=ft.Column(
            [
                detail_header("Today", narrow, on_back),
                ft.Divider(),
                ft.Column(sections, scroll=ft.ScrollMode.AUTO, expand=True, spacing=16),
            ],
            expand=True,
        ),
    )
