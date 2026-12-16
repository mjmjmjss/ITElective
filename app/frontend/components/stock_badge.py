"""Dynamic stock status badge component computed automatically from product stock."""

from __future__ import annotations

import reflex as rx


def stock_badge(stock: int | rx.Var[int]) -> rx.Component:
    """Render an automatic color-coded stock status badge.

    Rules:
    - stock == 0        -> Red badge: Out of Stock
    - 1 <= stock <= 5   -> Amber/Orange badge: Low Stock
    - 6 <= stock < 50   -> Green badge: In Stock
    - stock >= 50       -> Blue badge: Overstock
    """
    return rx.cond(
        stock <= 0,
        rx.badge(
            rx.icon("x", size=12),
            "Out of Stock",
            color_scheme="red",
            variant="soft",
            radius="full",
            size="2",
        ),
        rx.cond(
            stock <= 5,
            rx.badge(
                rx.icon("activity", size=12),
                "Low Stock",
                color_scheme="amber",
                variant="soft",
                radius="full",
                size="2",
            ),
            rx.cond(
                stock < 50,
                rx.badge(
                    rx.icon("check", size=12),
                    "In Stock",
                    color_scheme="green",
                    variant="soft",
                    radius="full",
                    size="2",
                ),
                rx.badge(
                    rx.icon("layers", size=12),
                    "Overstock",
                    color_scheme="blue",
                    variant="soft",
                    radius="full",
                    size="2",
                ),
            ),
        ),
    )
