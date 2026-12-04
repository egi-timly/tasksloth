"""The editor dialog used both to create and edit
"""

import calendar
from datetime import date, datetime, timedelta

import flet as ft

from models import Area, Priority, ProgressMode, Project, ProjectStatus, RepeatMode, RepeatUnit, Task, TaskStatus
from recurrence import WEEKDAY_NAMES, first_on, format_weekdays, parse_weekdays, short_date
from state import AppState
from views.settings import default_repeat_mode, week_days
from views.common import PROJECT_STATUS_LABELS, SELECTED_BG, bold, dialog_width, is_on_page

DANGER = "#e5484d"

_STATUS_LABELS = {
    TaskStatus.todo: "To do",
    TaskStatus.in_progress: "In progress",
    TaskStatus.background: "Background",
    TaskStatus.done: "Done",
}

# Area/project color dots
COLORS = [
    ("#4F8EF7", "Blue"), ("#14B8A6", "Teal"), ("#22C55E", "Green"), ("#84CC16", "Lime"), ("#EAB308", "Yellow"),
    ("#F97316", "Orange"), ("#EF4444", "Red"), ("#EC4899", "Pink"), ("#A855F7", "Purple"), ("#64748B", "Slate"),
]


class _ColorPicker:
    """Row of colour swatches
    """

    def __init__(self, value: str | None):
        self.value = value or COLORS[0][0]
        self._swatches = [
            ft.Container(
                width=26,
                height=26,
                border_radius=13,
                bgcolor=color,
                tooltip=name,
                data=color,
                on_click=lambda _, color=color: self._pick(color),
            )
            for color, name in COLORS
        ]
        self.control = ft.Column(
            [ft.Text("Colour", size=12, color=ft.Colors.ON_SURFACE_VARIANT), ft.Row(self._swatches, wrap=True, spacing=8, run_spacing=8)],
            spacing=4,
            tight=True,
        )
        self._show()

    def _pick(self, color: str) -> None:
        self.value = color
        self._show()
        _update_if_shown(self.control)

    def _show(self) -> None:
        for swatch in self._swatches:
            chosen = swatch.data.lower() == self.value.lower()
            swatch.border = ft.Border.all(3, ft.Colors.ON_SURFACE) if chosen else None


def _update_if_shown(control: ft.Control) -> None:
    """Push a change to a control if on a page
    """
    if is_on_page(control):
        control.update()


def _priority_field(value: Priority, width: int) -> ft.Dropdown:
    return ft.Dropdown(
        label="Priority",
        value=value.value,
        options=[ft.dropdown.Option(key=p.value, text=p.value.title()) for p in Priority],
        width=width,
    )


def picked_date(picked, tz=None) -> date:
    """Convert date picker value to day accounting for timezones in and out
    """
    if isinstance(picked, datetime):
        if picked.tzinfo is not None:
            picked = picked.astimezone(tz)
        return picked.date()
    return picked


def open_calendar(page, value: date | None, on_pick, help_text: str | None = None) -> ft.DatePicker:
    """Flutter date picker
    """

    def changed(e) -> None:
        if e.control.value is not None:
            on_pick(picked_date(e.control.value))

    picker = ft.DatePicker(
        value=value or date.today(),
        current_date=date.today(),
        first_date=date(2000, 1, 1),
        last_date=date(2100, 12, 31),
        help_text=help_text,
        on_change=changed,
    )
    page.show_dialog(picker)
    return picker


class _DueDate:
    """Due date button and calendar opening

    `on_picked(date | None)` hears a date chosen here
    `set()` is for the repeat section
    """

    def __init__(self, page, value: date | None, width: int):
        self.value = value
        self.on_picked = None
        self.button = ft.OutlinedButton(
            icon=ft.Icons.CALENDAR_MONTH_OUTLINED,
            expand=True,
            on_click=lambda _: open_calendar(page, self.value, self._picked),
        )
        self.clear = ft.IconButton(icon=ft.Icons.CLOSE, tooltip="No due date", on_click=lambda _: self._picked(None))
        self.control = ft.Row([self.button, self.clear], width=width, spacing=4)
        self._show()

    def _picked(self, value: date | None) -> None:
        self.set(value)
        if self.on_picked is not None:
            self.on_picked(value)

    def set(self, value: date | None) -> None:
        self.value = value
        self._show()
        _update_if_shown(self.control)

    def _show(self) -> None:
        self.button.content = f"Due {short_date(self.value)} {self.value.year}" if self.value else "Add due date"
        self.clear.visible = self.value is not None


def _read_int(field: ft.TextField, low: int, high: int | None, message: str) -> int | None:
    """Parse a whole number in [low, high] from `field`
    """
    try:
        value = int((field.value or "").strip())
    except ValueError:
        value = None
    if value is None or value < low or (high is not None and value > high):
        field.error_text = message
        return None
    field.error_text = None
    return value


class _ProgressSection:
    """Progress bar settings
    """

    def __init__(self, task: Task | None, width: int, on_layout_change):
        self._task = task
        self._on_layout_change = on_layout_change
        self.enable = ft.Checkbox(
            label="Enable progress bar",
            value=bool(task and task.progress_enabled),
            on_change=lambda _: self._relayout(),
        )
        mode = task.progress_mode if task else ProgressMode.percent
        self.mode = ft.SegmentedButton(
            segments=[
                ft.Segment(
                    value=ProgressMode.percent.value,
                    label="Percentage",
                    tooltip="Type new completion percentages as you go.",
                ),
                ft.Segment(
                    value=ProgressMode.items.value,
                    label="Increment",
                    tooltip="Set a number of items. Pressing + on the task ticks off one.",
                ),
            ],
            selected=[mode.value],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            width=width,
            on_change=lambda _: self._relayout(),
        )
        number = dict(keyboard_type=ft.KeyboardType.NUMBER, width=width)
        self.percent = ft.TextField(label="Progress (%)", value=str(task.progress_percent if task else 0), **number)
        self.total = ft.TextField(
            label="Number of items",
            hint_text="e.g. chapters, rooms, steps",
            value=str(task.progress_total) if task and task.progress_total else "",
            **number,
        )
        self.done = ft.TextField(label="Items done", value=str(task.progress_done if task else 0), **number)
        self.options = ft.Column([self.mode, self.percent, self.total, self.done], tight=True, spacing=12)
        self.controls = [self.enable, self.options]
        self._relayout(notify=False)

    def _selected_mode(self) -> ProgressMode:
        return ProgressMode(self.mode.selected[0])

    def _relayout(self, notify: bool = True) -> None:
        self.options.visible = bool(self.enable.value)
        items = self._selected_mode() == ProgressMode.items
        self.percent.visible = not items
        for control in (self.total, self.done):
            control.visible = items
        if notify:
            self._on_layout_change()

    def read(self) -> tuple[bool, dict]:
        """(ok, the task's progress_* fields). Flags bad numbers when not ok
        """
        if not self.enable.value:
            return True, {"progress_enabled": False}
        mode = self._selected_mode()
        values: dict = {"progress_enabled": True, "progress_mode": mode}
        if mode == ProgressMode.percent:
            percent = _read_int(self.percent, 0, 100, "Integer from 0 to 100")
            values["progress_percent"] = percent
            return percent is not None, values
        total = _read_int(self.total, 1, None, "At least 1")
        done = _read_int(self.done, 0, total, f"From 0 to {total}" if total else "Integer number")
        values.update(progress_total=total, progress_done=done)
        return total is not None and done is not None, values


_UNIT_LABELS = {RepeatUnit.day: "Days", RepeatUnit.week: "Weeks", RepeatUnit.month: "Months", RepeatUnit.year: "Years"}

_MODE_TOOLTIPS = {
    RepeatMode.until_done: "If missed, stays overdue until done.",
    RepeatMode.skip_missed: "If the day passes without it being done, moves on to the next date.",
}
_DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _ordinal(n: int) -> str:
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


class _RepeatSection:
    """Repeat settings, shown when "Repeat" is ticked
    """

    def __init__(self, task: Task | None, width: int, on_layout_change, page, due: _DueDate):
        self._on_layout_change = on_layout_change
        self._due = due
        due.on_picked = self._due_picked
        # Day of the month (and month, yearly) picked here, if any
        self._picked: tuple[int, int | None] | None = None
        # Day the schedule is on now (covers edge cases such as February)
        self._day = task.repeat_anchor.day if task and task.repeat_anchor else None
        repeating = bool(task and task.repeat_unit != RepeatUnit.none)
        self.enable = ft.Checkbox(label="Repeat", value=repeating, on_change=lambda _: self._relayout())
        self.every = ft.TextField(
            label="Every",
            value=str(task.repeat_every if repeating else 1),
            keyboard_type=ft.KeyboardType.NUMBER,
            width=90,
        )
        self.unit = ft.Dropdown(
            value=(task.repeat_unit if repeating else RepeatUnit.week).value,
            options=[ft.dropdown.Option(key=unit.value, text=text) for unit, text in _UNIT_LABELS.items()],
            width=width - 90 - 12,
            on_select=lambda _: self._relayout(),
        )
        self.weekdays = ft.SegmentedButton(
            # Choosing none means the due date's own weekday (plain weekly)
            segments=[
                ft.Segment(value=str(d), label=ft.Text(name[0], size=12), tooltip=_DAY_NAMES[d])
                for d, name in ((d, WEEKDAY_NAMES[d]) for d in week_days())
            ],
            selected=[str(d) for d in parse_weekdays(task.repeat_weekdays)] if repeating else [],
            allow_empty_selection=True,
            allow_multiple_selection=True,
            show_selected_icon=False,
            width=width,
            style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=0)),
            on_change=lambda _: self._weekdays_picked(),
        )
        mode = task.repeat_mode if repeating else default_repeat_mode()
        self.mode = ft.SegmentedButton(
            segments=[
                ft.Segment(value=RepeatMode.until_done.value, label="Wait until done", tooltip=_MODE_TOOLTIPS[RepeatMode.until_done]),
                ft.Segment(value=RepeatMode.skip_missed.value, label="Skip if missed", tooltip=_MODE_TOOLTIPS[RepeatMode.skip_missed]),
            ],
            selected=[mode.value],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            width=width,
        )
        # Monthly
        cell = width // 7
        self._day_cells = [
            ft.Container(
                content=ft.Text(str(day), size=12),
                width=cell,
                height=32,
                alignment=ft.Alignment.CENTER,
                border_radius=16,
                tooltip=f"On the {_ordinal(day)}" + (" (the last day, in shorter months)" if day > 28 else ""),
                on_click=lambda _, day=day: self._pick(day),
                data=day,
            )
            for day in range(1, 32)
        ]
        self.month_days = ft.Column(
            [ft.Row(self._day_cells[row : row + 7], spacing=0) for row in range(0, 31, 7)], spacing=2, tight=True
        )
        # Yearly
        self.year_day = ft.OutlinedButton(
            icon=ft.Icons.EVENT_REPEAT,
            on_click=lambda _: open_calendar(
                page, self._due.value, lambda picked: self._pick(picked.day, picked.month), help_text="Repeats every year on"
            ),
        )
        self.options = ft.Column(
            [ft.Row([self.every, self.unit], spacing=12), self.weekdays, self.month_days, self.year_day, self.mode],
            tight=True,
            spacing=12,
        )
        self.controls = [self.enable, self.options]
        self._relayout(notify=False)

    def _weekdays_picked(self) -> None:
        days = sorted(int(d) for d in self.weekdays.selected)
        if days:
            today = date.today()
            ahead = min((d - today.weekday()) % 7 for d in days)
            self._due.set(today + timedelta(days=ahead))
            self._picked = None
        self._relayout()

    def _pick(self, day: int, month: int | None = None) -> None:
        """Due date moves to the first date picked day falls on
        """
        self._picked = (day, month)
        self._day = day
        unit = RepeatUnit(self.unit.value)
        first, _ = first_on(unit, self._every_or_one(), day, date.today(), month)
        self._due.set(first)
        self._relayout()

    def _due_picked(self, value: date | None) -> None:
        """Due date changed by hand, schedule follows it from there
        """
        self._picked = None
        self._day = value.day if value else None
        self._relayout()

    def _every_or_one(self) -> int:
        try:
            return max(1, int((self.every.value or "").strip()))
        except ValueError:
            return 1

    def _relayout(self, notify: bool = True) -> None:
        self.options.visible = bool(self.enable.value)
        unit = self.unit.value
        self.weekdays.visible = unit == RepeatUnit.week.value
        self.month_days.visible = unit == RepeatUnit.month.value
        self.year_day.visible = unit == RepeatUnit.year.value
        day = self._day or (self._due.value.day if self._due.value else None)
        for cell in self._day_cells:
            chosen = cell.data == day
            cell.bgcolor = ft.Colors.PRIMARY if chosen else None
            cell.content.color = ft.Colors.ON_PRIMARY if chosen else None
        due = self._due.value
        self.year_day.content = f"On {due.day} {calendar.month_abbr[due.month]}" if due else "Pick a day"
        if notify:
            self._on_layout_change()

    def read(self) -> tuple[bool, dict]:
        """(ok, the task's repeat_* fields)
        """
        if not self.enable.value:
            return True, {"repeat_unit": RepeatUnit.none}
        every = _read_int(self.every, 1, None, "At least 1")
        unit = RepeatUnit(self.unit.value)
        values = {
            "repeat_unit": unit,
            "repeat_every": every,
            "repeat_weekdays": format_weekdays(int(d) for d in self.weekdays.selected) if unit == RepeatUnit.week else "",
            "repeat_mode": RepeatMode(self.mode.selected[0]),
        }
        picked_for = RepeatUnit.year if self._picked and self._picked[1] else RepeatUnit.month
        if self._picked and every is not None and unit == picked_for:
            # Count from a date with exactly the picked day
            day, month = self._picked
            values["repeat_anchor"] = first_on(unit, every, day, date.today(), month)[1]
        return every is not None, values


def open_percent_dialog(page, state: AppState, task: Task, on_saved) -> ft.AlertDialog:
    """Type a new percentage for a percent-mode task
    """
    width = dialog_width(page)
    field = ft.TextField(
        label="Progress (%)",
        value=str(task.progress_percent),
        keyboard_type=ft.KeyboardType.NUMBER,
        autofocus=True,
        width=width,
    )

    def save(_):
        percent = _read_int(field, 0, 100, "Integer number from 0 to 100")
        if percent is None:
            _update_if_shown(dialog)
            return
        page.pop_dialog()
        state.set_task_percent(task.id, percent)
        on_saved()

    field.on_submit = save
    dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text(task.title),
        content=ft.Container(width=width, content=field),
        actions=[
            ft.TextButton(content="Cancel", on_click=lambda _: page.pop_dialog()),
            ft.FilledButton(content="Save", on_click=save),
        ],
    )
    page.show_dialog(dialog)
    return dialog


def _require(field: ft.TextField, message: str) -> str | None:
    text = (field.value or "").strip()
    field.error_text = None if text else message
    return text or None


def _show(page, title: str, fields: list[ft.Control], on_save, on_delete, width: int) -> ft.AlertDialog:
    actions: list[ft.Control] = []
    if on_delete is not None:
        actions.append(
            ft.TextButton(
                content=ft.Text("Delete", color=DANGER),
                icon=ft.Icons.DELETE_OUTLINE,
                icon_color=DANGER,
                on_click=on_delete,
            )
        )
    actions += [
        ft.TextButton(content="Cancel", on_click=lambda _: page.pop_dialog()),
        ft.FilledButton(content="Save", on_click=on_save),
    ]
    dialog = ft.AlertDialog(
        # Modal so a stray tap outside doesn't lose typed text
        modal=True,
        title=ft.Text(title),
        content=ft.Container(width=width, content=ft.Column(fields, tight=True, spacing=12)),
        actions=actions,
        # Scrollable to stay reachable when phone keyboard is up
        scrollable=True,
    )
    page.show_dialog(dialog)
    return dialog


# -- tasks ----------------------------------------------------------------------


def open_task_editor(
    page,
    state: AppState,
    on_saved,
    task: Task | None = None,
    project_id: str | None = None,
    area_id: str | None = None,
) -> ft.AlertDialog:
    """Edit `task`, or create a new one in project_id / area_id
    """
    editing = task is not None
    if not editing and bool(project_id) == bool(area_id):
        raise ValueError("A new task is created inside exactly one project or area")
    width = dialog_width(page)

    title = ft.TextField(label="Title", value=task.title if editing else "", autofocus=True, width=width)
    priority = _priority_field(task.priority if editing else Priority.none, width)
    due = _DueDate(page, task.due_date if editing else None, width)
    notes = ft.TextField(
        label="Notes", value=(task.notes or "") if editing else "", multiline=True, min_lines=2, max_lines=6, width=width
    )
    fields: list[ft.Control] = [title, priority, due.control]
    file_in = None
    if editing and task.draft:
        # Convert a draft into a full task by providing a location
        file_in = _FileIn(page, state, width, on_layout_change=lambda: _update_if_shown(dialog))
        fields.insert(1, file_in.control)
    status = None
    if editing:
        # Only when editing: brand-new tasks are "to do" 
        # Currently the one place "in progress" can be set by hand
        status = ft.Dropdown(
            label="Status",
            value=task.status.value,
            options=[ft.dropdown.Option(key=s.value, text=_STATUS_LABELS[s]) for s in TaskStatus],
            width=width,
        )
        fields.append(status)
    # Revealing or switching repeat/progress options changes layout
    repeat = _RepeatSection(task, width, lambda: _update_if_shown(dialog), page, due)
    fields += repeat.controls
    progress = _ProgressSection(task, width, on_layout_change=lambda: _update_if_shown(dialog))
    fields += progress.controls
    fields.append(notes)

    def save(_):
        name = _require(title, "The task requires a title")
        progress_ok, progress_values = progress.read()
        repeat_ok, repeat_values = repeat.read()
        if not (name and progress_ok and repeat_ok):
            _update_if_shown(dialog)
            return
        values = dict(
            priority=Priority(priority.value),
            due_date=due.value,
            notes=(notes.value or "").strip() or None,
            **progress_values,
            **repeat_values,
        )
        if file_in is not None and file_in.value:
            kind, place_id = file_in.value
            values.update(project_id=place_id if kind == "project" else None, area_id=place_id if kind == "area" else None)
        page.pop_dialog()
        if editing:
            state.update_task(task.id, title=name, status=TaskStatus(status.value), **values)
        else:
            state.add_task(name, project_id=project_id, area_id=area_id, **values)
        on_saved()

    def delete(_):
        page.pop_dialog()
        state.delete_task(task.id)
        on_saved()

    title.on_submit = save
    dialog = _show(page, "Edit task" if editing else "New task", fields, save, delete if editing else None, width)
    return dialog


def open_place_picker(page, state: AppState, on_pick, current=None) -> ft.AlertDialog:
    """Dialog for location (project or area) selection
    """
    width = dialog_width(page)
    selected = current
    # Unfolded to start with: area holding current selection
    unfolded: set[str] = set()
    if current and current[0] == "project":
        holder = next((p.area_id for p in state.projects if p.id == current[1]), None)
        if holder:
            unfolded.add(holder)
    listing = ft.Column(tight=True, spacing=0, scroll=ft.ScrollMode.AUTO)

    def picked(place):
        def select(_):
            nonlocal selected
            selected = place
            fill()
            confirm.disabled = False
            _update_if_shown(picker)

        return select

    def confirmed(_):
        page.pop_dialog()
        on_pick(selected)

    def row(name: str, place, color: str, indent: int = 0, chevron: ft.Control | None = None) -> ft.Control:
        return ft.Container(
            content=ft.Row(
                [
                    chevron or ft.Container(width=28),
                    ft.Container(width=10, height=10, border_radius=5, bgcolor=color),
                    ft.Text(name, expand=True, **bold(place[0] == "area")),
                ],
                spacing=8,
            ),
            padding=ft.Padding.only(left=indent, top=8, right=8, bottom=8),
            border_radius=8,
            bgcolor=SELECTED_BG if place == selected else None,
            ink=True,
            on_click=picked(place),
            data=place,
        )

    def fold_toggle(area_id: str, count: int) -> ft.Control:
        is_open = area_id in unfolded

        def toggle(_):
            unfolded.symmetric_difference_update({area_id})
            fill()
            _update_if_shown(listing)

        # This unfolds rather than selecting the area
        return ft.IconButton(
            icon=ft.Icons.EXPAND_MORE if is_open else ft.Icons.CHEVRON_RIGHT,
            icon_size=18,
            width=28,
            height=28,
            style=ft.ButtonStyle(padding=ft.Padding.all(0)),
            tooltip=("Hide projects" if is_open else f"Show {count} project{'s' if count != 1 else ''}"),
            on_click=toggle,
            data=f"unfold:{area_id}",
        )

    def fill() -> None:
        rows: list[ft.Control] = []
        for area in state.areas:
            projects = state.projects_in_area(area.id)
            chevron = fold_toggle(area.id, len(projects)) if projects else None
            rows.append(row(area.name, ("area", area.id), area.color, chevron=chevron))
            if area.id in unfolded:
                rows += [row(p.name, ("project", p.id), p.color, indent=28) for p in projects]
        loose = state.projects_without_area()
        if loose:
            rows.append(ft.Container(ft.Text("Projects", size=12, color=ft.Colors.ON_SURFACE_VARIANT), padding=ft.Padding.only(left=8, top=12, bottom=4)))
            rows += [row(p.name, ("project", p.id), p.color) for p in loose]
        listing.controls = rows

    confirm = ft.FilledButton(content="File here", on_click=confirmed, disabled=selected is None)
    fill()
    picker = ft.AlertDialog(
        title=ft.Text("File in"),
        content=ft.Container(width=width, content=listing),
        actions=[ft.TextButton(content="Cancel", on_click=lambda _: page.pop_dialog()), confirm],
        scrollable=True,
    )
    page.show_dialog(picker)
    return picker


class _FileIn:
    """Show new location of the draft and open location picker
    """

    def __init__(self, page, state: AppState, width: int, on_layout_change):
        self._state = state
        self._on_layout_change = on_layout_change
        self.value: tuple[str, str] | None = None
        self.button = ft.OutlinedButton(
            icon=ft.Icons.DRIVE_FILE_MOVE_OUTLINED,
            width=width,
            on_click=lambda _: open_place_picker(page, state, self._picked, current=self.value),
        )
        self.control = self.button
        self._show()

    def _picked(self, place) -> None:
        self.value = place
        self._show()
        self._on_layout_change()

    def _show(self) -> None:
        if self.value is None:
            self.button.content = "File in… (not filed yet)"
            return
        kind, place_id = self.value
        if kind == "area":
            self.button.content = f"File in {next(a.name for a in self._state.areas if a.id == place_id)}"
        else:
            project = next(p for p in self._state.projects if p.id == place_id)
            area = next((a.name for a in self._state.areas if a.id == project.area_id), None)
            self.button.content = f"File in {area} › {project.name}" if area else f"File in {project.name}"


def open_draft_dialog(page, state: AppState, on_saved) -> ft.AlertDialog:
    """Draft quick capture
    """
    width = dialog_width(page)
    field = ft.TextField(
        hint_text="What needs doing?", autofocus=True, width=width, capitalization=ft.TextCapitalization.SENTENCES
    )

    def save(_):
        if not (field.value or "").strip():
            return
        page.pop_dialog()
        state.add_draft(field.value)
        on_saved()

    field.on_submit = save
    dialog = ft.AlertDialog(
        title=ft.Text("New draft"),
        content=ft.Container(width=width, content=field),
        actions=[
            ft.TextButton(content="Cancel", on_click=lambda _: page.pop_dialog()),
            ft.FilledButton(content="Save", on_click=save),
        ],
    )
    page.show_dialog(dialog)
    return dialog


# -- projects ---------------------------------------------------------------------


def open_project_editor(
    page,
    state: AppState,
    on_saved,
    project: Project | None = None,
    area_id: str | None = None,
) -> ft.AlertDialog:
    """Edit `project`, or create a new one in area_id (None: no area)
    """
    editing = project is not None
    width = dialog_width(page)

    name = ft.TextField(label="Name", value=project.name if editing else "", autofocus=True, width=width)
    priority = _priority_field(project.priority if editing else Priority.none, width)
    due = _DueDate(page, project.due_date if editing else None, width)
    description = ft.TextField(
        label="Description",
        value=(project.description or "") if editing else "",
        multiline=True,
        min_lines=2,
        max_lines=6,
        width=width,
    )

    fields: list[ft.Control] = [name, priority, due.control]
    status = None
    if editing:
        # New project starts as active by default
        status = ft.Dropdown(
            label="Status",
            value=project.status.value,
            options=[ft.dropdown.Option(key=s.value, text=PROJECT_STATUS_LABELS[s]) for s in ProjectStatus],
            width=width,
        )
        fields.append(status)
    # Pinned (cf today.py)
    on_today = ft.Checkbox(label="Pin project", value=bool(editing and project.on_today))
    color = _ColorPicker(project.color if editing else None)
    fields += [on_today, color.control, description]

    def save(_):
        text = _require(name, "Project requires a name")
        if not text:
            _update_if_shown(dialog)
            return
        values = dict(
            priority=Priority(priority.value),
            due_date=due.value,
            description=(description.value or "").strip() or None,
            on_today=bool(on_today.value),
            color=color.value,
        )
        if status is not None:
            values["status"] = ProjectStatus(status.value)
        page.pop_dialog()
        if editing:
            state.update_project(project.id, name=text, **values)
        else:
            # Open project that was just created
            new_id = state.add_project(text, area_id=area_id, **values)
            if new_id:
                state.select_project(new_id)
        on_saved()

    def delete(_):
        page.pop_dialog()
        # Also deletes contained tasks
        state.delete_project(project.id)
        on_saved()

    name.on_submit = save
    dialog = _show(
        page, "Edit project" if editing else "New project", fields, save,
        delete if editing else None, width,
    )
    return dialog


# -- areas ------------------------------------------------------------------------


def open_area_editor(page, state: AppState, on_saved, area: Area | None = None) -> ft.AlertDialog:
    """Edit `area`, or create a new one (renamed to "Theme" on display)"""
    editing = area is not None
    width = dialog_width(page)
    name = ft.TextField(label="Name", value=area.name if editing else "", autofocus=True, width=width)
    # Pinned (cf today.py)
    on_today = ft.Checkbox(label="Pin theme", value=bool(editing and area.on_today))
    color = _ColorPicker(area.color if editing else None)

    def save(_):
        text = _require(name, "Theme requires a name")
        if not text:
            _update_if_shown(dialog)
            return
        page.pop_dialog()
        if editing:
            state.update_area(area.id, name=text, on_today=bool(on_today.value), color=color.value)
        else:
            new_id = state.add_area(text, color=color.value)  # and open it, as with projects
            if new_id:
                if on_today.value:
                    state.set_on_today("area", new_id, True)
                state.select_area(new_id)
        on_saved()

    def delete(_):
        page.pop_dialog()
        # Also deletes contained projects and tasks
        state.delete_area(area.id)
        on_saved()

    name.on_submit = save
    dialog = _show(page, "Edit theme" if editing else "New theme", [name, on_today, color.control], save, delete if editing else None, width)
    return dialog
