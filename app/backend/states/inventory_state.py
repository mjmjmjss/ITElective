"""Admin inventory CRUD, dynamic stock metrics, order status management, and live sync state."""

from __future__ import annotations

import asyncio
import base64
import logging
import mimetypes
import time
from uuid import uuid4
from datetime import datetime, timezone
from typing import Any, AsyncGenerator

import reflex as rx

from app.backend.models.models import (
    ORDER_STATUSES,
    Order,
    OrderItem,
    PRODUCT_CATEGORIES,
    Product,
    format_php,
)
from app.backend.services import firebase_service
from app.backend.services.firebase_service import FirebaseServiceError
from app.backend.states.auth_state import AuthState
from app.backend.utils.sync_observability import (
    elapsed_milliseconds,
    retry_delay_seconds,
    utc_timestamp,
)

MAX_UPLOAD_IMAGE_BYTES = 500 * 1024  # 500 KB cap for Firestore document portability
logger = logging.getLogger(__name__)


def _sort_product_models_newest_first(items: list[Product]) -> list[Product]:
    """Return products ordered with the most recently added item at the top."""
    return sorted(
        items,
        key=lambda item: (item.created_at, item.id),
        reverse=True,
    )


def _parse_product(raw: dict[str, Any]) -> Product:
    """Convert raw Firestore product dict into a validated Product model."""
    return Product(
        id=str(raw.get("id", "")),
        name=str(raw.get("name", "Unnamed Part")),
        category=str(raw.get("category", "Peripherals")),
        description=str(raw.get("description", "")),
        specs=str(raw.get("specs", "")),
        price=float(raw.get("price", 0.0)),
        stock=int(raw.get("stock", 0)),
        is_archived=bool(raw.get("is_archived", False)),
        image_url=str(raw.get("image_url", "")),
        created_at=str(raw.get("created_at", "")),
    )


def _parse_order(raw: dict[str, Any]) -> Order:
    """Convert raw Firestore order dict into a validated Order model."""
    parsed_items: list[OrderItem] = []
    for raw_item in raw.get("items", []):
        if isinstance(raw_item, dict):
            parsed_items.append(
                OrderItem(
                    product_id=str(raw_item.get("product_id", "")),
                    name=str(raw_item.get("name", "Item")),
                    qty=int(raw_item.get("qty", 1)),
                    price=float(raw_item.get("price", 0.0)),
                    subtotal=float(raw_item.get("subtotal", 0.0)),
                )
            )
    raw_status = str(raw.get("status", "Packing")).strip()
    resolved_status = raw_status if raw_status in ORDER_STATUSES else ORDER_STATUSES[0]
    return Order(
        id=str(raw.get("id", "")),
        user_email=str(raw.get("user_email", "unknown@example.com")),
        items=parsed_items,
        total_amount=float(raw.get("total_amount", 0.0)),
        status=resolved_status,
        created_at=str(raw.get("created_at", "")),
    )


class InventoryState(rx.State):
    """Manages Admin inventory CRUD, archive/restore, order status, and live sync."""

    products: list[Product] = []
    orders: list[Order] = []
    show_archived: bool = False
    search_query: str = ""

    # Modal visibility & selection state
    is_add_modal_open: bool = False
    is_edit_modal_open: bool = False
    is_delete_modal_open: bool = False
    editing_product_id: str = ""
    deleting_product_id: str = ""
    deleting_product_name: str = ""

    # Form fields for Add / Edit modals
    form_name: str = ""
    form_category: str = PRODUCT_CATEGORIES[0]
    form_description: str = ""
    form_specs: str = ""
    form_price: str = ""
    form_stock: str = "0"
    form_image_url: str = ""

    # Loading & live sync indicators
    is_loading: bool = False
    is_submitting: bool = False
    is_syncing: bool = False
    active_page: int = 1
    archived_page: int = 1
    order_page: int = 1
    page_size: int = 10
    live_sync_enabled: bool = True
    last_synced_at: str = "Not synced yet"
    last_seen_version: int = -1
    last_remote_sync_ts: float = 0.0
    last_sync_attempt_at: str = "Never"
    last_sync_success_at: str = "Never"
    sync_status: str = "idle"
    sync_success_count: int = 0
    sync_failure_count: int = 0
    last_sync_error: str = ""
    _sync_consecutive_failures: int = 0
    _sync_retry_after: float = 0.0

    # ------------------------------------------------------------------
    # Explicit state setters for controlled inputs & modals
    # ------------------------------------------------------------------

    def set_live_sync_enabled(self, enabled: bool) -> None:
        self.live_sync_enabled = enabled

    def set_show_archived(self, checked: bool) -> None:
        self.show_archived = checked
        self.archived_page = 1

    def toggle_show_archived(self) -> None:
        """Toggle visibility of the separate Archived Products table."""
        self.show_archived = not self.show_archived

    def set_search_query(self, value: str) -> None:
        self.search_query = value
        self.active_page = 1
        self.archived_page = 1

    def set_form_name(self, value: str) -> None:
        self.form_name = value

    def set_form_category(self, value: str) -> None:
        self.form_category = value

    def set_form_description(self, value: str) -> None:
        self.form_description = value

    def set_form_specs(self, value: str) -> None:
        self.form_specs = value

    def set_form_price(self, value: str) -> None:
        self.form_price = value

    def set_form_stock(self, value: str) -> None:
        self.form_stock = value

    def set_form_image_url(self, value: str) -> None:
        self.form_image_url = value

    def clear_form_image(self) -> None:
        self.form_image_url = ""

    def set_is_add_modal_open(self, is_open: bool) -> None:
        self.is_add_modal_open = is_open

    def set_is_edit_modal_open(self, is_open: bool) -> None:
        self.is_edit_modal_open = is_open

    def set_is_delete_modal_open(self, is_open: bool) -> None:
        self.is_delete_modal_open = is_open

    # ------------------------------------------------------------------
    # Computed metrics & separate Active / Archived table lists
    # ------------------------------------------------------------------

    @rx.var
    def active_products(self) -> list[Product]:
        """Active (non-archived) products filtered by search query, newest first."""
        query = self.search_query.strip().lower()
        result: list[Product] = []
        for product in self.products:
            if product.is_archived:
                continue
            if query:
                haystack = f"{product.name} {product.category} {product.description} {product.specs}".lower()
                if query not in haystack:
                    continue
            result.append(product)
        return result

    @rx.var
    def archived_products(self) -> list[Product]:
        """Archived products filtered by search query for the dedicated Archived table."""
        query = self.search_query.strip().lower()
        result: list[Product] = []
        for product in self.products:
            if not product.is_archived:
                continue
            if query:
                haystack = f"{product.name} {product.category} {product.description} {product.specs}".lower()
                if query not in haystack:
                    continue
            result.append(product)
        return result

    @rx.var
    def filtered_products(self) -> list[Product]:
        """Alias for active products shown in the primary Admin Inventory table."""
        return self.active_products

    @rx.var
    def active_product_count(self) -> int:
        """Count of non-archived products currently in catalog."""
        return sum(1 for p in self.products if not p.is_archived)

    @rx.var
    def archived_product_count(self) -> int:
        """Count of archived products."""
        return sum(1 for p in self.products if p.is_archived)

    @rx.var
    def total_inventory_value(self) -> float:
        """Total PHP value (price * stock) across all active products."""
        return round(
            sum(p.price * p.stock for p in self.products if not p.is_archived),
            2,
        )

    @rx.var
    def total_inventory_value_formatted(self) -> str:
        """PHP-formatted total inventory value."""
        return format_php(self.total_inventory_value)

    @rx.var
    def low_stock_count(self) -> int:
        """Number of active products with low stock (1 to 5 units)."""
        return sum(1 for p in self.products if not p.is_archived and 1 <= p.stock <= 5)

    @rx.var
    def out_of_stock_count(self) -> int:
        """Number of active products that are out of stock (0 units)."""
        return sum(1 for p in self.products if not p.is_archived and p.stock == 0)

    @rx.var
    def overstock_count(self) -> int:
        """Number of active products classified as overstock (50+ units)."""
        return sum(1 for p in self.products if not p.is_archived and p.stock >= 50)

    @rx.var
    def total_orders_count(self) -> int:
        """Total number of recorded customer orders."""
        return len(self.orders)

    @rx.var
    def total_revenue_formatted(self) -> str:
        """PHP-formatted cumulative sales revenue across all orders."""
        revenue = round(sum(o.total_amount for o in self.orders), 2)
        return format_php(revenue)

    @rx.var
    def stock_status_chart_data(self) -> list[dict[str, Any]]:
        """Aggregate active inventory into stock-status chart records."""
        active = [p for p in self.products if not p.is_archived]
        counts = {
            "Out of Stock": sum(p.stock == 0 for p in active),
            "Low Stock": sum(1 <= p.stock <= 5 for p in active),
            "In Stock": sum(6 <= p.stock < 50 for p in active),
            "Overstock": sum(p.stock >= 50 for p in active),
        }
        colors = {
            "Out of Stock": "#dc2626",
            "Low Stock": "#d97706",
            "In Stock": "#059669",
            "Overstock": "#2563eb",
        }
        return [
            {"name": name, "value": count, "fill": colors[name]}
            for name, count in counts.items()
        ]

    @rx.var
    def category_chart_data(self) -> list[dict[str, Any]]:
        """Aggregate active inventory quantity by PC parts category."""
        result: list[dict[str, Any]] = []
        for category in PRODUCT_CATEGORIES:
            quantity = sum(
                p.stock
                for p in self.products
                if not p.is_archived and p.category == category
            )
            result.append({"category": category, "units": quantity})
        return result

    @rx.var
    def order_status_chart_data(self) -> list[dict[str, Any]]:
        """Aggregate current orders by fulfillment status."""
        colors = {
            "Packing": "#d97706",
            "On Transit": "#2563eb",
            "Delivered": "#059669",
        }
        return [
            {
                "name": status,
                "value": sum(order.status == status for order in self.orders),
                "fill": colors[status],
            }
            for status in ORDER_STATUSES
        ]

    @rx.var
    def active_page_count(self) -> int:
        """Number of active-inventory pages."""
        return max(1, (len(self.active_products) + self.page_size - 1) // self.page_size)

    @rx.var
    def paged_active_products(self) -> list[Product]:
        """Active inventory records for the current page."""
        start = (max(1, self.active_page) - 1) * self.page_size
        return self.active_products[start:start + self.page_size]

    @rx.var
    def archived_page_count(self) -> int:
        """Number of archived-inventory pages."""
        return max(1, (len(self.archived_products) + self.page_size - 1) // self.page_size)

    @rx.var
    def paged_archived_products(self) -> list[Product]:
        """Archived inventory records for the current page."""
        start = (max(1, self.archived_page) - 1) * self.page_size
        return self.archived_products[start:start + self.page_size]

    @rx.var
    def order_page_count(self) -> int:
        """Number of incoming-order pages."""
        return max(1, (len(self.orders) + self.page_size - 1) // self.page_size)

    @rx.var
    def paged_orders(self) -> list[Order]:
        """Incoming-order records for the current page."""
        start = (max(1, self.order_page) - 1) * self.page_size
        return self.orders[start:start + self.page_size]

    def next_active_page(self) -> None:
        self.active_page = min(self.active_page_count, self.active_page + 1)

    def previous_active_page(self) -> None:
        self.active_page = max(1, self.active_page - 1)

    def next_archived_page(self) -> None:
        self.archived_page = min(self.archived_page_count, self.archived_page + 1)

    def previous_archived_page(self) -> None:
        self.archived_page = max(1, self.archived_page - 1)

    def next_order_page(self) -> None:
        self.order_page = min(self.order_page_count, self.order_page + 1)

    def previous_order_page(self) -> None:
        self.order_page = max(1, self.order_page - 1)

    # ------------------------------------------------------------------
    # Internal helpers & Image Upload
    # ------------------------------------------------------------------

    def _reset_form(self) -> None:
        self.editing_product_id = ""
        self.form_name = ""
        self.form_category = PRODUCT_CATEGORIES[0]
        self.form_description = ""
        self.form_specs = ""
        self.form_price = ""
        self.form_stock = "0"
        self.form_image_url = ""

    def _validate_form_inputs(self) -> tuple[dict[str, Any] | None, str]:
        """Validate Add/Edit modal fields and return `(clean_data, error_message)`."""
        name = self.form_name.strip()
        category = self.form_category.strip() or PRODUCT_CATEGORIES[0]
        description = self.form_description.strip()
        specs = self.form_specs.strip()
        image_url = self.form_image_url.strip()

        if not name:
            return None, "Item name is required."

        try:
            price = round(float(self.form_price.replace(",", "").strip()), 2)
        except ValueError:
            return None, "Price must be a valid number in Philippine Pesos (₱)."
        if price < 0:
            return None, "Price cannot be negative."

        try:
            stock = int(self.form_stock.strip())
        except ValueError:
            return None, "Stock must be a valid whole number."
        if stock < 0:
            return None, "Stock cannot be negative."

        if image_url and not (
            image_url.startswith("http://")
            or image_url.startswith("https://")
            or image_url.startswith("data:image/")
            or image_url.startswith("/")
        ):
            return None, "Image URL must start with https://, http://, or be an uploaded image."

        return {
            "name": name,
            "category": category,
            "description": description,
            "specs": specs,
            "price": price,
            "stock": stock,
            "image_url": image_url,
        }, ""

    async def handle_image_upload(
        self,
        files: list[rx.UploadFile],
    ) -> AsyncGenerator[Any, None]:
        """Accept a local image upload and encode it as a portable data URL for preview & storage."""
        if not files:
            yield rx.toast.warning("Please select an image file first.")
            return

        file = files[0]
        try:
            raw_bytes = await file.read()
        except Exception as exc:
            logger.exception(
                "Could not read uploaded product image",
                extra={
                    "event": "image_upload_failed",
                    "operation": "read_product_image",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Could not read the uploaded image.")
            return

        if not raw_bytes:
            yield rx.toast.warning("Uploaded image file is empty.")
            return

        if len(raw_bytes) > MAX_UPLOAD_IMAGE_BYTES:
            yield rx.toast.warning(
                "Image is larger than 500 KB. Please choose a smaller image or paste an image URL instead."
            )
            return

        filename = getattr(file, "filename", "") or getattr(file, "name", "") or ""
        mime_type = getattr(file, "content_type", None) or mimetypes.guess_type(filename)[0] or "image/png"
        if not mime_type.startswith("image/"):
            yield rx.toast.warning("Please upload a valid image file (PNG, JPG, WebP, or GIF).")
            return

        encoded = base64.b64encode(raw_bytes).decode("ascii")
        self.form_image_url = f"data:{mime_type};base64,{encoded}"
        yield rx.toast.success("Product image attached.")

    async def _fetch_all_data(self, id_token: str) -> None:
        """Fetch latest products (newest first) and orders from Firestore in parallel."""
        raw_products, raw_orders = await asyncio.gather(
            firebase_service.list_products(
                id_token=id_token,
                include_archived=True,
            ),
            firebase_service.list_orders(id_token=id_token),
        )
        self.products = _sort_product_models_newest_first(
            [_parse_product(doc) for doc in raw_products]
        )
        self.orders = [_parse_order(doc) for doc in raw_orders]
        self.last_synced_at = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
        self.last_seen_version = firebase_service.get_sync_version()
        self.last_remote_sync_ts = time.monotonic()

    # ------------------------------------------------------------------
    # Data Loading & Lock-Free Background Real-Time Sync Polling
    # ------------------------------------------------------------------

    async def load_dashboard_data(self) -> AsyncGenerator[Any, None]:
        """Load products and incoming orders for the Admin Dashboard."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "admin":
            return

        self.is_loading = True
        self.sync_status = "syncing"
        self.last_sync_attempt_at = utc_timestamp()
        operation_id = uuid4().hex[:12]
        started_at = time.monotonic()
        yield

        try:
            await self._fetch_all_data(auth.id_token)
            self.last_sync_success_at = self.last_synced_at
            self.sync_success_count += 1
            self.sync_status = "healthy"
            self.last_sync_error = ""
            self._sync_consecutive_failures = 0
            self._sync_retry_after = 0.0
            logger.info(
                "Initial inventory dashboard load completed",
                extra={
                    "event": "sync_succeeded",
                    "operation": "initial_inventory_load",
                    "operation_id": operation_id,
                    "duration_ms": elapsed_milliseconds(started_at),
                    "success_count": self.sync_success_count,
                    "failure_count": self.sync_failure_count,
                    "sync_status": "healthy",
                },
            )
        except FirebaseServiceError as exc:
            self.sync_failure_count += 1
            self._sync_consecutive_failures += 1
            retry_after = retry_delay_seconds(self._sync_consecutive_failures)
            self._sync_retry_after = time.monotonic() + retry_after
            self.sync_status = "error"
            self.last_sync_error = (
                f"{type(exc).__name__}; see server logs ({operation_id})"
            )
            logger.warning(
                "Inventory dashboard load failed",
                extra={
                    "event": "inventory_operation_failed",
                    "operation": "load_dashboard",
                    "operation_id": operation_id,
                    "error_type": type(exc).__name__,
                    "retry_after_seconds": retry_after,
                    "failure_count": self.sync_failure_count,
                    "sync_status": "error",
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            self.sync_failure_count += 1
            self._sync_consecutive_failures += 1
            retry_after = retry_delay_seconds(self._sync_consecutive_failures)
            self._sync_retry_after = time.monotonic() + retry_after
            self.sync_status = "error"
            self.last_sync_error = (
                f"{type(exc).__name__}; see server logs ({operation_id})"
            )
            logger.exception(
                "Unexpected inventory dashboard load failure",
                extra={
                    "event": "inventory_operation_failed",
                    "operation": "load_dashboard",
                    "operation_id": operation_id,
                    "error_type": type(exc).__name__,
                    "retry_after_seconds": retry_after,
                    "failure_count": self.sync_failure_count,
                    "sync_status": "error",
                },
            )
            yield rx.toast.error("Failed to load inventory data. Please try again.")
        finally:
            self.is_loading = False

    async def manual_sync(self) -> AsyncGenerator[Any, None]:
        """Manually refresh inventory and incoming orders with toast feedback."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "admin":
            return

        self.is_syncing = True
        self.sync_status = "syncing"
        self.last_sync_attempt_at = utc_timestamp()
        operation_id = uuid4().hex[:12]
        started_at = time.monotonic()
        yield

        try:
            await self._fetch_all_data(auth.id_token)
            self.last_sync_success_at = self.last_synced_at
            self.sync_success_count += 1
            self.sync_status = "healthy"
            self.last_sync_error = ""
            self._sync_consecutive_failures = 0
            self._sync_retry_after = 0.0
            logger.info(
                "Manual inventory synchronization completed",
                extra={
                    "event": "sync_succeeded",
                    "operation": "manual_inventory_sync",
                    "operation_id": operation_id,
                    "duration_ms": elapsed_milliseconds(started_at),
                    "success_count": self.sync_success_count,
                    "failure_count": self.sync_failure_count,
                    "sync_status": "healthy",
                },
            )
            yield rx.toast.success("Inventory and incoming orders synced.")
        except FirebaseServiceError as exc:
            self.sync_failure_count += 1
            self.sync_status = "error"
            self.last_sync_error = (
                f"{type(exc).__name__}; see server logs ({operation_id})"
            )
            logger.warning(
                "Manual inventory synchronization failed",
                extra={
                    "event": "sync_failed",
                    "operation": "manual_inventory_sync",
                    "operation_id": operation_id,
                    "error_type": type(exc).__name__,
                    "failure_count": self.sync_failure_count,
                    "sync_status": "error",
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            self.sync_failure_count += 1
            self.sync_status = "error"
            self.last_sync_error = (
                f"{type(exc).__name__}; see server logs ({operation_id})"
            )
            logger.exception(
                "Unexpected manual inventory synchronization failure",
                extra={
                    "event": "sync_failed",
                    "operation": "manual_inventory_sync",
                    "operation_id": operation_id,
                    "error_type": type(exc).__name__,
                    "failure_count": self.sync_failure_count,
                    "sync_status": "error",
                },
            )
            yield rx.toast.error("Sync failed. Please try again.")
        finally:
            self.is_syncing = False

    @rx.event(background=True)
    async def poll_dashboard_data(self, _tick: str = "") -> None:
        """Quota-safe, lock-free background sync triggered via `rx.moment` on `/admin`."""
        async with self:
            if (
                not self.live_sync_enabled
                or self.is_syncing
                or self.is_submitting
                or time.monotonic() < self._sync_retry_after
            ):
                return
            auth = await self.get_state(AuthState)
            if not auth.is_authenticated or auth.role != "admin":
                return

            current_version = firebase_service.get_sync_version()
            version_changed = current_version != self.last_seen_version
            remote_due = (time.monotonic() - self.last_remote_sync_ts) >= 120.0

            if not version_changed and not remote_due:
                return

            token = auth.id_token
            self.is_syncing = True
            self.sync_status = "syncing"
            self.last_sync_attempt_at = utc_timestamp()
            operation_id = uuid4().hex[:12]
            started_at = time.monotonic()
            attempt = self._sync_consecutive_failures + 1

        try:
            did_remote_fetch = False
            if version_changed and not remote_due:
                cached_products = firebase_service.get_cached_products(
                    include_archived=True
                )
                cached_orders = firebase_service.get_cached_orders()
                if cached_products is not None and cached_orders is not None:
                    raw_products = cached_products
                    raw_orders = cached_orders
                else:
                    raw_products, raw_orders = await asyncio.gather(
                        firebase_service.list_products(
                            id_token=token,
                            include_archived=True,
                        ),
                        firebase_service.list_orders(id_token=token),
                    )
                    did_remote_fetch = True
            else:
                raw_products, raw_orders = await asyncio.gather(
                    firebase_service.list_products(
                        id_token=token,
                        include_archived=True,
                    ),
                    firebase_service.list_orders(id_token=token),
                )
                did_remote_fetch = True

            parsed_products = _sort_product_models_newest_first(
                [_parse_product(doc) for doc in raw_products]
            )
            parsed_orders = [_parse_order(doc) for doc in raw_orders]
            synced_stamp = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
            latest_version = firebase_service.get_sync_version()
            now_mono = time.monotonic()

            async with self:
                self.products = parsed_products
                self.orders = parsed_orders
                self.last_synced_at = synced_stamp
                self.last_seen_version = latest_version
                if did_remote_fetch:
                    self.last_remote_sync_ts = now_mono
                self.last_sync_success_at = synced_stamp
                self.sync_success_count += 1
                self.sync_status = "healthy"
                self.last_sync_error = ""
                self._sync_consecutive_failures = 0
                self._sync_retry_after = 0.0
                success_count = self.sync_success_count
                failure_count = self.sync_failure_count
            logger.info(
                "Inventory synchronization completed",
                extra={
                    "event": "sync_succeeded",
                    "operation": "inventory_sync",
                    "operation_id": operation_id,
                    "duration_ms": elapsed_milliseconds(started_at),
                    "attempt": attempt,
                    "success_count": success_count,
                    "failure_count": failure_count,
                    "sync_status": "healthy",
                },
            )
        except Exception as exc:
            async with self:
                self.sync_failure_count += 1
                self._sync_consecutive_failures += 1
                retry_after = retry_delay_seconds(self._sync_consecutive_failures)
                self._sync_retry_after = time.monotonic() + retry_after
                self.sync_status = "error"
                self.last_sync_error = (
                    f"{type(exc).__name__}; see server logs ({operation_id})"
                )
                failure_count = self.sync_failure_count
                success_count = self.sync_success_count
            logger.exception(
                "Inventory synchronization failed; the recurring poll will retry",
                extra={
                    "event": "sync_failed",
                    "operation": "inventory_sync",
                    "operation_id": operation_id,
                    "duration_ms": elapsed_milliseconds(started_at),
                    "attempt": attempt,
                    "retry_after_seconds": retry_after,
                    "error_type": type(exc).__name__,
                    "success_count": success_count,
                    "failure_count": failure_count,
                    "sync_status": "error",
                },
            )
        finally:
            async with self:
                self.is_syncing = False

    # ------------------------------------------------------------------
    # CRUD Operations: Create, Update, Archive/Restore, Delete
    # ------------------------------------------------------------------

    def open_add_modal(self) -> None:
        """Reset form fields and open the Add PC Part dialog."""
        self._reset_form()
        self.is_add_modal_open = True

    async def create_product(self) -> AsyncGenerator[Any, None]:
        """Create a new PC part document in Firestore and place it at the top."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "admin":
            yield rx.toast.error("Admin authentication required.")
            return

        clean_data, error = self._validate_form_inputs()
        if error or clean_data is None:
            yield rx.toast.warning(error)
            return

        self.is_submitting = True
        yield

        try:
            clean_data["is_archived"] = False
            clean_data["created_at"] = datetime.now(timezone.utc).isoformat()
            created_doc = await firebase_service.create_product(
                product_data=clean_data,
                id_token=auth.id_token,
            )
            created_product = _parse_product(created_doc)
            # Latest added product appears at the very top of the inventory list.
            self.products = _sort_product_models_newest_first(
                [created_product, *self.products]
            )
            self.last_synced_at = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
            self.last_seen_version = firebase_service.get_sync_version()

            created_name = created_product.name
            self._reset_form()
            self.is_add_modal_open = False
            yield rx.toast.success(f"Added '{created_name}' to inventory.")
        except FirebaseServiceError as exc:
            logger.warning(
                "Product creation failed",
                extra={
                    "event": "inventory_operation_failed",
                    "operation": "create_product",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            logger.exception(
                "Unexpected product creation failure",
                extra={
                    "event": "inventory_operation_failed",
                    "operation": "create_product",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Could not create item. Please try again.")
        finally:
            self.is_submitting = False

    def open_edit_modal(self, product: Product) -> None:
        """Populate form fields with the selected product and open the Edit dialog."""
        prod = Product.model_validate(product) if isinstance(product, dict) else product
        self.editing_product_id = prod.id
        self.form_name = prod.name
        self.form_category = prod.category if prod.category in PRODUCT_CATEGORIES else PRODUCT_CATEGORIES[0]
        self.form_description = prod.description
        self.form_specs = prod.specs
        self.form_price = f"{prod.price:.2f}"
        self.form_stock = str(prod.stock)
        self.form_image_url = prod.image_url
        self.is_edit_modal_open = True

    async def update_product(self) -> AsyncGenerator[Any, None]:
        """Persist edited product fields (including image URL) to Firestore."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "admin":
            yield rx.toast.error("Admin authentication required.")
            return

        if not self.editing_product_id:
            yield rx.toast.error("No product selected for editing.")
            return

        clean_data, error = self._validate_form_inputs()
        if error or clean_data is None:
            yield rx.toast.warning(error)
            return

        self.is_submitting = True
        yield

        try:
            updated_doc = await firebase_service.update_product(
                product_id=self.editing_product_id,
                updates=clean_data,
                id_token=auth.id_token,
            )
            updated_product = _parse_product(updated_doc)
            updated_list = [
                updated_product if p.id == updated_product.id else p
                for p in self.products
            ]
            self.products = _sort_product_models_newest_first(updated_list)
            self.last_synced_at = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
            self.last_seen_version = firebase_service.get_sync_version()

            updated_name = updated_product.name
            self._reset_form()
            self.is_edit_modal_open = False
            yield rx.toast.success(f"Updated '{updated_name}'.")
        except FirebaseServiceError as exc:
            logger.warning(
                "Product update failed",
                extra={
                    "event": "inventory_operation_failed",
                    "operation": "update_product",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            logger.exception(
                "Unexpected product update failure",
                extra={
                    "event": "inventory_operation_failed",
                    "operation": "update_product",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Could not update item. Please try again.")
        finally:
            self.is_submitting = False

    async def toggle_archive(
        self,
        product_id: str,
        current_status: bool,
    ) -> AsyncGenerator[Any, None]:
        """Archive or restore a product without losing order history."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "admin":
            yield rx.toast.error("Admin authentication required.")
            return

        new_status = not bool(current_status)
        self.is_submitting = True
        yield

        try:
            updated_doc = await firebase_service.toggle_product_archive(
                product_id=product_id,
                is_archived=new_status,
                id_token=auth.id_token,
            )
            updated_product = _parse_product(updated_doc)
            self.products = _sort_product_models_newest_first(
                [updated_product if p.id == product_id else p for p in self.products]
            )
            self.last_synced_at = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
            self.last_seen_version = firebase_service.get_sync_version()

            action_msg = (
                "Item moved to Archived Products and hidden from storefront."
                if new_status
                else "Item restored to active inventory and storefront."
            )
            yield rx.toast.success(action_msg)
        except FirebaseServiceError as exc:
            logger.warning(
                "Product archive update failed",
                extra={
                    "event": "inventory_operation_failed",
                    "operation": "toggle_product_archive",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            logger.exception(
                "Unexpected product archive update failure",
                extra={
                    "event": "inventory_operation_failed",
                    "operation": "toggle_product_archive",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Could not update archive status. Please try again.")
        finally:
            self.is_submitting = False

    def open_delete_modal(self, product_id: str, product_name: str) -> None:
        """Open the confirmation dialog before permanent deletion."""
        self.deleting_product_id = product_id
        self.deleting_product_name = product_name
        self.is_delete_modal_open = True

    def confirm_delete_product(self) -> Any:
        """Confirm and execute permanent deletion for the selected product."""
        if not self.deleting_product_id:
            self.is_delete_modal_open = False
            return None
        return InventoryState.delete_product(self.deleting_product_id)

    async def delete_product(self, product_id: str) -> AsyncGenerator[Any, None]:
        """Permanently delete a product document from Firestore."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "admin":
            yield rx.toast.error("Admin authentication required.")
            return

        self.is_submitting = True
        yield

        try:
            deleted_name = self.deleting_product_name or "Item"
            await firebase_service.delete_product(
                product_id=product_id,
                id_token=auth.id_token,
            )
            self.products = [p for p in self.products if p.id != product_id]
            self.last_synced_at = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
            self.last_seen_version = firebase_service.get_sync_version()
            self.deleting_product_id = ""
            self.deleting_product_name = ""
            self.is_delete_modal_open = False
            yield rx.toast.success(f"Permanently deleted '{deleted_name}'.")
        except FirebaseServiceError as exc:
            logger.warning(
                "Product deletion failed",
                extra={
                    "event": "inventory_operation_failed",
                    "operation": "delete_product",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            logger.exception(
                "Unexpected product deletion failure",
                extra={
                    "event": "inventory_operation_failed",
                    "operation": "delete_product",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Could not delete item. Please try again.")
        finally:
            self.is_submitting = False

    # ------------------------------------------------------------------
    # Order Fulfillment Status Management (Packing / On Transit / Delivered)
    # ------------------------------------------------------------------

    async def update_order_status(
        self,
        order_id: str,
        new_status: str,
    ) -> AsyncGenerator[Any, None]:
        """Update an incoming order's fulfillment status in Firestore."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "admin":
            yield rx.toast.error("Admin authentication required.")
            return

        clean_status = new_status.strip()
        if clean_status not in ORDER_STATUSES:
            yield rx.toast.warning("Invalid order status selected.")
            return

        self.is_submitting = True
        yield

        try:
            updated_doc = await firebase_service.update_order_status(
                order_id=order_id,
                status=clean_status,
                id_token=auth.id_token,
            )
            updated_order = _parse_order(updated_doc)
            self.orders = [
                updated_order if o.id == order_id else o
                for o in self.orders
            ]
            self.last_synced_at = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
            self.last_seen_version = firebase_service.get_sync_version()
            yield rx.toast.success(f"Order status updated to '{clean_status}'.")
        except FirebaseServiceError as exc:
            logger.warning(
                "Order status update failed",
                extra={
                    "event": "order_operation_failed",
                    "operation": "update_order_status",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            logger.exception(
                "Unexpected order status update failure",
                extra={
                    "event": "order_operation_failed",
                    "operation": "update_order_status",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Could not update order status. Please try again.")
        finally:
            self.is_submitting = False

    def clear_state(self) -> None:
        """Clear cached inventory and order data upon logout."""
        self.products = []
        self.orders = []
        self.show_archived = False
        self.search_query = ""
        self.active_page = 1
        self.archived_page = 1
        self.order_page = 1
        self.is_add_modal_open = False
        self.is_edit_modal_open = False
        self.is_delete_modal_open = False
        self.deleting_product_id = ""
        self.deleting_product_name = ""
        self._reset_form()
        self.is_loading = False
        self.is_submitting = False
        self.is_syncing = False
        self.live_sync_enabled = True
        self.last_synced_at = "Not synced yet"
        self.last_seen_version = -1
        self.last_remote_sync_ts = 0.0
        self.last_sync_attempt_at = "Never"
        self.last_sync_success_at = "Never"
        self.sync_status = "idle"
        self.sync_success_count = 0
        self.sync_failure_count = 0
        self.last_sync_error = ""
        self._sync_consecutive_failures = 0
        self._sync_retry_after = 0.0
