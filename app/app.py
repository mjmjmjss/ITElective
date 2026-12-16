"""Main Reflex application entry point and route registration."""

from __future__ import annotations

import logging

import reflex as rx

from app.backend.health import health_api
from app.backend.utils.logging_config import configure_logging

configure_logging()

logger = logging.getLogger(__name__)

from app.frontend.pages.admin_page import admin_page
from app.frontend.pages.login_page import login_page
from app.frontend.pages.shop_page import shop_page
from app.backend.states.auth_state import AuthState

logger.info(
    "Reflex application configured",
    extra={"event": "application_configured", "operation": "startup"},
)

app = rx.App(
    api_transformer=health_api,
    style={
        "font_family": "Inter, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
        "box_sizing": "border-box",
        "*": {
            "box_sizing": "border-box",
        },
        "html": {
            "width": "100%",
            "max_width": "100%",
            "overflow_x": "hidden",
        },
        "body": {
            "width": "100%",
            "max_width": "100%",
            "margin": "0",
            "overflow_x": "hidden",
        },
        "#root": {
            "width": "100%",
            "max_width": "100%",
        },
    },
)

app.add_page(
    login_page,
    route="/",
    title="Sign In | TechVault PH",
    on_load=AuthState.check_login_redirect,
)

app.add_page(
    admin_page,
    route="/admin",
    title="Admin Dashboard | TechVault PH",
    on_load=AuthState.check_admin_access,
)

app.add_page(
    shop_page,
    route="/shop",
    title="PC Parts Storefront | TechVault PH",
    on_load=AuthState.check_user_access,
)
