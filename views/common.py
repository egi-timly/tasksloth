"""Elements shared by more than one view
"""


from datetime import date

import flet as ft

from models import ProjectStatus
from recurrence import short_date


# Backgrounds are defined relative to the active theme
# The app follows the OS light/dark setting by default
SELECTED_BG = ft.Colors.with_opacity(0.14, ft.Colors.PRIMARY)
CARD_BG = ft.Colors.with_opacity(0.06, ft.Colors.ON_SURFACE)
DIVIDER_COLOR = ft.Colors.OUTLINE_VARIANT
# Notices with transparency
NOTICE_BG = ft.Colors.with_opacity(0.85, ft.Colors.INVERSE_SURFACE)


# Registering both versions of the figtree font to solve some overlap font issues
APP_FONT = "Figtree"
BOLD_FONT = "Figtree Bold"


def bold(on: bool = True) -> dict:
    """**bold(), or **bold(is_selected) for text that's bold only sometimes
    """
    return {"weight": ft.FontWeight.BOLD, "font_family": BOLD_FONT} if on else {}


def date_label(day) -> str:
    """"Thu 1 Oct", or "Thu 1 Oct 2027" outside this year
    """
    return short_date(day) if day.year == date.today().year else f"{short_date(day)} {day.year}"


def dialog_open(page) -> bool:
    """Whether a dialog is showing
    """
    stack = getattr(page, "_dialogs", None)
    dialogs = stack.controls if stack is not None else getattr(page, "dialogs", [])
    return any(d.open and not isinstance(d, ft.SnackBar) for d in dialogs)


def show_notice(page, text: str, action: str | None = None, on_action=None) -> ft.SnackBar:
    """A short message at the bottom of the screen, optionally with one action (Undo)
    """
    notice = ft.SnackBar(
        ft.Text(text),
        action=action,
        on_action=on_action,
        show_close_icon=True,
        behavior=ft.SnackBarBehavior.FLOATING,
        bgcolor=NOTICE_BG,
    )
    # SnackBar is a DialogControl, so it goes through show_dialog
    page.show_dialog(notice)
    return notice

# Project statuses
PROJECT_STATUS_LABELS = {
    ProjectStatus.active: "Active",
    ProjectStatus.on_hold: "On hold",
    ProjectStatus.archived: "Archived",
}
PROJECT_STATUS_ICONS = {
    ProjectStatus.on_hold: ft.Icons.PAUSE_CIRCLE_OUTLINE,
    ProjectStatus.archived: ft.Icons.ARCHIVE_OUTLINED,
}
ARCHIVED_OPACITY = 0.5


def project_status_icon(project, size: int = 14) -> list[ft.Control]:
    """Status icon: none when active
    """
    icon = PROJECT_STATUS_ICONS.get(project.status)
    if icon is None:
        return []
    return [ft.Icon(icon=icon, size=size, tooltip=PROJECT_STATUS_LABELS[project.status])]


def project_opacity(project) -> float:
    # 1.0 for "not dimmed"
    return ARCHIVED_OPACITY if project.status == ProjectStatus.archived else 1.0


def is_on_page(control: ft.Control) -> bool:
    """Whether `control` is attached to a running page

    Calling .update() on one that isn't raises, so views check first
    Detached controls turn up for a moment after a re-render replaces the tree
    """
    node = control
    while node is not None:
        if isinstance(node, ft.Page):
            return True
        node = getattr(node, "parent", None)
    return False


DIALOG_WIDTH = 420


def dialog_width(page) -> int:
    """How wide a dialog's contents should be
    page.width is None until the client reports it
    """
    width = getattr(page, "width", None)
    if not width:
        return DIALOG_WIDTH
    return int(min(DIALOG_WIDTH, max(240, width - 96)))


def detail_header(title: str, narrow: bool, on_back, actions: list[ft.Control] | None = None) -> ft.Control:
    """Pane title, preceded by a back arrow on narrow screens
    """
    controls: list[ft.Control] = []
    if narrow and on_back:
        controls.append(ft.IconButton(icon=ft.Icons.ARROW_BACK, tooltip="All lists", on_click=on_back))
    controls.append(ft.Text(title, size=22, **bold(), expand=True))
    controls += actions or []
    return ft.Row(controls, spacing=4)


def new_button(label: str, on_click, icon=ft.Icons.ADD) -> ft.Control:
    """Opens the editor dialog to create something (cf views/editor.py)
    """
    return ft.OutlinedButton(content=label, icon=icon, on_click=on_click)
