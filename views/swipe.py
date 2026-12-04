"""Swiping sideways between the sidebar and detail pane on phone
"""

import flet as ft

# A swipe counts if it travels this far, or is flicked this fast
SWIPE_DISTANCE = 80  # logical pixels
SWIPE_SPEED = 500  # logical pixels per second


def is_swipe(start_x: float, end_x: float, velocity_x: float | None, rightward: bool) -> bool:
    """Far enough or fast enough that way, unless flicked back the other way at the end
    """
    travelled = end_x - start_x if rightward else start_x - end_x
    speed = (velocity_x or 0) if rightward else -(velocity_x or 0)
    if speed <= -SWIPE_SPEED:
        return False
    return travelled >= SWIPE_DISTANCE or speed >= SWIPE_SPEED


def swipeable(content: ft.Control, on_swipe_right=None, on_swipe_left=None) -> ft.Control:
    """Wrap a pane where sideways swipe calls corresponding handler
    """
    started: dict[str, float] = {}

    def start(e: ft.DragStartEvent) -> None:
        started["x"] = e.global_position.x

    def end(e: ft.DragEndEvent) -> None:
        start_x = started.pop("x", None)
        if start_x is None:
            return
        velocity = e.primary_velocity if e.primary_velocity is not None else e.velocity.x
        if on_swipe_right and is_swipe(start_x, e.global_position.x, velocity, rightward=True):
            on_swipe_right()
        elif on_swipe_left and is_swipe(start_x, e.global_position.x, velocity, rightward=False):
            on_swipe_left()

    return ft.GestureDetector(
        content=content,
        expand=True,
        on_horizontal_drag_start=start,
        on_horizontal_drag_end=end,
        on_horizontal_drag_cancel=lambda _: started.clear(),
    )
