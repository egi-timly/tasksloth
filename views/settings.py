"""Settings dialog
"""

import asyncio

import flet as ft

import crashlog
import gauth
import prefs
import today
from version import VERSION
from models import ProjectStatus, RepeatMode
from layout import is_narrow
from views.common import bold, dialog_width, is_on_page

# "system" by default
THEME_KEY = "theme"
THEMES = {
    "system": ft.ThemeMode.SYSTEM,
    "light": ft.ThemeMode.LIGHT,
    "dark": ft.ThemeMode.DARK,
}


SEGMENT_TEXT_SIZE = 12


# Whether Today also lists tasks from projects on hold/archived
TODAY_ON_HOLD_KEY = "today_includes_on_hold"
TODAY_ARCHIVED_KEY = "today_includes_archived"


def today_project_statuses() -> frozenset:
    """Whose tasks Today lists: Active projects', plus whichever the switches add."""
    statuses = {ProjectStatus.active}
    if prefs.get(TODAY_ON_HOLD_KEY) is True:
        statuses.add(ProjectStatus.on_hold)
    if prefs.get(TODAY_ARCHIVED_KEY) is True:
        statuses.add(ProjectStatus.archived)
    return frozenset(statuses)


# Whether archived projects are listed (dimmed)
SHOW_ARCHIVED_KEY = "show_archived"


def show_archived() -> bool:
    return prefs.get(SHOW_ARCHIVED_KEY) is True


def set_show_archived(show: bool) -> None:
    prefs.put(SHOW_ARCHIVED_KEY, show)


# --- Today ---------------------------------------------------------------------------
LOOKAHEAD_KEY = "today_lookahead_days"
LOOKAHEAD_CHOICES = [3, 7, 14]
PROJECT_TASKS_KEY = "today_project_tasks"
PROJECT_TASKS_CHOICES = [0, 3, 5, 10]  # 0: off
SUGGESTIONS_KEY = "today_suggestions"
HIDDEN_SECTIONS_KEY = "today_hidden_sections"


def _choice(key: str, choices: list, default):
    value = prefs.get(key)
    return value if value in choices else default


def today_options() -> today.Options:
    """Today page layout on this device (today.Options)
    """
    hidden = prefs.get(HIDDEN_SECTIONS_KEY) or []
    return today.Options(
        soon_days=_choice(LOOKAHEAD_KEY, LOOKAHEAD_CHOICES, today.SOON_DAYS),
        project_tasks=_choice(PROJECT_TASKS_KEY, PROJECT_TASKS_CHOICES, today.PROJECT_TASKS),
        suggestions=prefs.get(SUGGESTIONS_KEY) is not False,
        hidden=frozenset(key for key in hidden if key in today.HIDEABLE),
    )


# --- Tasks ---------------------------------------------------------------------------
REPEAT_MODE_KEY = "default_repeat_mode"
WEEK_STARTS_SUNDAY_KEY = "week_starts_sunday"


def default_repeat_mode() -> RepeatMode:
    """Default repeating task mode
    """
    return RepeatMode.skip_missed if prefs.get(REPEAT_MODE_KEY) == RepeatMode.skip_missed.value else RepeatMode.until_done


def week_days() -> list[int]:
    """Monday or Sunday first
    """
    return [6, 0, 1, 2, 3, 4, 5] if prefs.get(WEEK_STARTS_SUNDAY_KEY) is True else list(range(7))


# --- Sync ----------------------------------------------------------------------------
AUTO_SYNC_KEY = "auto_sync"


def auto_sync() -> bool:
    """Whether autosync is enabled
    """
    return prefs.get(AUTO_SYNC_KEY) is not False


def saved_theme() -> str:
    choice = prefs.get(THEME_KEY)
    return choice if choice in THEMES else "system"


def apply_saved_theme(page) -> None:
    """Page theme from this device's preference, call at startup
    """
    page.theme_mode = THEMES[saved_theme()]


def set_theme(page, choice: str) -> None:
    prefs.put(THEME_KEY, choice)
    apply_saved_theme(page)
    page.update()


def _update_if_shown(control: ft.Control) -> None:
    if is_on_page(control):
        control.update()


SECTIONS = [("appearance", "Appearance"), ("today", "Today"), ("tasks", "Tasks"), ("sync", "Sync"), ("about", "About")]


def open_settings(page, on_changed=None, on_sync_changed=None) -> ft.AlertDialog:
    """`on_changed()` re-renders the app
    `on_sync_changed()` hears that Drive connection status and autosync toggle
    """

    def heading(key: str, title: str) -> ft.Control:
        # Scroll key is what tabs jump to
        return ft.Container(
            ft.Text(title, size=13, **bold(), color=ft.Colors.PRIMARY),
            key=ft.ScrollKey(key),
            padding=ft.Padding.only(top=12),
        )

    def note(text: str) -> ft.Text:
        return ft.Text(text, size=12, color=ft.Colors.ON_SURFACE_VARIANT)

    def changed() -> None:
        if on_changed:
            on_changed()  # Today may be on screen

    def label(text: str) -> ft.Text:
        return ft.Text(text, size=SEGMENT_TEXT_SIZE, no_wrap=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)

    def icon(name):
        # Phones get labels only due to width constraints
        return None if is_narrow(page) else name

    width = dialog_width(page)

    def choice(options: list[tuple[str, str]], selected: str, on_pick, icons: dict | None = None) -> ft.SegmentedButton:
        return ft.SegmentedButton(
            segments=[
                ft.Segment(value=value, icon=icon((icons or {}).get(value)), label=label(text)) for value, text in options
            ],
            width=width,
            style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=6), icon_size=16),
            selected=[selected],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            on_change=lambda e: on_pick(e.control.selected[0]),
        )

    def switch(text: str, value: bool, on_set) -> ft.Switch:
        return ft.Switch(label=text, value=value, on_change=lambda e: on_set(bool(e.control.value)))

    def stored(key: str, rerender: bool = True):
        """Store the value and re-render
        """

        def store(value) -> None:
            prefs.put(key, value)
            if rerender:
                changed()

        return store

    # --- Appearance ----------------------------------------------------------------
    theme = choice(
        [("system", "System"), ("light", "Light"), ("dark", "Dark")],
        saved_theme(),
        lambda value: set_theme(page, value),
        icons={"system": ft.Icons.BRIGHTNESS_AUTO, "light": ft.Icons.LIGHT_MODE, "dark": ft.Icons.DARK_MODE},
    )

    # --- Today ----------------------------------------------------------------------
    opts = today_options()
    lookahead = choice(
        [(str(n), f"{n} days") for n in LOOKAHEAD_CHOICES], str(opts.soon_days),
        lambda value: stored(LOOKAHEAD_KEY)(int(value)),
    )
    project_tasks = choice(
        [(str(n), "Off" if n == 0 else str(n)) for n in PROJECT_TASKS_CHOICES], str(opts.project_tasks),
        lambda value: stored(PROJECT_TASKS_KEY)(int(value)),
    )
    suggestions = switch("Suggest tasks in Do next", opts.suggestions, stored(SUGGESTIONS_KEY))

    def show_section(key: str):
        def set_shown(shown: bool) -> None:
            hidden = set(prefs.get(HIDDEN_SECTIONS_KEY) or [])
            hidden = hidden - {key} if shown else hidden | {key}
            prefs.put(HIDDEN_SECTIONS_KEY, sorted(hidden))
            changed()

        return set_shown

    section_switches = [
        switch(title, key not in opts.hidden, show_section(key)) for key, title in today.HIDEABLE.items()
    ]
    on_hold = switch("Include projects on hold", prefs.get(TODAY_ON_HOLD_KEY) is True, stored(TODAY_ON_HOLD_KEY))
    archived = switch("Include archived projects", prefs.get(TODAY_ARCHIVED_KEY) is True, stored(TODAY_ARCHIVED_KEY))

    # --- Tasks ----------------------------------------------------------------------
    repeat_mode = choice(
        [(RepeatMode.until_done.value, "Wait until done"), (RepeatMode.skip_missed.value, "Skip if missed")],
        default_repeat_mode().value,
        stored(REPEAT_MODE_KEY, rerender=False),
    )
    week_start = choice(
        [("monday", "Monday"), ("sunday", "Sunday")],
        "sunday" if prefs.get(WEEK_STARTS_SUNDAY_KEY) is True else "monday",
        lambda value: prefs.put(WEEK_STARTS_SUNDAY_KEY, value == "sunday"),
    )

    # --- Sync -----------------------------------------------------------------------
    drive_status = ft.Text(size=12)
    drive_button = ft.OutlinedButton()

    def show_drive() -> None:
        if gauth.is_connected():
            drive_status.value = "Connected to Google Drive."
            drive_button.content, drive_button.on_click = "Disconnect", disconnect
        else:
            drive_status.value = "Not connected. Tasks stay on this device."
            drive_button.content, drive_button.on_click = "Connect Google Drive", connect
        drive_button.disabled = False

    async def connect(_) -> None:
        drive_status.value = "Finish signing in in your browser, then come back here."
        drive_button.disabled = True
        page.update()
        loop = asyncio.get_running_loop()

        def open_url(url: str) -> None:
            # sign_in runs on a worker thread (waits on the browser)
            # opening URL is a Flet call, which belongs on the event loop
            launch = ft.UrlLauncher().launch_url(url, mode=ft.LaunchMode.EXTERNAL_APPLICATION)
            asyncio.run_coroutine_threadsafe(launch, loop).result()

        try:
            await asyncio.to_thread(gauth.sign_in, open_url)
        except Exception as exc:
            show_drive()
            drive_status.value = f"Couldn't connect: {exc}"
        else:
            show_drive()
            if on_sync_changed:
                on_sync_changed()
        page.update()

    def disconnect(_) -> None:
        gauth.disconnect()
        show_drive()
        if on_sync_changed:
            on_sync_changed()
        page.update()

    show_drive()

    def set_auto_sync(on: bool) -> None:
        prefs.put(AUTO_SYNC_KEY, on)
        if on_sync_changed:
            on_sync_changed()

    automatic = switch("Sync automatically", auto_sync(), set_auto_sync)

    # --- About ----------------------------------------------------------------------
    log_status = note("If something goes wrong, the details are kept in a log on this device.")

    async def copy_log(_) -> None:
        text = crashlog.recent()
        if not text:
            log_status.value = "The log is empty."
        else:
            await ft.Clipboard().set(text)
            log_status.value = "Log copied to clipboard."
        _update_if_shown(log_status)

    copy_button = ft.OutlinedButton(content="Copy log", icon=ft.Icons.CONTENT_COPY, on_click=copy_log)

    # --- page layout and tabs ----------------------------------
    body = ft.Column(
        [
            heading("appearance", "Appearance"),
            theme,
            heading("today", "Today"),
            note("Look ahead"),
            lookahead,
            note("From your projects"),
            project_tasks,
            suggestions,
            note("Sections"),
            *section_switches,
            note("Projects"),
            on_hold,
            archived,
            heading("tasks", "Tasks"),
            note("New repeating tasks"),
            repeat_mode,
            note("Week starts on"),
            week_start,
            heading("sync", "Sync"),
            drive_status,
            drive_button,
            automatic,
            heading("about", "About"),
            ft.Text(f"Tasksloth {VERSION}", size=14),
            # Credits
            note("App icon from Noto Emoji, by Google. \nTypeface: Figtree, by Erik Kennedy."),
            log_status,
            copy_button,
        ],
        spacing=8,
        scroll=ft.ScrollMode.AUTO,
        height=min(520, max(280, (page.height or 700) * 0.6)),
    )

    def jump(key: str):
        async def go(_):
            await body.scroll_to(scroll_key=key, duration=300)

        return go

    tabs = ft.Row(
        [ft.TextButton(content=title, on_click=jump(key), data=f"tab:{key}") for key, title in SECTIONS],
        spacing=0,
        scroll=ft.ScrollMode.AUTO,
    )
    dialog = ft.AlertDialog(
        title=ft.Text("Settings"),
        content=ft.Container(width=width, content=ft.Column([tabs, ft.Divider(height=1), body], tight=True, spacing=4)),
        actions=[ft.TextButton(content="Done", on_click=lambda _: page.pop_dialog())],
    )
    page.show_dialog(dialog)
    return dialog
