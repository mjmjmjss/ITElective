"""Storefront product listing, detail popup modal, buyer order tracker, cart, and checkout state."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, AsyncGenerator
from uuid import uuid4

import reflex as rx

from app.backend.models.models import (
    ORDER_STATUSES,
    CartItem,
    Order,
    OrderItem,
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

logger = logging.getLogger(__name__)
_EMPTY_PRODUCT = Product(
    id="",
    name="",
    category="CPU",
    description="",
    specs="",
    price=0.0,
    stock=0,
    image_url="",
)


def _parse_active_product(raw: dict[str, Any]) -> Product:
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


def _parse_buyer_order(raw: dict[str, Any]) -> Order:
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
        user_email=str(raw.get("user_email", "")),
        items=parsed_items,
        total_amount=float(raw.get("total_amount", 0.0)),
        status=resolved_status,
        created_at=str(raw.get("created_at", "")),
    )


class CartState(rx.State):
    """Manages shopper product browsing, detail popup, order tracking, cart, and checkout."""

    available_products: list[Product] = []
    cart: list[CartItem] = []
    selected_category: str = "All"
    search_query: str = ""
    is_loading: bool = False
    is_checking_out: bool = False
    last_order_confirmation: str = ""

    # Product Details Popup Card state
    is_product_modal_open: bool = False
    selected_product: Product = _EMPTY_PRODUCT

    # Buyer Order Tracking modal state
    my_orders: list[Order] = []
    is_orders_modal_open: bool = False
    is_loading_orders: bool = False
    storefront_page: int = 1
    storefront_page_size: int = 12

    # Quota-safe real-time sync tracking for Buyer side
    is_syncing: bool = False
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
    # Explicit state setters & Modals
    # ------------------------------------------------------------------

    def set_selected_category(self, category: str) -> None:
        self.selected_category = category
        self.storefront_page = 1

    def set_search_query(self, value: str) -> None:
        self.search_query = value
        self.storefront_page = 1

    def dismiss_confirmation(self) -> None:
        self.last_order_confirmation = ""

    def set_is_product_modal_open(self, is_open: bool) -> None:
        self.is_product_modal_open = is_open

    def set_is_orders_modal_open(self, is_open: bool) -> None:
        self.is_orders_modal_open = is_open

    def open_product_modal(self, product: Product) -> None:
        """Open the product details popup modal with separate description & specs."""
        prod = Product.model_validate(product) if isinstance(product, dict) else product
        live = self._find_product(prod.id) or prod
        self.selected_product = live
        self.is_product_modal_open = True

    def close_product_modal(self) -> None:
        """Close the product details popup modal."""
        self.is_product_modal_open = False

    def add_selected_product_to_cart(self) -> Any:
        """Add the product currently shown in the details modal to cart."""
        if not self.selected_product.id:
            return None
        return self.add_to_cart(self.selected_product)

    async def _load_orders_for_current_buyer(self, id_token: str, user_email: str) -> None:
        """Fetch latest orders from Firestore and filter to the signed-in buyer."""
        raw_orders = await firebase_service.list_orders(id_token=id_token)
        email_lower = user_email.strip().lower()
        self.my_orders = [
            _parse_buyer_order(doc)
            for doc in raw_orders
            if str(doc.get("user_email", "")).strip().lower() == email_lower
        ]

    async def open_my_orders_modal(self) -> AsyncGenerator[Any, None]:
        """Open the Buyer Order Tracker modal and fetch latest order statuses."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "user":
            return

        self.is_orders_modal_open = True
        self.is_loading_orders = True
        yield

        try:
            await self._load_orders_for_current_buyer(auth.id_token, auth.user_email)
        except FirebaseServiceError as exc:
            logger.warning(
                "Buyer order history request failed",
                extra={
                    "event": "order_history_failed",
                    "operation": "load_buyer_orders",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            logger.exception(
                "Unexpected buyer order history failure",
                extra={
                    "event": "order_history_failed",
                    "operation": "load_buyer_orders",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Could not load your orders. Please try again.")
        finally:
            self.is_loading_orders = False

    async def refresh_my_orders(self) -> AsyncGenerator[Any, None]:
        """Refresh the buyer's order statuses from Firestore with toast confirmation."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "user":
            return

        self.is_loading_orders = True
        yield

        try:
            await self._load_orders_for_current_buyer(auth.id_token, auth.user_email)
            yield rx.toast.success("Order statuses refreshed.")
        except FirebaseServiceError as exc:
            logger.warning(
                "Buyer order history refresh failed",
                extra={
                    "event": "order_history_failed",
                    "operation": "refresh_buyer_orders",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            logger.exception(
                "Unexpected buyer order history refresh failure",
                extra={
                    "event": "order_history_failed",
                    "operation": "refresh_buyer_orders",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Could not refresh orders. Please try again.")
        finally:
            self.is_loading_orders = False

    # ------------------------------------------------------------------
    # Computed Vars
    # ------------------------------------------------------------------

    @rx.var
    def filtered_store_products(self) -> list[Product]:
        """Filter active storefront products by selected category and search query."""
        query = self.search_query.strip().lower()
        result: list[Product] = []
        for product in self.available_products:
            if product.is_archived:
                continue
            if self.selected_category != "All" and product.category != self.selected_category:
                continue
            if query:
                haystack = f"{product.name} {product.category} {product.description} {product.specs}".lower()
                if query not in haystack:
                    continue
            result.append(product)
        return result

    @rx.var
    def cart_total(self) -> float:
        """Compute total shopping cart cost in PHP."""
        return round(sum(item.subtotal for item in self.cart), 2)

    @rx.var
    def cart_total_formatted(self) -> str:
        """Format live cart total in Philippine Pesos (₱X,XXX.XX)."""
        return format_php(self.cart_total)

    @rx.var
    def cart_item_count(self) -> int:
        """Total quantity of units currently in the shopping cart."""
        return sum(item.qty for item in self.cart)

    @rx.var
    def cart_is_empty(self) -> bool:
        """Whether the shopping cart currently has zero items."""
        return len(self.cart) == 0

    @rx.var
    def cart_qty_map(self) -> dict[str, int]:
        """Lookup map of `product_id -> quantity in cart` for storefront cards."""
        return {item.product_id: item.qty for item in self.cart}

    @rx.var
    def my_orders_count(self) -> int:
        """Total number of orders placed by the signed-in buyer."""
        return len(self.my_orders)

    @rx.var
    def storefront_page_count(self) -> int:
        """Number of storefront pages for the filtered catalog."""
        return max(
            1,
            (len(self.filtered_store_products) + self.storefront_page_size - 1)
            // self.storefront_page_size,
        )

    @rx.var
    def paged_storefront_products(self) -> list[Product]:
        """Return only the filtered storefront records for the current page."""
        start = (max(1, self.storefront_page) - 1) * self.storefront_page_size
        return self.filtered_store_products[start:start + self.storefront_page_size]

    def next_storefront_page(self) -> None:
        self.storefront_page = min(
            self.storefront_page_count,
            self.storefront_page + 1,
        )

    def previous_storefront_page(self) -> None:
        self.storefront_page = max(1, self.storefront_page - 1)

    # ------------------------------------------------------------------
    # Internal Helpers
    # ------------------------------------------------------------------

    def _reconcile_cart_with_products(self) -> list[str]:
        """Clamp or drop cart items if live Firestore stock decreased or items were archived."""
        products_by_id = {p.id: p for p in self.available_products}
        updated_cart: list[CartItem] = []
        notices: list[str] = []

        for item in self.cart:
            live = products_by_id.get(item.product_id)
            if live is None or live.is_archived or live.stock <= 0:
                notices.append(
                    f"Removed '{item.name}' from cart because it is no longer in stock."
                )
                continue

            clamped_qty = min(item.qty, live.stock)
            if clamped_qty < item.qty:
                notices.append(
                    f"Adjusted '{live.name}' quantity to {clamped_qty} due to updated stock."
                )
            updated_cart.append(
                CartItem(
                    product_id=live.id,
                    name=live.name,
                    category=live.category,
                    image_url=live.image_url,
                    price=live.price,
                    qty=clamped_qty,
                    max_stock=live.stock,
                )
            )

        self.cart = updated_cart
        if self.selected_product.id and self.selected_product.id in products_by_id:
            self.selected_product = products_by_id[self.selected_product.id]
        return notices

    def _find_product(self, product_id: str) -> Product | None:
        for product in self.available_products:
            if product.id == product_id:
                return product
        return None

    # ------------------------------------------------------------------
    # Storefront Loading & Cart Operations
    # ------------------------------------------------------------------

    async def load_storefront(self) -> AsyncGenerator[Any, None]:
        """Fetch non-archived products from Firestore and reconcile cart quantities."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "user":
            return

        self.is_loading = True
        yield

        try:
            raw_products, raw_orders = await asyncio.gather(
                firebase_service.list_products(
                    id_token=auth.id_token,
                    include_archived=False,
                ),
                firebase_service.list_orders(id_token=auth.id_token),
            )
            self.available_products = [_parse_active_product(doc) for doc in raw_products]
            email_lower = auth.user_email.strip().lower()
            self.my_orders = [
                _parse_buyer_order(doc)
                for doc in raw_orders
                if str(doc.get("user_email", "")).strip().lower() == email_lower
            ]
            self.last_seen_version = firebase_service.get_sync_version()
            self.last_remote_sync_ts = time.monotonic()
            notices = self._reconcile_cart_with_products()
            for msg in notices:
                yield rx.toast.warning(msg)
        except FirebaseServiceError as exc:
            logger.warning(
                "Storefront load failed",
                extra={
                    "event": "storefront_load_failed",
                    "operation": "load_storefront",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            logger.exception(
                "Unexpected storefront load failure",
                extra={
                    "event": "storefront_load_failed",
                    "operation": "load_storefront",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Failed to load products. Please try again.")
        finally:
            self.is_loading = False

    @rx.event(background=True)
    async def poll_storefront_updates(self, _tick: str = "") -> None:
        """Quota-safe, lock-free live auto-refresh for Buyer products and order statuses.

        - Checks in-memory `_SYNC_VERSION` every 2.5s (0 Firestore reads when idle).
        - Whenever Admin adds/edits/archives/deletes a product or updates an order
          status (`Packing` -> `On Transit` -> `Delivered`), immediately refreshes
          the buyer's catalog, cart limits, detail modal, and tracked orders from
          the warm cache (0 extra Firestore reads).
        - Falls back to a gentle remote Firestore refresh every 120s to catch any
          external edits while protecting Firebase Spark free-tier quotas.
        """
        async with self:
            if (
                self.is_syncing
                or self.is_checking_out
                or time.monotonic() < self._sync_retry_after
            ):
                return
            auth = await self.get_state(AuthState)
            if not auth.is_authenticated or auth.role != "user":
                return

            current_version = firebase_service.get_sync_version()
            version_changed = current_version != self.last_seen_version
            remote_due = (time.monotonic() - self.last_remote_sync_ts) >= 120.0

            if not version_changed and not remote_due:
                return

            token = auth.id_token
            user_email = auth.user_email.strip().lower()
            self.is_syncing = True
            self.sync_status = "syncing"
            self.last_sync_attempt_at = utc_timestamp()
            operation_id = uuid4().hex[:12]
            started_at = time.monotonic()
            attempt = self._sync_consecutive_failures + 1

        try:
            did_remote_fetch = False
            if version_changed and not remote_due:
                cached_active = firebase_service.get_cached_products(include_archived=False)
                cached_orders = firebase_service.get_cached_orders()
                if cached_active is not None and cached_orders is not None:
                    raw_products = cached_active
                    raw_orders = cached_orders
                else:
                    raw_products, raw_orders = await asyncio.gather(
                        firebase_service.list_products(
                            id_token=token,
                            include_archived=False,
                        ),
                        firebase_service.list_orders(id_token=token),
                    )
                    did_remote_fetch = True
            else:
                raw_products, raw_orders = await asyncio.gather(
                    firebase_service.list_products(
                        id_token=token,
                        include_archived=False,
                    ),
                    firebase_service.list_orders(id_token=token),
                )
                did_remote_fetch = True

            parsed_products = [_parse_active_product(doc) for doc in raw_products]
            parsed_my_orders = [
                _parse_buyer_order(doc)
                for doc in raw_orders
                if str(doc.get("user_email", "")).strip().lower() == user_email
            ]
            latest_version = firebase_service.get_sync_version()
            now_mono = time.monotonic()

            async with self:
                self.available_products = parsed_products
                self.my_orders = parsed_my_orders
                self._reconcile_cart_with_products()
                self.last_seen_version = latest_version
                if did_remote_fetch:
                    self.last_remote_sync_ts = now_mono
                self.last_sync_success_at = utc_timestamp()
                self.sync_success_count += 1
                self.sync_status = "healthy"
                self.last_sync_error = ""
                self._sync_consecutive_failures = 0
                self._sync_retry_after = 0.0
                success_count = self.sync_success_count
                failure_count = self.sync_failure_count
            logger.info(
                "Storefront synchronization completed",
                extra={
                    "event": "sync_succeeded",
                    "operation": "storefront_sync",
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
                "Storefront synchronization failed; the recurring poll will retry",
                extra={
                    "event": "sync_failed",
                    "operation": "storefront_sync",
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

    def add_to_cart(self, product: Product) -> Any:
        """Add an active in-stock product to cart, enforcing available stock limits."""
        prod = Product.model_validate(product) if isinstance(product, dict) else product
        live = self._find_product(prod.id) or prod

        if live.is_archived or live.stock <= 0:
            return rx.toast.warning(f"'{live.name}' is currently out of stock.")

        updated_cart: list[CartItem] = []
        found = False

        for item in self.cart:
            if item.product_id == live.id:
                found = True
                if item.qty + 1 > live.stock:
                    return rx.toast.warning(
                        f"Cannot add more '{live.name}'. Only {live.stock} unit(s) available."
                    )
                updated_cart.append(
                    CartItem(
                        product_id=live.id,
                        name=live.name,
                        category=live.category,
                        image_url=live.image_url,
                        price=live.price,
                        qty=item.qty + 1,
                        max_stock=live.stock,
                    )
                )
            else:
                updated_cart.append(item)

        if not found:
            updated_cart.append(
                CartItem(
                    product_id=live.id,
                    name=live.name,
                    category=live.category,
                    image_url=live.image_url,
                    price=live.price,
                    qty=1,
                    max_stock=live.stock,
                )
            )

        self.cart = updated_cart
        return rx.toast.success(f"Added '{live.name}' to cart.")

    def increment_qty(self, product_id: str) -> Any:
        """Increase item quantity in cart while strictly blocking overflow above stock."""
        live = self._find_product(product_id)
        updated_cart: list[CartItem] = []

        for item in self.cart:
            if item.product_id == product_id:
                max_available = live.stock if live is not None else item.max_stock
                if item.qty + 1 > max_available:
                    return rx.toast.warning(
                        f"Maximum available stock reached for '{item.name}' ({max_available})."
                    )
                updated_cart.append(
                    CartItem(
                        product_id=item.product_id,
                        name=live.name if live is not None else item.name,
                        category=live.category if live is not None else item.category,
                        image_url=live.image_url if live is not None else item.image_url,
                        price=live.price if live is not None else item.price,
                        qty=item.qty + 1,
                        max_stock=max_available,
                    )
                )
            else:
                updated_cart.append(item)

        self.cart = updated_cart
        return None

    def decrement_qty(self, product_id: str) -> Any:
        """Decrease item quantity in cart, removing the item if quantity reaches 0."""
        updated_cart: list[CartItem] = []
        removed_name = ""

        for item in self.cart:
            if item.product_id == product_id:
                if item.qty <= 1:
                    removed_name = item.name
                    continue
                updated_cart.append(
                    CartItem(
                        product_id=item.product_id,
                        name=item.name,
                        category=item.category,
                        image_url=item.image_url,
                        price=item.price,
                        qty=item.qty - 1,
                        max_stock=item.max_stock,
                    )
                )
            else:
                updated_cart.append(item)

        self.cart = updated_cart
        if removed_name:
            return rx.toast.info(f"Removed '{removed_name}' from cart.")
        return None

    def remove_from_cart(self, product_id: str) -> Any:
        """Remove a product line completely from the shopping cart."""
        removed_name = ""
        remaining: list[CartItem] = []
        for item in self.cart:
            if item.product_id == product_id:
                removed_name = item.name
            else:
                remaining.append(item)

        self.cart = remaining
        if removed_name:
            return rx.toast.info(f"Removed '{removed_name}' from cart.")
        return None

    def clear_cart(self) -> Any:
        """Remove all items from the shopping cart."""
        if not self.cart:
            return None
        self.cart = []
        return rx.toast.info("Shopping cart cleared.")

    async def checkout(self) -> AsyncGenerator[Any, None]:
        """Validate live Firestore stock, deduct inventory, record order, and reset cart."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated or auth.role != "user":
            yield rx.toast.error("Please sign in as a shopper to complete checkout.")
            return

        if not self.cart:
            yield rx.toast.warning("Your shopping cart is empty.")
            return

        self.is_checking_out = True
        self.last_order_confirmation = ""
        yield

        checkout_items = [item.to_checkout_dict() for item in self.cart]
        purchased_count = sum(item.qty for item in self.cart)

        try:
            created_order = await firebase_service.process_checkout(
                user_email=auth.user_email,
                cart_items=checkout_items,
                id_token=auth.id_token,
            )

            order_id = str(created_order.get("id", ""))
            order_total = float(created_order.get("total_amount", self.cart_total))
            formatted_total = format_php(order_total)

            self.cart = []
            # Prepend newly created order so Track Orders reflects it immediately.
            parsed_new_order = _parse_buyer_order(created_order)
            self.my_orders = [parsed_new_order, *self.my_orders]

            cached_active = firebase_service.get_cached_products(include_archived=False)
            if cached_active is not None:
                self.available_products = [
                    _parse_active_product(doc) for doc in cached_active
                ]
            else:
                raw_products = await firebase_service.list_products(
                    id_token=auth.id_token,
                    include_archived=False,
                )
                self.available_products = [
                    _parse_active_product(doc) for doc in raw_products
                ]

            if self.selected_product.id:
                refreshed = self._find_product(self.selected_product.id)
                if refreshed is not None:
                    self.selected_product = refreshed

            self.last_seen_version = firebase_service.get_sync_version()

            short_id = order_id[:8].upper() if order_id else "CONFIRMED"
            self.last_order_confirmation = (
                f"Order #{short_id} confirmed — {purchased_count} item(s) totaling {formatted_total}. "
                "Track live delivery updates anytime via Track Orders."
            )
            yield rx.toast.success(
                f"Order #{short_id} placed successfully! Total: {formatted_total}"
            )
        except ValueError as exc:
            try:
                raw_products = await firebase_service.list_products(
                    id_token=auth.id_token,
                    include_archived=False,
                )
                self.available_products = [_parse_active_product(doc) for doc in raw_products]
                self._reconcile_cart_with_products()
            except Exception:
                logger.exception(
                    "Failed to refresh storefront after a rejected checkout",
                    extra={
                        "event": "checkout_recovery_failed",
                        "operation": "refresh_after_checkout_rejection",
                    },
                )
            yield rx.toast.error(str(exc))
        except FirebaseServiceError as exc:
            logger.warning(
                "Checkout failed",
                extra={
                    "event": "checkout_failed",
                    "operation": "checkout",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error(str(exc))
        except Exception as exc:
            logger.exception(
                "Unexpected checkout failure",
                extra={
                    "event": "checkout_failed",
                    "operation": "checkout",
                    "error_type": type(exc).__name__,
                },
            )
            yield rx.toast.error("Checkout failed. Please try again.")
        finally:
            self.is_checking_out = False

    def clear_state(self) -> None:
        """Reset all storefront, order tracker, and cart state variables on logout."""
        self.available_products = []
        self.cart = []
        self.my_orders = []
        self.selected_category = "All"
        self.search_query = ""
        self.storefront_page = 1
        self.is_loading = False
        self.is_checking_out = False
        self.last_order_confirmation = ""
        self.is_product_modal_open = False
        self.selected_product = _EMPTY_PRODUCT
        self.is_orders_modal_open = False
        self.is_loading_orders = False
        self.is_syncing = False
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
