"""Authentication, role-based access control, and session management state."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, AsyncGenerator

import reflex as rx

from app.backend.services import firebase_service
from app.backend.services.firebase_service import FirebaseServiceError

logger = logging.getLogger(__name__)


class AuthState(rx.State):
    """Manages Firebase Authentication session state and strict route protection."""

    is_authenticated: bool = False
    user_id: str = ""
    user_email: str = ""
    id_token: str = ""
    role: str = ""  # "admin" or "user"
    is_loading: bool = False

    @rx.var
    def role_display(self) -> str:
        """Human-readable role label for the navbar badge."""
        if self.role == "admin":
            return "Admin"
        if self.role == "user":
            return "Shopper"
        return "Guest"

    async def handle_login(self, form_data: dict[str, Any]) -> AsyncGenerator[Any, None]:
        """Sign in via Firebase Auth REST API, load role from Firestore, and redirect."""
        email = str(form_data.get("email", "")).strip()
        password = str(form_data.get("password", ""))

        if not email or not password:
            yield rx.toast.warning("Please enter both your email and password.")
            return

        self.is_loading = True
        yield

        try:
            auth_result = await firebase_service.sign_in(email=email, password=password)
            uid = auth_result["uid"]
            token = auth_result["id_token"]
            resolved_email = auth_result["email"]

            profile = await firebase_service.get_user_profile(uid=uid, id_token=token)
            if profile is None:
                # Default to "user" if account existed in Auth without a Firestore profile doc.
                pw_hash = await asyncio.to_thread(firebase_service.hash_password, password)
                profile = await firebase_service.create_user_profile(
                    uid=uid,
                    email=resolved_email,
                    role="user",
                    id_token=token,
                    password_hash=pw_hash,
                )
            elif not str(profile.get("password_hash", "")).strip():
                # Backfill salted password_hash for existing accounts upon sign-in.
                pw_hash = await asyncio.to_thread(firebase_service.hash_password, password)
                await firebase_service.update_user_password_hash(
                    uid=uid,
                    password_hash=pw_hash,
                    id_token=token,
                )

            resolved_role = str(profile.get("role", "user")).strip().lower()
            if resolved_role not in ("admin", "user"):
                resolved_role = "user"

            self.is_authenticated = True
            self.user_id = uid
            self.user_email = resolved_email
            self.id_token = token
            self.role = resolved_role
            self.is_loading = False

            target_route = "/admin" if resolved_role == "admin" else "/shop"
            yield rx.toast.success(f"Welcome back, {resolved_email}!")
            yield rx.redirect(target_route)
        except FirebaseServiceError as exc:
            self.is_loading = False
            logger.warning(
                "Authentication failed",
                extra={
                    "event": "authentication_failed",
                    "operation": "sign_in",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            self.is_loading = False
            logger.exception(
                "Unexpected authentication error",
                extra={
                    "event": "authentication_error",
                    "operation": "sign_in",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Sign-in failed unexpectedly. Please try again.")

    async def handle_signup(self, form_data: dict[str, Any]) -> AsyncGenerator[Any, None]:
        """Register a new shopper account (`role='user'`) and redirect to `/shop`."""
        email = str(form_data.get("email", "")).strip()
        password = str(form_data.get("password", ""))
        confirm_password = str(form_data.get("confirm_password", ""))
        # Public registration always creates standard shopper accounts;
        # admin access is reserved for the designated admin account.
        normalized_role = "user"

        if not email or not password:
            yield rx.toast.warning("Please fill in your email and password.")
            return
        if len(password) < 6:
            yield rx.toast.warning("Password must be at least 6 characters long.")
            return
        if confirm_password and password != confirm_password:
            yield rx.toast.warning("Passwords do not match.")
            return

        self.is_loading = True
        yield

        try:
            auth_result = await firebase_service.sign_up(email=email, password=password)
            uid = auth_result["uid"]
            token = auth_result["id_token"]
            resolved_email = auth_result["email"]

            pw_hash = await asyncio.to_thread(firebase_service.hash_password, password)
            await firebase_service.create_user_profile(
                uid=uid,
                email=resolved_email,
                role=normalized_role,
                id_token=token,
                password_hash=pw_hash,
            )

            self.is_authenticated = True
            self.user_id = uid
            self.user_email = resolved_email
            self.id_token = token
            self.role = normalized_role
            self.is_loading = False

            yield rx.toast.success(
                f"Account created! Signed in as {resolved_email}."
            )
            yield rx.redirect("/shop")
        except FirebaseServiceError as exc:
            self.is_loading = False
            logger.warning(
                "Account registration failed",
                extra={
                    "event": "authentication_failed",
                    "operation": "sign_up",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            self.is_loading = False
            logger.exception(
                "Unexpected account registration error",
                extra={
                    "event": "authentication_error",
                    "operation": "sign_up",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Account registration failed unexpectedly.")

    def check_login_redirect(self) -> Any:
        """Redirect already authenticated users from `/` straight to their role dashboard."""
        if not self.is_authenticated:
            return None
        if self.role == "admin":
            return rx.redirect("/admin")
        if self.role == "user":
            return rx.redirect("/shop")
        return None

    def check_admin_access(self) -> Any:
        """Route guard attached to `/admin` on_load."""
        if not self.is_authenticated:
            return rx.redirect("/")
        if self.role != "admin":
            return [
                rx.toast.error("Access denied. Admin privileges are required."),
                rx.redirect("/shop"),
            ]
        from app.backend.states.inventory_state import InventoryState

        return InventoryState.load_dashboard_data

    def check_user_access(self) -> Any:
        """Route guard attached to `/shop` on_load."""
        if not self.is_authenticated:
            return rx.redirect("/")
        if self.role != "user":
            return [
                rx.toast.info("Admins manage inventory from the Admin Dashboard."),
                rx.redirect("/admin"),
            ]
        from app.backend.states.cart_state import CartState

        return CartState.load_storefront

    async def logout(self) -> list[Any]:
        """Clear all authentication, cart, and cached inventory state and redirect to `/`."""
        from app.backend.states.cart_state import CartState
        from app.backend.states.inventory_state import InventoryState

        inventory_state = await self.get_state(InventoryState)
        cart_state = await self.get_state(CartState)
        inventory_state.clear_state()
        cart_state.clear_state()

        self.is_authenticated = False
        self.user_id = ""
        self.user_email = ""
        self.id_token = ""
        self.role = ""
        self.is_loading = False

        return [
            rx.toast.info("Signed out successfully."),
            rx.redirect("/"),
        ]
