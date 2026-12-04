"""
Moving tasks and projects by drag and drop
"""

import flet as ft

from state import AppState
from views.common import bold, is_on_page
from views.settings import show_archived

TASK = "task"
PROJECT = "project"
AREA = "area"

DROP_HIGHLIGHT = ft.Colors.with_opacity(0.3, ft.Colors.PRIMARY)
# Zone a task is dragged into to open the phone panel
# Only on screen while a task is being dragged
EDGE_FRACTION = 0.2
EDGE_MIN_WIDTH = 56
# For drags that begins near the edge
# Otherwise it would start inside the zone and pop the panel
EDGE_GAP = 24
EDGE_SMALLEST = 16
PANEL_WIDTH = 300
CLOSE_ZONE_FRACTION = 1 / 3


def draggable(content: ft.Control, group: str, item_id: str, label: str, narrow: bool) -> ft.Control:
    """Make `content` draggable as `group` item `item_id`, previewed as `label`
    """
    # Padding the preview by the press point snapes to the card's top-left
    # `offset` centers it on the pointer
    card = ft.Container(
        # In a Card because drag preview is drawn outside the page's styling
        content=ft.Card(content=ft.Container(content=ft.Text(label), padding=10)),
        offset=ft.Offset(-0.5, -0.5),
    )
    preview = ft.Container(content=card, padding=ft.padding.Padding(left=0, top=0, right=0, bottom=0))

    def pressed(e: ft.DragDownEvent) -> None:
        preview.padding = ft.padding.Padding(left=e.local_position.x, top=e.local_position.y, right=0, bottom=0)
        if is_on_page(preview):
            preview.update()

    drag = ft.Draggable(
        group=group,
        data=item_id,
        # On touch, only a sideways movement starts a drag
        affinity=ft.Axis.HORIZONTAL if narrow else None,
        content=content,
        content_feedback=preview,
        content_when_dragging=ft.Container(content=ft.Text(label, italic=True), padding=8, opacity=0.4),
    )

    return ft.GestureDetector(content=drag, on_horizontal_drag_down=pressed)


def drop_target(
    content: ft.Control,
    group: str,
    on_drop,
    describes: tuple,
    highlight: ft.Container | None = None,
) -> ft.DragTarget:
    """Make `content` accept dropped `group` items, calling on_drop(item_id)
    """
    lit = highlight if highlight is not None else content
    resting = lit.bgcolor

    def paint(color) -> None:
        lit.bgcolor = color
        if is_on_page(lit):
            lit.update()  # just this control: re-rendering mid-drag would drop the drag

    def will_accept(e) -> None:
        if getattr(e, "accept", True):
            paint(DROP_HIGHLIGHT)

    def accept(e) -> None:
        paint(resting)
        src = getattr(e, "src", None)
        # Check again here so handler can never be handed the wrong item
        if src is not None and getattr(src, "group", None) == group:
            on_drop(src.data)

    return ft.DragTarget(
        group=group,
        data=describes,
        content=content,
        on_will_accept=will_accept,
        on_leave=lambda _: paint(resting),
        on_accept=accept,
    )


# -- phone edge panel ---------------------------------------------------------


def edge_width(page) -> float:
    width = getattr(page, "width", None)
    return max(EDGE_MIN_WIDTH, EDGE_FRACTION * width) if width else EDGE_MIN_WIDTH


def zone_for_drag(page, pressed_x: float | None) -> float:
    """How wide the edge zone is for a drag that began at `pressed_x` (0 means none)
    """
    width = edge_width(page)
    if pressed_x is not None:
        width = min(width, pressed_x - EDGE_GAP)
    return width if width >= EDGE_SMALLEST else 0


def _walk(control):
    yield control
    for attr in ("content", "controls"):
        child = getattr(control, attr, None)
        for c in child if isinstance(child, (list, tuple)) else ([child] if child is not None else []):
            if isinstance(c, ft.Control):
                yield from _walk(c)


def _panel_row(text: str, icon, indent: int, on_drop, describes: tuple) -> ft.Control:
    row = ft.Container(
        content=ft.Row([ft.Icon(icon=icon, size=16), ft.Text(text, expand=True)]),
        padding=ft.padding.Padding(left=10 + indent, top=10, right=10, bottom=10),
        border_radius=8,
        bgcolor=ft.Colors.TRANSPARENT,
    )
    return drop_target(row, TASK, on_drop, describes)


def with_move_panel(page, state: AppState, content: ft.Control, on_moved) -> ft.Control:
    """Wrap a narrow-layout detail pane so task dragged to the edge opens move panel
    """
    panel: ft.Container  # assigned below (handlers run later)

    def set_open(is_open: bool) -> None:
        panel.visible = is_open
        if is_on_page(panel):
            panel.update()

    def moved_into(project_id: str | None = None, area_id: str | None = None):
        def handle(task_id: str) -> None:
            set_open(False)
            if state.move_task(task_id, project_id=project_id, area_id=area_id):
                on_moved()

        return handle

    rows: list[ft.Control] = []
    for area in state.areas:
        rows.append(_panel_row(area.name, ft.Icons.FOLDER_OUTLINED, 0, moved_into(area_id=area.id), ("area", area.id)))
        for project in state.projects_in_area(area.id, include_archived=show_archived()):
            rows.append(
                _panel_row(
                    project.name, ft.Icons.ASSIGNMENT_OUTLINED, 20, moved_into(project_id=project.id),
                    ("project", project.id),
                )
            )
    for project in state.projects_without_area(include_archived=show_archived()):
        rows.append(
            _panel_row(
                project.name, ft.Icons.ASSIGNMENT_OUTLINED, 0, moved_into(project_id=project.id),
                ("project", project.id),
            )
        )

    screen_width = getattr(page, "width", None)
    # Where the close zone starts
    close_from = round(screen_width * (1 - CLOSE_ZONE_FRACTION)) if screen_width else None
    sheet = ft.Container(
        width=min(PANEL_WIDTH, close_from) if close_from else PANEL_WIDTH,
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
        padding=10,
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Text("Move to…", **bold(), expand=True),
                        ft.IconButton(icon=ft.Icons.CLOSE, tooltip="Close", on_click=lambda _: set_open(False)),
                    ]
                ),
                ft.Column(rows, scroll=ft.ScrollMode.AUTO, expand=True, spacing=2),
            ],
            expand=True,
        ),
    )

    # The whole panel is a target too
    background = drop_target(
        ft.Container(
            content=ft.Row([sheet], vertical_alignment=ft.CrossAxisAlignment.STRETCH),
            bgcolor=ft.Colors.with_opacity(0.4, ft.Colors.SCRIM),
        ),
        TASK,
        lambda _task_id: set_open(False),
        ("panel-background",),
    )
    # Entering it closes the panel mid-drag
    close_zone = ft.Container(
        left=close_from,
        width=None if close_from else 0,
        top=0,
        right=0,
        bottom=0,
        content=ft.DragTarget(
            group=TASK,
            data=("panel-close",),
            content=ft.Container(),
            on_will_accept=lambda e: set_open(False) if getattr(e, "accept", True) else None,
            on_accept=lambda _: None,
        ),
    )
    panel = ft.Container(
        left=0,
        top=0,
        right=0,
        bottom=0,
        visible=False,
        data=("move-panel",),
        content=ft.Stack([ft.Container(left=0, top=0, right=0, bottom=0, content=background), close_zone]),
    )

    edge = ft.Container(
        left=0,
        top=0,
        bottom=0,
        width=edge_width(page),
        visible=False,  # only while a task is being dragged
        content=ft.DragTarget(
            group=TASK,
            data=("edge",),
            content=ft.Container(),
            on_will_accept=lambda e: set_open(True) if getattr(e, "accept", True) else None,
            on_accept=lambda _: None,
        ),
    )

    def show_edge(width: float) -> None:
        edge.width = width or edge.width
        edge.visible = bool(width)
        if is_on_page(edge):
            edge.update()

    pressed_at: dict[str, float] = {}

    def watch(grab: ft.GestureDetector) -> None:
        note = grab.on_horizontal_drag_down

        def pressed(e) -> None:
            note(e)
            pressed_at["x"] = e.global_position.x

        def started(_) -> None:
            set_open(False)
            show_edge(zone_for_drag(page, pressed_at.pop("x", None)))

        def ended(_) -> None:
            show_edge(0)

        grab.on_horizontal_drag_down = pressed
        grab.content.on_drag_start = started
        grab.content.on_drag_complete = ended

    for control in _walk(content):
        if (
            isinstance(control, ft.GestureDetector)
            and isinstance(control.content, ft.Draggable)
            and control.content.group == TASK
        ):
            watch(control)

    return ft.Stack(
        [ft.Container(left=0, top=0, right=0, bottom=0, content=content), edge, panel],
        expand=True,
    )


def catch_all_drops(content: ft.Control) -> ft.Control:
    """Make all of `content` a place a task can be dropped, doing nothing
    """
    return ft.DragTarget(group=TASK, data=("anywhere",), content=content, on_accept=lambda _: None)
