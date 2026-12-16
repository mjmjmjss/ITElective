"""Dual-tab Sign In & Create Account authentication page (`/`)."""

from __future__ import annotations

import reflex as rx

from app.backend.states.auth_state import AuthState


def _signin_form() -> rx.Component:
    """Render the Sign In form tab."""
    return rx.form(
        rx.vstack(
            rx.vstack(
                rx.text("Email Address", font_size="0.85rem", font_weight="600", color="#334155"),
                rx.input(
                    name="email",
                    type="email",
                    placeholder="you@example.com",
                    required=True,
                    size="3",
                    width="100%",
                ),
                spacing="1",
                width="100%",
                align="start",
            ),
            rx.vstack(
                rx.text("Password", font_size="0.85rem", font_weight="600", color="#334155"),
                rx.input(
                    name="password",
                    type="password",
                    placeholder="Enter your password",
                    required=True,
                    size="3",
                    width="100%",
                ),
                spacing="1",
                width="100%",
                align="start",
            ),
            rx.button(
                rx.icon("lock", size=16),
                "Sign In",
                type="submit",
                size="3",
                width="100%",
                color_scheme="green",
                loading=AuthState.is_loading,
                cursor="pointer",
                margin_top="6px",
            ),
            spacing="4",
            width="100%",
        ),
        on_submit=AuthState.handle_login,
        reset_on_submit=False,
        width="100%",
    )


def _signup_form() -> rx.Component:
    """Render the Create Account form tab for new buyer registrations."""
    return rx.form(
        rx.vstack(
            rx.vstack(
                rx.text("Email Address", font_size="0.85rem", font_weight="600", color="#334155"),
                rx.input(
                    name="email",
                    type="email",
                    placeholder="you@example.com",
                    required=True,
                    size="3",
                    width="100%",
                ),
                spacing="1",
                width="100%",
                align="start",
            ),
            rx.vstack(
                rx.text("Password", font_size="0.85rem", font_weight="600", color="#334155"),
                rx.input(
                    name="password",
                    type="password",
                    placeholder="Minimum 6 characters",
                    required=True,
                    min_length=6,
                    size="3",
                    width="100%",
                ),
                spacing="1",
                width="100%",
                align="start",
            ),
            rx.vstack(
                rx.text("Confirm Password", font_size="0.85rem", font_weight="600", color="#334155"),
                rx.input(
                    name="confirm_password",
                    type="password",
                    placeholder="Re-enter your password",
                    required=True,
                    min_length=6,
                    size="3",
                    width="100%",
                ),
                spacing="1",
                width="100%",
                align="start",
            ),
            rx.button(
                rx.icon("sparkles", size=16),
                "Create Account",
                type="submit",
                size="3",
                width="100%",
                color_scheme="green",
                loading=AuthState.is_loading,
                cursor="pointer",
                margin_top="6px",
            ),
            spacing="4",
            width="100%",
        ),
        on_submit=AuthState.handle_signup,
        reset_on_submit=False,
        width="100%",
    )


def login_page() -> rx.Component:
    """Render the root `/` dual-tab authentication view."""
    return rx.box(
        rx.center(
            rx.vstack(
                # Brand hero header
                rx.vstack(
                    rx.box(
                        rx.icon("cpu", size=30, color="white"),
                        padding="14px",
                        border_radius="16px",
                        background="linear-gradient(135deg, #059669 0%, #10b981 100%)",
                        box_shadow="0 10px 24px rgba(5, 150, 105, 0.25)",
                    ),
                    rx.heading(
                        "TechVault PH",
                        size="7",
                        color="#0f172a",
                        letter_spacing="-0.02em",
                    ),
                    rx.text(
                        "Tech & PC Parts Inventory and Storefront Checkout System",
                        font_size="0.95rem",
                        color="#475569",
                        text_align="center",
                    ),
                    spacing="2",
                    align="center",
                    margin_bottom="8px",
                ),
                # Auth Card
                rx.card(
                    rx.tabs.root(
                        rx.tabs.list(
                            rx.tabs.trigger(
                                "Sign In",
                                value="signin",
                                flex="1",
                                cursor="pointer",
                            ),
                            rx.tabs.trigger(
                                "Create Account",
                                value="signup",
                                flex="1",
                                cursor="pointer",
                            ),
                            width="100%",
                            margin_bottom="20px",
                        ),
                        rx.tabs.content(_signin_form(), value="signin"),
                        rx.tabs.content(_signup_form(), value="signup"),
                        default_value="signin",
                        width="100%",
                    ),
                    size="4",
                    width="100%",
                    max_width="440px",
                    background="white",
                    box_shadow="0 12px 32px rgba(15, 23, 42, 0.08)",
                    border="1px solid #e2e8f0",
                ),
                spacing="4",
                align="center",
                width="100%",
                padding_x=rx.breakpoints(initial="12px", sm="16px"),
                padding_y=rx.breakpoints(initial="20px", sm="36px"),
            ),
            min_height="100vh",
            width="100%",
        ),
        width="100%",
        min_height="100vh",
        background="radial-gradient(circle at top right, #d1fae5 0%, #f8fafc 45%, #ecfdf5 100%)",
    )
