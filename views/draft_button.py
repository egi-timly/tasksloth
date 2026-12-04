"""Quick task capture button
"""

import flet as ft

from views.common import bold, is_on_page

PHONE_SIZE = 56
DESKTOP_SIZE = 40
DESKTOP_WIDE = 132
MARGIN = 16
GROW = ft.Animation(150, ft.AnimationCurve.EASE_OUT)


def build_draft_button(on_click, narrow: bool) -> ft.Container:
    """Positioned bottom right, clear of the edges
    """
    size = PHONE_SIZE if narrow else DESKTOP_SIZE
    label = ft.Text("New draft", color=ft.Colors.ON_PRIMARY, **bold(), visible=False, no_wrap=True)
    button = ft.Container(
        content=ft.Row(
            [ft.Icon(ft.Icons.ADD, color=ft.Colors.ON_PRIMARY, size=28 if narrow else 22), label],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=6,
            tight=True,
        ),
        width=size,
        height=size,
        border_radius=size // 2,
        bgcolor=ft.Colors.PRIMARY,
        shadow=ft.BoxShadow(blur_radius=8, color=ft.Colors.with_opacity(0.3, ft.Colors.SHADOW), offset=ft.Offset(0, 2)),
        animate_size=GROW,
        on_click=lambda _: on_click(),
        right=MARGIN,
        bottom=MARGIN,
        data="draft-button",
    )

    def hover(e) -> None:
        widen = e.data is True
        button.width = DESKTOP_WIDE if widen else DESKTOP_SIZE
        label.visible = widen
        if is_on_page(button):
            button.update()

    if not narrow:
        button.on_hover = hover
    return button
