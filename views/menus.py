"""Context menus (right-click, press and hold)
"""

import flet as ft

from views.common import is_on_page

MENU_WIDTH = 220
ITEM_HEIGHT = 44
EDGE_MARGIN = 8  # keep the menu this far inside the window


def menu_target(content: ft.Control, on_menu, on_tap=None, expand: bool = False, data=None) -> ft.Control:
    """Make `content` open a menu on right-click/long press
    """
    return ft.GestureDetector(
        on_secondary_tap_up=on_menu,  # on release (only arena winner)
        on_long_press_start=on_menu,
        on_tap=on_tap,
        expand=expand or None,
        data=data,
        content=ft.Container(content=content, bgcolor=ft.Colors.TRANSPARENT, expand=expand or None),
    )


class MenuLayer:
    """Actions are (label, icon, callable) tuples.
    """

    def __init__(self, page):
        self.page = page
        self.offered: list[tuple] = []
        self.items = ft.Column(spacing=0, tight=True)
        self.card = ft.Container(
            left=0,
            top=0,
            width=MENU_WIDTH,
            content=ft.Card(content=ft.Container(content=self.items, padding=ft.Padding.symmetric(vertical=4))),
        )
        # Over everything but the menu
        self.barrier = ft.GestureDetector(
            on_tap_down=lambda _: self.close(),
            on_secondary_tap_down=lambda _: self.close(),
            content=ft.Container(bgcolor=ft.Colors.TRANSPARENT, expand=True),
        )
        self.control = ft.Container(
            left=0,
            top=0,
            right=0,
            bottom=0,
            visible=False,
            data=self,  # Python-side only (so layer_for() finds this again)
            content=ft.Stack(
                [ft.Container(left=0, top=0, right=0, bottom=0, content=self.barrier), self.card],
                expand=True,
            ),
        )

    @property
    def is_open(self) -> bool:
        return bool(self.control.visible)

    def labels(self) -> list[str]:
        return [label for label, _, _ in self.offered] if self.is_open else []

    def _row(self, index: int, label: str, icon) -> ft.Control:
        return ft.Container(
            height=ITEM_HEIGHT,
            padding=ft.Padding.symmetric(horizontal=16),
            ink=True,
            on_click=lambda _: self.choose(index),
            content=ft.Row([ft.Icon(icon=icon, size=18), ft.Text(label)], spacing=12),
        )

    def show(self, actions: list[tuple], position: ft.Offset | None) -> None:
        self.offered = list(actions)
        self.items.controls = [self._row(i, label, icon) for i, (label, icon, _) in enumerate(actions)]
        x, y = (position.x, position.y) if position is not None else (EDGE_MARGIN, EDGE_MARGIN)
        width, height = getattr(self.page, "width", None), getattr(self.page, "height", None)
        if width:
            x = min(x, width - MENU_WIDTH - EDGE_MARGIN)
        if height:
            y = min(y, height - len(actions) * ITEM_HEIGHT - 3 * EDGE_MARGIN)
        self.card.left, self.card.top = max(EDGE_MARGIN, x), max(EDGE_MARGIN, y)
        self.control.visible = True
        self._refresh()

    def close(self) -> None:
        if self.control.visible:
            self.control.visible = False
            self._refresh()

    def choose(self, index: int) -> None:
        """Run the chosen action — after closing, since actions often open a
        dialog or re-render the page."""
        if not (self.is_open and 0 <= index < len(self.offered)):
            return
        action = self.offered[index][2]
        self.close()
        action()

    def _refresh(self) -> None:
        if is_on_page(self.control):
            self.control.update()


def layer_for(page) -> MenuLayer:
    """Page menu layer
    """
    for control in page.overlay:
        if isinstance(control.data, MenuLayer):
            return control.data
    layer = MenuLayer(page)
    page.overlay.append(layer.control)
    page.update()
    return layer


class Menus:
    """Hands out menu handlers for one view

        menus = Menus(page)
        row = menu_target(content, menus.menu_for([("Edit", icon, edit), ...]))
    """

    def __init__(self, page):
        self.page = page

    def menu_for(self, actions: list[tuple]):
        """Handler for menu_target"""

        def on_menu(e) -> None:
            layer_for(self.page).show(actions, getattr(e, "global_position", None))

        return on_menu
