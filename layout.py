"""Handling wide/narrow layouts and sidebar width
"""

import flet as ft

import prefs

# 280px sidebar + detail pane needs roughly this much width to be usable
NARROW_MAX_WIDTH = 700

SIDEBAR_DEFAULT_WIDTH = 280
HANDLE_WIDTH = 6  # draggable divider between sidebar and detail pane

# The sidebar width is a per-device preference, not data (see prefs.py).


def is_narrow(page: ft.Page) -> bool:
    # first render has to guess because page.width is None initially
    # always guess wide, it will be fixed on resize anyway
    if page is None or page.width is None:
        return False
    return page.width <= NARROW_MAX_WIDTH


def clamp_sidebar_width(width: float, page_width: float | None = None) -> int:
    """Limits that stop the layout from breaking
    """
    upper = max(0, page_width - HANDLE_WIDTH) if page_width else width
    return int(max(0, min(width, upper)))


def load_sidebar_width() -> int:
    try:
        return clamp_sidebar_width(float(prefs.get("sidebar_width", SIDEBAR_DEFAULT_WIDTH)))
    except (ValueError, TypeError):
        return SIDEBAR_DEFAULT_WIDTH  # hand-edited or corrupt value


def save_sidebar_width(width: float) -> None:
    prefs.put("sidebar_width", int(width))
