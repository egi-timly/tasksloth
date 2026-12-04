from pathlib import Path

import flet as ft

import crashlog
import sync
from autosync import AutoSync, Status
from db import create_db_and_tables, data_dir
from layout import HANDLE_WIDTH, clamp_sidebar_width, is_narrow, load_sidebar_width, save_sidebar_width
from state import AppState
from views.common import APP_FONT, BOLD_FONT, DIVIDER_COLOR, bold, dialog_open, show_notice
from views.dragdrop import catch_all_drops, with_move_panel
from views.swipe import swipeable
from views.main_view import build_main_view
from views.draft_button import build_draft_button
from views.editor import open_draft_dialog, open_task_editor
from version import VERSION
from views.settings import apply_saved_theme, auto_sync, open_settings
from views.sidebar_view import build_sidebar_view

# assets path
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
LOGO_HEIGHT = 28
# Slide animation for switching between sidebar and open pane (on phone)
PANE_SLIDE = ft.Animation(250, ft.AnimationCurve.EASE_OUT_CUBIC)

SYNC_ICONS = {
    Status.off: ft.Icons.SYNC_DISABLED,
    Status.syncing: ft.Icons.CLOUD_SYNC_OUTLINED,
    Status.synced: ft.Icons.CLOUD_DONE_OUTLINED,
    Status.offline: ft.Icons.CLOUD_OFF_OUTLINED,
    Status.failed: ft.Icons.SYNC_PROBLEM,
    Status.manual: ft.Icons.CLOUD_OUTLINED,
}

# App lifecycle (background, foreground, etc)
_HIDDEN = {ft.AppLifecycleState.INACTIVE, ft.AppLifecycleState.HIDE, ft.AppLifecycleState.PAUSE}
_SHOWN = {ft.AppLifecycleState.RESUME, ft.AppLifecycleState.SHOW}


def sync_tooltip(autosync: AutoSync) -> str:
    status = autosync.status
    if status == Status.off:
        return "Not syncing: connect Google Drive in Settings"
    if status == Status.manual:
        return "Automatic sync is off. Tap to sync now"
    if status == Status.syncing:
        return "Syncing…"
    if status == Status.synced:
        by_hand = "" if auto_sync() else " (automatic sync is off)"
        return f"Synced at {autosync.last_synced:%H:%M}{by_hand}. Tap to sync now"
    if status == Status.offline:
        return "Offline: changes will sync once back online. Tap to try now"
    return f"Sync failed: {autosync.error}. Tap to try again"


def main(page: ft.Page) -> None:
    # Start recording crashlog
    crashlog.setup(data_dir(), VERSION, str(getattr(page, "platform", "") or ""))
    page.title = "Tasksloth"
    page.padding = 0
    page.fonts = {APP_FONT: "fonts/Figtree-Regular.ttf", BOLD_FONT: "fonts/Figtree-Bold.ttf"}
    page.theme = ft.Theme(font_family=APP_FONT)
    page.dark_theme = ft.Theme(font_family=APP_FONT)
    apply_saved_theme(page)

    create_db_and_tables()
    state = AppState()
    sidebar_width = load_sidebar_width()
    # Sidebar resize control (none on phone)
    sidebar_control: ft.Control | None = None
    # Initial pointer drag position
    drag_grab_offset = 0.0
    # Sync status change doesn't redraw whole page
    sync_button: ft.IconButton | None = None

    screen = ft.Column(expand=True, spacing=0)
    # Drop targets for tasks across the whole screen
    phone_screen = catch_all_drops(screen)
    content_layer = ft.Container(left=0, top=0, right=0, bottom=0)
    layers = ft.Stack([content_layer], expand=True)
    # Frames the app area to remain outside of status bar, camera etc
    frame = ft.SafeArea(content=layers, expand=True)

    # Panes
    sidebar_pane = ft.Container(left=0, top=0, right=0, bottom=0, animate_offset=PANE_SLIDE, data="sidebar-pane")
    detail_pane = ft.Container(left=0, top=0, right=0, bottom=0, animate_offset=PANE_SLIDE, data="detail-pane")
    phone_panes = ft.Stack([sidebar_pane, detail_pane], expand=True, clip_behavior=ft.ClipBehavior.HARD_EDGE)

    def style_sync_button() -> None:
        if sync_button is None:
            return
        sync_button.icon = SYNC_ICONS[autosync.status]
        sync_button.tooltip = sync_tooltip(autosync)
        sync_button.icon_color = ft.Colors.ERROR if autosync.status == Status.failed else None

    def show_sync_status() -> None:
        style_sync_button()
        if is_attached(sync_button):
            sync_button.update()

    def sync_pressed(_) -> None:
        if autosync.status == Status.off:
            open_settings(page, render, on_sync_changed=autosync.now)
        else:
            autosync.now(manual=True)

    def top_bar() -> ft.Control:
        nonlocal sync_button
        logo = ft.Image(
            src="icon.png",
            height=LOGO_HEIGHT,
            fit=ft.BoxFit.CONTAIN,
            semantics_label="Tasksloth",
            tooltip="Tasksloth",
            # In case assets fail to bundle
            error_content=ft.Text("Tasksloth", size=20, **bold()),
        )
        sync_button = ft.IconButton(on_click=sync_pressed)
        style_sync_button()
        return ft.Row(
            [
                logo,
                ft.Row(
                    [
                        sync_button,
                        ft.IconButton(
                            icon=ft.Icons.SETTINGS_OUTLINED,
                            tooltip="Settings",
                            on_click=lambda _: open_settings(page, render, on_sync_changed=autosync.now),
                        ),
                    ],
                    spacing=0,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        )

    def go_back(_=None) -> None:
        state.go_back()
        render()

    def go_forward() -> None:
        state.go_forward()
        render()

    def is_attached(control: ft.Control | None) -> bool:
        """Whether `control` is still "attached" i.e part of the live page tree
        """
        node = control
        while node is not None:
            if node is page:
                return True
            node = getattr(node, "parent", None)
        return False

    def apply_sidebar_width() -> None:
        # Update just the sidebar
        if sidebar_control is None:
            return
        sidebar_control.width = sidebar_width
        if is_attached(sidebar_control):
            sidebar_control.update()

    def on_resize_start(e: ft.DragStartEvent) -> None:
        nonlocal drag_grab_offset
        # Distance from the sidebar's edge to where the pointer grabbed
        # Helps keep the cursor on the divider
        drag_grab_offset = e.global_position.x - sidebar_width

    def on_resize_drag(e: ft.DragUpdateEvent) -> None:
        nonlocal sidebar_width
        # Derive width from the pointer's absolute position
        sidebar_width = clamp_sidebar_width(e.global_position.x - drag_grab_offset, page.width)
        apply_sidebar_width()

    def on_resize_end(_=None) -> None:
        save_sidebar_width(sidebar_width)

    def resize_handle() -> ft.Control:
        return ft.GestureDetector(
            mouse_cursor=ft.MouseCursor.RESIZE_LEFT_RIGHT,
            # Throttling drops events, but the work per event is just setting a width
            # so let them all through.
            on_horizontal_drag_start=on_resize_start,
            on_horizontal_drag_update=on_resize_drag,
            on_horizontal_drag_end=on_resize_end,
            # Wider than 1px
            content=ft.Container(width=HANDLE_WIDTH, bgcolor=DIVIDER_COLOR),
        )

    def body(narrow: bool) -> ft.Control:
        nonlocal sidebar_control, sidebar_width
        if narrow:
            sidebar_control = None
            sidebar_pane.content = swipeable(build_sidebar_view(page, state, render, narrow=True), on_swipe_left=go_forward)
            # Detail pane is built even while off screen
            detail_pane.content = swipeable(
                with_move_panel(page, state, build_main_view(page, state, render, narrow=True, on_back=go_back), render),
                on_swipe_right=go_back,
            )
            showing = state.showing_detail
            sidebar_pane.offset = ft.Offset(-1 if showing else 0, 0)
            detail_pane.offset = ft.Offset(0 if showing else 1, 0)
            return phone_panes

        # A width set on a bigger window could softlock width by being offscreen
        sidebar_width = clamp_sidebar_width(sidebar_width, page.width)
        sidebar_control = build_sidebar_view(page, state, render, narrow=False, width=sidebar_width)
        return ft.Row(
            [sidebar_control, resize_handle(), build_main_view(page, state, render, narrow=False)],
            expand=True,
            # Drag handles fills the full height
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        )

    def render() -> None:
        narrow = is_narrow(page)
        render.mode = narrow
        screen.controls = [top_bar(), ft.Divider(height=1), body(narrow)]
        content_layer.content = phone_screen if narrow else screen
        layers.controls = [content_layer, build_draft_button(new_draft, narrow)]
        if not (len(page.controls) == 1 and page.controls[0] is frame):
            page.controls.clear()
            page.add(frame)
        page.update()

    render.mode = None

    def on_resize(_=None) -> None:
        nonlocal sidebar_width
        # Only rebuild when breakpoint is crossed
        narrow = is_narrow(page)
        if narrow != render.mode:
            render()
            return

        # Auto width adjustment when shrinking the window
        if not narrow:
            clamped = clamp_sidebar_width(sidebar_width, page.width)
            if clamped != sidebar_width:
                sidebar_width = clamped
                apply_sidebar_width()

    def new_draft() -> None:
        def saved() -> None:
            render()
            show_notice(page, "Saved to Drafts, at the top of Today")

        open_draft_dialog(page, state, saved)

    def pulled() -> None:
        # Refresh for changes pulled from sync
        state.refresh(saved=False)
        render()

    autosync = AutoSync(
        schedule=page.run_task,
        run_sync=sync.sync,
        is_configured=sync.is_configured,
        automatic=auto_sync,
        on_status=show_sync_status,
        on_pulled=pulled,
        on_manual_failure=lambda message: show_notice(page, f"Sync failed: {message}"),
    )
    state.on_saved = autosync.changed

    def offer_undo(deletion) -> None:

        def undo(_) -> None:
            state.undo_delete(deletion)
            render()

        show_notice(page, f"Deleted {deletion.describe()}", action="Undo", on_action=undo)

    state.on_deleted = offer_undo

    def draft_filed(task_id: str) -> None:
        # Draft dragged to project or area
        task = next((t for t in state.tasks if t.id == task_id), None)
        if task is not None:
            open_task_editor(page, state, render, task=task)

    state.on_filed = draft_filed
    # Notifies autosync when network status changes
    ft.Connectivity(
        on_change=lambda e: autosync.connection_changed(
            any(kind != ft.ConnectivityType.NONE for kind in e.connectivity)
        )
    )

    def on_lifecycle(e) -> None:
        if e.state in _SHOWN:
            autosync.visible(True)
        elif e.state in _HIDDEN:
            autosync.visible(False)

    def on_key(e) -> None:
        """Desktop shortcuts

          N       new task or draft
          D       new draft
          T       go to Today
          Ctrl+S  manual sync
        """
        if dialog_open(page) or e.alt or e.meta:
            return
        key = (e.key or "").upper()
        if e.ctrl:
            if key == "S" and not e.shift:
                sync_pressed(None)
            return
        if e.shift:
            return
        if key == "N":
            if state.selected_kind == "project":
                open_task_editor(page, state, render, project_id=state.selected_id)
            elif state.selected_kind == "area":
                open_task_editor(page, state, render, area_id=state.selected_id)
            else:
                new_draft()
        elif key == "D":
            new_draft()
        elif key == "T":
            state.select_today()
            render()

    page.on_resize = on_resize
    page.on_app_lifecycle_state_change = on_lifecycle
    page.on_keyboard_event = on_key
    render()
    autosync.start()


if __name__ == "__main__":
    ft.run(main, assets_dir=str(ASSETS_DIR))
