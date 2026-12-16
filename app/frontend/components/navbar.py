"""Role-aware top navigation bar with user identity badge and Logout control."""

from __future__ import annotations

import reflex as rx

from app.backend.states.auth_state import AuthState
from app.backend.states.cart_state import CartState


def navbar() -> rx.Component:
    """Render the responsive top navigation bar for authenticated routes."""
    return rx.box(
        rx.hstack(
            # Brand mark & title
            rx.hstack(
                rx.box(
                    rx.icon("cpu", size=20, color="white"),
                    padding="8px",
                    border_radius="10px",
                    background="linear-gradient(135deg, #059669 0%, #10b981 100%)",
                    box_shadow="0 2px 8px rgba(5, 150, 105, 0.25)",
                ),
                rx.vstack(
                    rx.text(
                        "TechVault PH",
                        font_weight="700",
                        font_size="1.05rem",
                        color="#0f172a",
                        line_height="1.1",
                    ),
                    rx.text(
                        rx.cond(
                            AuthState.role == "admin",
                            "Admin Inventory & Order Console",
                            "PC Parts Storefront (PHP ₱)",
                        ),
                        font_size="0.75rem",
                        color="#64748b",
                        line_height="1.1",
                        display=rx.breakpoints(initial="none", sm="block"),
                    ),
                    spacing="0",
                    align="start",
                ),
                spacing="3",
                align="center",
                wrap="wrap",
                justify="end",
                flex_shrink="0",
                min_width="0",
            ),
            rx.spacer(),
            # Right side: role badge, optional cart count, email, and logout
            rx.hstack(
                rx.cond(
                    AuthState.role == "user",
                    rx.hstack(
                        rx.button(
                            rx.icon("truck", size=14),
                            rx.text(
                                "Track Orders",
                                display=rx.breakpoints(initial="none", sm="block"),
                            ),
                            on_click=CartState.open_my_orders_modal,
                            variant="soft",
                            color_scheme="blue",
                            size="2",
                            cursor="pointer",
                        ),
                        rx.badge(
                            rx.icon("shopping_cart", size=13),
                            CartState.cart_item_count,
                            rx.text(
                                " in cart",
                                display=rx.breakpoints(initial="none", sm="block"),
                            ),
                            color_scheme="green",
                            variant="soft",
                            radius="full",
                            size="2",
                        ),
                        spacing="2",
                        align="center",
                    ),
                    rx.fragment(),
                ),
                rx.cond(
                    AuthState.role == "admin",
                    rx.badge(
                        rx.icon("shield", size=13),
                        "Admin",
                        color_scheme="green",
                        variant="solid",
                        radius="full",
                        size="2",
                    ),
                    rx.badge(
                        rx.icon("store", size=13),
                        "Shopper",
                        color_scheme="teal",
                        variant="soft",
                        radius="full",
                        size="2",
                    ),
                ),
                rx.hstack(
                    rx.icon("user", size=14, color="#475569"),
                    rx.text(
                        AuthState.user_email,
                        font_size="0.85rem",
                        font_weight="500",
                        color="#334155",
                        display=rx.breakpoints(initial="none", md="block"),
                    ),
                    spacing="1",
                    align="center",
                    padding_x="10px",
                    padding_y="5px",
                    border_radius="999px",
                    background="#f1f5f9",
                    display=rx.breakpoints(initial="none", md="flex"),
                ),
                rx.button(
                    rx.icon("log_out", size=15),
                    rx.text(
                        "Logout",
                        display=rx.breakpoints(initial="none", sm="block"),
                    ),
                    on_click=AuthState.logout,
                    variant="outline",
                    color_scheme="red",
                    size="2",
                    cursor="pointer",
                ),
                spacing="3",
                align="center",
                wrap="wrap",
                justify="end",
                min_width="0",
            ),
            width="100%",
            max_width="1400px",
            margin_x="auto",
            padding_x=rx.breakpoints(initial="12px", sm="16px", md="20px"),
            padding_y="12px",
            align="center",
            flex_wrap="wrap",
            gap="8px",
        ),
        width="100%",
        background="rgba(255, 255, 255, 0.95)",
        border_bottom="1px solid #e2e8f0",
        position="sticky",
        top="0",
        z_index="50",
        backdrop_filter="blur(8px)",
    )
