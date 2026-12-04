"""Sidebar
"""

import flet as ft

import prefs
from layout import SIDEBAR_DEFAULT_WIDTH
from models import ProjectStatus
from state import AppState
from views.common import SELECTED_BG, bold, project_opacity, project_status_icon
from views.dragdrop import AREA, PROJECT, TASK, draggable, drop_target
from views.editor import open_area_editor, open_project_editor
from views.menus import Menus, menu_target
from views.settings import set_show_archived, show_archived

MUTED = "#8a8a8a"
# Keep some empty room at the bottom to right-click/long press
EMPTY_SPACE_BELOW = 120
EMPTY_SIDEBAR_HINT = "Right-click (or press and hold) here to add a theme or project."


def _project_row(state: AppState, project, on_change, on_menu, narrow: bool, indent: int = 0) -> ft.Control:
    is_selected = state.selected_kind == "project" and state.selected_id == project.id
    active = project.status == ProjectStatus.active

    def select(_):
        state.select_project(project.id)
        on_change()

    row = ft.Container(
        content=ft.Row(
            [
                ft.Container(width=8, height=8, bgcolor=project.color, border_radius=4),
                # On hold, archived, etc
                *project_status_icon(project),
                ft.Text(
                    project.name,
                    **bold(is_selected),
                    color=None if active else MUTED,
                    expand=True,
                ),
            ]
        ),
        padding=ft.padding.Padding(left=10 + indent, top=6, right=6, bottom=6),
        border_radius=8,
        bgcolor=SELECTED_BG if is_selected else None,
        opacity=project_opacity(project),
    )
    def task_dropped(task_id: str) -> None:
        if state.move_task(task_id, project_id=project.id):
            on_change()

    def project_dropped(project_id: str) -> None:
        # Move areas and takes this project's place
        if state.place_project(project_id, project.id):
            on_change()

    # Accept dropped tasks (moved in) and dropped projects (reordered)
    targets = drop_target(
        drop_target(row, TASK, task_dropped, ("project", project.id)),
        PROJECT,
        project_dropped,
        ("project-slot", project.id),
        highlight=row,
    )
    movable = draggable(targets, PROJECT, project.id, project.name, narrow)
    return menu_target(movable, on_menu, on_tap=select)


# Areas fold away tracker per device
COLLAPSED_KEY = "sidebar_collapsed"


def is_collapsed(item_id: str) -> bool:
    return item_id in (prefs.get(COLLAPSED_KEY) or [])


def toggle_collapsed(item_id: str) -> None:
    collapsed = set(prefs.get(COLLAPSED_KEY) or [])
    collapsed ^= {item_id}
    prefs.put(COLLAPSED_KEY, sorted(collapsed))


def _chevron(item_id: str, on_change, count: int) -> ft.Control:
    """Folds a group of projects away, or back out
    """
    folded = is_collapsed(item_id)

    def toggle(_):
        toggle_collapsed(item_id)
        on_change()

    return ft.IconButton(
        icon=ft.Icons.CHEVRON_RIGHT if folded else ft.Icons.EXPAND_MORE,
        icon_size=16,
        tooltip=(f"Show {count} project{'s' if count != 1 else ''}" if folded else "Hide projects"),
        style=ft.ButtonStyle(padding=ft.Padding.all(0)),
        width=24,
        height=24,
        on_click=toggle,
        data=f"collapse:{item_id}",
    )


def _area_section(state: AppState, area, on_change, on_menu, project_menu, narrow: bool) -> ft.Control:
    is_selected = state.selected_kind == "area" and state.selected_id == area.id
    projects = state.projects_in_area(area.id, include_archived=show_archived())
    folded = is_collapsed(area.id)

    def select(_):
        state.select_area(area.id)
        on_change()

    header = ft.Container(
        content=ft.Row(
            [
                _chevron(area.id, on_change, len(projects)) if projects else ft.Container(width=24),
                ft.Container(width=10, height=10, bgcolor=area.color, border_radius=5),
                ft.Text(area.name, **bold(), expand=True),
                *([ft.Text(str(len(projects)), size=11, color=MUTED)] if folded and projects else []),
            ],
            spacing=6,
        ),
        padding=6,
        border_radius=8,
        bgcolor=SELECTED_BG if is_selected else None,
    )

    def task_dropped(task_id: str) -> None:
        if state.move_task(task_id, area_id=area.id):
            on_change()

    def project_dropped(project_id: str) -> None:
        if state.move_project(project_id, area.id):
            on_change()

    def area_dropped(area_id: str) -> None:
        if state.place_area(area_id, area.id):
            on_change()

    project_rows = [] if folded else [
        _project_row(state, p, on_change, project_menu(p), narrow, indent=16) for p in projects
    ]
    # Areas are dragged by their header, so project rows below keep their own drags
    movable_header = draggable(
        drop_target(header, TASK, task_dropped, ("area", area.id)), AREA, area.id, area.name, narrow
    )
    section = ft.Column([movable_header, *project_rows], spacing=2)
    # Project dropped anywhere on the section lands in corresponding area
    projects_in = drop_target(section, PROJECT, project_dropped, ("area", area.id), highlight=header)
    # Area dropped anywhere on this section takes its place
    reorderable = drop_target(projects_in, AREA, area_dropped, ("area-slot", area.id), highlight=header)
    return menu_target(reorderable, on_menu, on_tap=select)


def build_sidebar_view(
    page: ft.Page,
    state: AppState,
    on_change,
    narrow: bool = False,
    width: int = SIDEBAR_DEFAULT_WIDTH,
) -> ft.Control:
    menus = Menus(page)

    general_actions = [
        ("New project", ft.Icons.CREATE_NEW_FOLDER_OUTLINED, lambda: open_project_editor(page, state, on_change)),
        ("New theme", ft.Icons.FOLDER_OUTLINED, lambda: open_area_editor(page, state, on_change)),
    ]

    on_sidebar_menu = menus.menu_for(general_actions)

    def deleting(delete, item_id):
        """Deletes, then re-renders
        """
        return lambda: (delete(item_id), on_change())

    menu_for = menus.menu_for

    def today_toggle(kind: str, item):
        """Section of its own on Today (cf today.py)
        """
        word = "theme" if kind == "area" else kind  # areas renamed as Themes on display (models.Area)
        if item.on_today:
            return (f"Unpin {word}", ft.Icons.PUSH_PIN, lambda: (state.set_on_today(kind, item.id, False), on_change()))
        return (f"Pin {word}", ft.Icons.PUSH_PIN_OUTLINED, lambda: (state.set_on_today(kind, item.id, True), on_change()))

    def area_menu(area):
        return menu_for([
            (
                "New project",
                ft.Icons.CREATE_NEW_FOLDER_OUTLINED,
                lambda: open_project_editor(page, state, on_change, area_id=area.id),
            ),
            ("Edit theme", ft.Icons.EDIT_OUTLINED, lambda: open_area_editor(page, state, on_change, area=area)),
            today_toggle("area", area),
            # Cascades to the area's projects and tasks (cf AppState.delete_area)
            ("Delete theme", ft.Icons.DELETE_OUTLINE, deleting(state.delete_area, area.id)),
        ])

    def setting_status(project_id, status):
        return lambda: state.set_project_status(project_id, status) and on_change()

    def project_menu(project):
        # Statuses it could move to
        moves = {
            ProjectStatus.active: [
                ("Put on hold", ft.Icons.PAUSE_CIRCLE_OUTLINE, ProjectStatus.on_hold),
                ("Archive", ft.Icons.ARCHIVE_OUTLINED, ProjectStatus.archived),
            ],
            ProjectStatus.on_hold: [
                ("Resume", ft.Icons.PLAY_CIRCLE_OUTLINE, ProjectStatus.active),
                ("Archive", ft.Icons.ARCHIVE_OUTLINED, ProjectStatus.archived),
            ],
            ProjectStatus.archived: [
                ("Unarchive", ft.Icons.UNARCHIVE_OUTLINED, ProjectStatus.active),
            ],
        }[project.status]
        return menu_for([
            (
                "Edit project",
                ft.Icons.EDIT_OUTLINED,
                lambda: open_project_editor(page, state, on_change, project=project),
            ),
            *[(label, icon, setting_status(project.id, status)) for label, icon, status in moves],
            today_toggle("project", project),
            ("Delete project", ft.Icons.DELETE_OUTLINE, deleting(state.delete_project, project.id)),
        ])

    is_today_selected = state.selected_kind == "today"
    today_row = ft.Container(
        content=ft.Row(
            [
                ft.Icon(icon=ft.Icons.TODAY, size=16),
                ft.Text("Today", **bold(is_today_selected)),
            ]
        ),
        padding=8,
        border_radius=8,
        bgcolor=SELECTED_BG if (is_today_selected and not narrow) else None,
        on_click=lambda _: (state.select_today(), on_change()),
    )

    loose = state.projects_without_area(include_archived=show_archived())
    unassigned_projects = [] if is_collapsed("loose") else [
        _project_row(state, p, on_change, project_menu(p), narrow) for p in loose
    ]
    area_sections = [_area_section(state, a, on_change, area_menu(a), project_menu, narrow) for a in state.areas]

    def project_left_area(project_id: str) -> None:
        if state.move_project(project_id, None):
            on_change()

    heading = ft.Container(
        content=ft.Row(
            [
                *([_chevron("loose", on_change, len(loose))] if loose else []),
                ft.Text("Projects", size=12, color=MUTED),
                *([ft.Text(str(len(loose)), size=11, color=MUTED)] if loose and is_collapsed("loose") else []),
            ],
            spacing=4,
        ),
        padding=4,
        border_radius=6,
    )
    # Dropping a project here takes it out of its area
    loose_projects = drop_target(
        ft.Column([heading, *unassigned_projects], spacing=2), PROJECT, project_left_area, ("no-area",),
        highlight=heading,
    )

    # Everything below Today scrolls as one
    # Leave enough empty space at the bottom
    listing: list[ft.Control] = [loose_projects, ft.Divider(height=1), *area_sections]
    archived = state.archived_count()
    if archived:
        # Archived projects hidden until asked for
        showing = show_archived()

        def toggle_archived(_):
            set_show_archived(not showing)
            on_change()

        listing.append(
            ft.TextButton(
                content=ft.Text("Hide archived" if showing else f"Show archived ({archived})", size=12),
                icon=ft.Icons.ARCHIVE_OUTLINED,
                on_click=toggle_archived,
            )
        )
    listing.append(ft.Container(height=EMPTY_SPACE_BELOW, data="sidebar-space"))
    items: list[ft.Control] = [
        today_row,
        ft.Divider(height=1),
        ft.Column(listing, scroll=ft.ScrollMode.AUTO, expand=True, spacing=8),
    ]
    if not (state.areas or state.projects):
        # For fresh install onboarding
        items.insert(1, ft.Text(EMPTY_SIDEBAR_HINT, size=12, color=MUTED, italic=True))

    host = menu_target(
        ft.Column(items, expand=True, scroll=ft.ScrollMode.AUTO if narrow else None),
        on_sidebar_menu,
        data="sidebar-menu",
    )

    # main.py resizes the sidebar by setting its width directly while divider is dragged
    return ft.Container(
        width=None if narrow else width,
        expand=narrow,
        padding=10,
        content=host,
    )
