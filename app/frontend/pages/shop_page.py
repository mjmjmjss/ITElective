"""User Tech & PC Parts Storefront, Product Details Popup, Order Tracker, and Cart (`/shop`)."""

from __future__ import annotations

import reflex as rx

from app.frontend.components.navbar import navbar
from app.frontend.components.stock_badge import stock_badge
from app.backend.models.models import CartItem, Order, OrderItem, Product, STOREFRONT_CATEGORIES
from app.backend.states.auth_state import AuthState
from app.backend.states.cart_state import CartState


def _product_card_image(product: Product) -> rx.Component:
    """Render an appealing product picture banner or clean hardware fallback."""
    return rx.cond(
        product.image_url != "",
        rx.center(
            rx.image(
                src=product.image_url,
                max_height="168px",
                max_width="100%",
                object_fit="contain",
                border_radius="8px",
            ),
            width="100%",
            height=rx.breakpoints(initial="160px", sm="184px"),
            padding="8px",
            overflow="hidden",
            border_radius="10px",
            background="#ffffff",
            border="1px solid #e2e8f0",
        ),
        rx.center(
            rx.vstack(
                rx.box(
                    rx.icon("cpu", size=28, color="#059669"),
                    padding="12px",
                    border_radius="14px",
                    background="rgba(16, 185, 129, 0.12)",
                ),
                rx.text(
                    product.category,
                    font_size="0.75rem",
                    font_weight="600",
                    color="#475569",
                ),
                spacing="2",
                align="center",
            ),
            width="100%",
            height="184px",
            border_radius="10px",
            background="linear-gradient(135deg, #f8fafc 0%, #ecfdf5 100%)",
            border="1px solid #e2e8f0",
        ),
    )


def _product_card(product: Product) -> rx.Component:
    """Render a storefront PC part card; clicking its body opens the full details popup."""
    return rx.card(
        rx.vstack(
            # Clickable top region opens full Product Details Popup Card
            rx.vstack(
                _product_card_image(product),
                rx.hstack(
                    rx.badge(product.category, color_scheme="gray", variant="surface", radius="medium"),
                    rx.spacer(),
                    stock_badge(product.stock),
                    width="100%",
                    align="center",
                    wrap="wrap",
                    gap="8px",
                ),
                rx.vstack(
                    rx.heading(product.name, size="4", color="#0f172a"),
                    rx.text(
                        product.description,
                        font_size="0.82rem",
                        color="#64748b",
                        style={
                            "display": "-webkit-box",
                            "-webkit-line-clamp": "2",
                            "-webkit-box-orient": "vertical",
                            "overflow": "hidden",
                        },
                        min_height="38px",
                    ),
                    rx.hstack(
                        rx.icon("eye", size=13, color="#059669"),
                        rx.text(
                            "Click to view full specs & details",
                            font_size="0.75rem",
                            font_weight="600",
                            color="#059669",
                        ),
                        spacing="1",
                        align="center",
                    ),
                    spacing="1",
                    align="start",
                    width="100%",
                ),
                spacing="3",
                width="100%",
                cursor="pointer",
                on_click=CartState.open_product_modal(product),
            ),
            rx.divider(margin_y="2px"),
            # Separate footer bar for price & Add to Cart action
            rx.hstack(
                rx.vstack(
                    rx.text(
                        product.price_formatted,
                        font_size="1.15rem",
                        font_weight="700",
                        color="#059669",
                    ),
                    rx.text(
                        product.stock,
                        " available",
                        font_size="0.78rem",
                        color=rx.cond(product.stock <= 0, "#dc2626", "#475569"),
                        font_weight="500",
                    ),
                    spacing="0",
                    align="start",
                ),
                rx.spacer(),
                rx.button(
                    rx.icon("shopping_cart", size=15),
                    rx.cond(product.stock <= 0, "Out of Stock", "Add to Cart"),
                    on_click=CartState.add_to_cart(product),
                    disabled=product.stock <= 0,
                    color_scheme="green",
                    size="2",
                    cursor=rx.cond(product.stock <= 0, "not-allowed", "pointer"),
                ),
                width="100%",
                align="center",
                wrap="wrap",
                gap="8px",
            ),
            spacing="3",
            width="100%",
            height="100%",
            justify="between",
        ),
        size="3",
        padding=rx.breakpoints(initial="12px", sm="14px", md="16px"),
        background="white",
        border="1px solid #e2e8f0",
        _hover={"border_color": "#6ee7b7", "box_shadow": "0 8px 22px rgba(5, 150, 105, 0.10)"},
        transition="all 0.15s ease",
    )


def _product_detail_modal() -> rx.Component:
    """Popup card modal displaying product image, separate Description box, and Technical Specs box."""
    return rx.dialog.root(
        rx.dialog.content(
            rx.vstack(
                # Large product image or fallback banner
                rx.cond(
                    CartState.selected_product.image_url != "",
                    rx.center(
                        rx.image(
                            src=CartState.selected_product.image_url,
                            max_height="250px",
                            max_width="100%",
                            object_fit="contain",
                            border_radius="10px",
                        ),
                        width="100%",
                        padding="14px",
                        border_radius="12px",
                        background="#ffffff",
                        border="1px solid #e2e8f0",
                    ),
                    rx.center(
                        rx.vstack(
                            rx.box(
                                rx.icon("cpu", size=38, color="#059669"),
                                padding="16px",
                                border_radius="16px",
                                background="rgba(16, 185, 129, 0.12)",
                            ),
                            rx.text(
                                "No product image uploaded",
                                font_size="0.8rem",
                                color="#64748b",
                            ),
                            spacing="2",
                            align="center",
                        ),
                        width="100%",
                        height="190px",
                        border_radius="12px",
                        background="linear-gradient(135deg, #f8fafc 0%, #ecfdf5 100%)",
                        border="1px solid #e2e8f0",
                    ),
                ),
                # Category & dynamic stock badge
                rx.hstack(
                    rx.badge(
                        CartState.selected_product.category,
                        color_scheme="gray",
                        variant="surface",
                        size="2",
                    ),
                    stock_badge(CartState.selected_product.stock),
                    rx.spacer(),
                    rx.text(
                        CartState.selected_product.stock,
                        " unit(s) in stock",
                        font_size="0.82rem",
                        font_weight="600",
                        color=rx.cond(
                            CartState.selected_product.stock <= 0,
                            "#dc2626",
                            "#475569",
                        ),
                    ),
                    width="100%",
                    align="center",
                    wrap="wrap",
                    gap="8px",
                ),
                # Title & PHP Price
                rx.vstack(
                    rx.dialog.title(
                        CartState.selected_product.name,
                        margin="0",
                    ),
                    rx.text(
                        CartState.selected_product.price_formatted,
                        font_size="1.5rem",
                        font_weight="800",
                        color="#059669",
                    ),
                    spacing="1",
                    align="start",
                    width="100%",
                ),
                rx.divider(),
                # Box 1: Separate Product Description
                rx.vstack(
                    rx.text(
                        "Product Description",
                        font_size="0.86rem",
                        font_weight="700",
                        color="#0f172a",
                    ),
                    rx.box(
                        rx.cond(
                            CartState.selected_product.description != "",
                            rx.text(
                                CartState.selected_product.description,
                                font_size="0.88rem",
                                color="#334155",
                                white_space="pre-wrap",
                                line_height="1.55",
                            ),
                            rx.text(
                                "No description available for this product.",
                                font_size="0.84rem",
                                color="#94a3b8",
                            ),
                        ),
                        width="100%",
                        padding="11px 14px",
                        border_radius="10px",
                        background="#f8fafc",
                        border="1px solid #e2e8f0",
                    ),
                    spacing="1",
                    align="start",
                    width="100%",
                ),
                # Box 2: Separate Technical Specifications
                rx.vstack(
                    rx.hstack(
                        rx.icon("cpu", size=14, color="#059669"),
                        rx.text(
                            "Technical Specifications",
                            font_size="0.86rem",
                            font_weight="700",
                            color="#0f172a",
                        ),
                        spacing="2",
                        align="center",
                    ),
                    rx.box(
                        rx.cond(
                            CartState.selected_product.specs != "",
                            rx.text(
                                CartState.selected_product.specs,
                                font_size="0.86rem",
                                color="#1e293b",
                                white_space="pre-wrap",
                                line_height="1.6",
                                font_family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace",
                            ),
                            rx.text(
                                "No technical specifications listed yet.",
                                font_size="0.84rem",
                                color="#94a3b8",
                            ),
                        ),
                        width="100%",
                        padding="12px 14px",
                        border_radius="10px",
                        background="#f0fdf4",
                        border="1px solid #bbf7d0",
                        max_height="190px",
                        overflow_y="auto",
                    ),
                    spacing="1",
                    align="start",
                    width="100%",
                ),
                # Action Footer
                rx.hstack(
                    rx.dialog.close(
                        rx.button(
                            "Close",
                            variant="soft",
                            color_scheme="gray",
                            size="3",
                            cursor="pointer",
                        )
                    ),
                    rx.button(
                        rx.icon("shopping_cart", size=16),
                        rx.cond(
                            CartState.selected_product.stock <= 0,
                            "Out of Stock",
                            "Add to Cart",
                        ),
                        on_click=CartState.add_selected_product_to_cart,
                        disabled=CartState.selected_product.stock <= 0,
                        color_scheme="green",
                        size="3",
                        cursor=rx.cond(
                            CartState.selected_product.stock <= 0,
                            "not-allowed",
                            "pointer",
                        ),
                    ),
                    justify="end",
                    spacing="3",
                    width="100%",
                    margin_top="4px",
                ),
                spacing="4",
                width="100%",
            ),
            max_width="580px",
        ),
        open=CartState.is_product_modal_open,
        on_open_change=CartState.set_is_product_modal_open,
    )


def _buyer_order_status_badge(status: rx.Var[str]) -> rx.Component:
    """Render a color-coded status badge for buyer order tracking."""
    return rx.cond(
        status == "Delivered",
        rx.badge(
            rx.icon("check", size=12),
            "Delivered",
            color_scheme="green",
            variant="solid",
            radius="full",
            size="2",
        ),
        rx.cond(
            status == "On Transit",
            rx.badge(
                rx.icon("truck", size=12),
                "On Transit",
                color_scheme="blue",
                variant="solid",
                radius="full",
                size="2",
            ),
            rx.badge(
                rx.icon("package", size=12),
                "Packing",
                color_scheme="amber",
                variant="solid",
                radius="full",
                size="2",
            ),
        ),
    )


def _order_progress_tracker(status: rx.Var[str]) -> rx.Component:
    """Visual 3-step fulfillment progress bar: Packing -> On Transit -> Delivered."""
    is_transit_or_done = (status == "On Transit") | (status == "Delivered")
    is_delivered = status == "Delivered"

    return rx.hstack(
        # Step 1: Packing
        rx.vstack(
            rx.center(
                rx.icon("package", size=14, color="white"),
                width="28px",
                height="28px",
                border_radius="999px",
                background="#059669",
            ),
            rx.text("Packing", font_size="0.72rem", font_weight="600", color="#047857"),
            spacing="1",
            align="center",
        ),
        rx.box(
            flex="1",
            height="3px",
            border_radius="999px",
            background=rx.cond(is_transit_or_done, "#059669", "#e2e8f0"),
            margin_bottom="18px",
        ),
        # Step 2: On Transit
        rx.vstack(
            rx.center(
                rx.icon(
                    "truck",
                    size=14,
                    color=rx.cond(is_transit_or_done, "white", "#94a3b8"),
                ),
                width="28px",
                height="28px",
                border_radius="999px",
                background=rx.cond(is_transit_or_done, "#2563eb", "#e2e8f0"),
            ),
            rx.text(
                "On Transit",
                font_size="0.72rem",
                font_weight="600",
                color=rx.cond(is_transit_or_done, "#1d4ed8", "#94a3b8"),
            ),
            spacing="1",
            align="center",
        ),
        rx.box(
            flex="1",
            height="3px",
            border_radius="999px",
            background=rx.cond(is_delivered, "#059669", "#e2e8f0"),
            margin_bottom="18px",
        ),
        # Step 3: Delivered
        rx.vstack(
            rx.center(
                rx.icon(
                    "check",
                    size=14,
                    color=rx.cond(is_delivered, "white", "#94a3b8"),
                ),
                width="28px",
                height="28px",
                border_radius="999px",
                background=rx.cond(is_delivered, "#059669", "#e2e8f0"),
            ),
            rx.text(
                "Delivered",
                font_size="0.72rem",
                font_weight="600",
                color=rx.cond(is_delivered, "#047857", "#94a3b8"),
            ),
            spacing="1",
            align="center",
        ),
        width="100%",
        align="center",
        spacing="2",
        padding_y="4px",
    )


def _render_buyer_order_item_chip(item: OrderItem) -> rx.Component:
    """Compact line-item pill inside a buyer's order card."""
    return rx.badge(
        item.qty,
        "× ",
        item.name,
        " (",
        item.subtotal_formatted,
        ")",
        color_scheme="gray",
        variant="soft",
        size="1",
    )


def _render_buyer_order_card(order: Order) -> rx.Component:
    """Render a single tracked order card for the signed-in buyer."""
    return rx.box(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.text(
                        "Order ID: ",
                        order.id,
                        font_size="0.82rem",
                        font_weight="700",
                        color="#0f172a",
                    ),
                    rx.text(
                        order.created_at_formatted,
                        font_size="0.74rem",
                        color="#64748b",
                    ),
                    spacing="0",
                    align="start",
                ),
                rx.spacer(),
                _buyer_order_status_badge(order.status),
                width="100%",
                align="center",
            ),
            _order_progress_tracker(order.status),
            rx.divider(),
            rx.flex(
                rx.foreach(order.line_items, _render_buyer_order_item_chip),
                wrap="wrap",
                gap="6px",
                width="100%",
            ),
            rx.hstack(
                rx.text(
                    order.item_count,
                    " item(s)",
                    font_size="0.78rem",
                    color="#64748b",
                ),
                rx.spacer(),
                rx.text(
                    "Total: ",
                    order.total_formatted,
                    font_size="0.95rem",
                    font_weight="800",
                    color="#059669",
                ),
                width="100%",
                align="center",
            ),
            spacing="3",
            width="100%",
        ),
        padding="14px",
        border_radius="12px",
        background="#f8fafc",
        border="1px solid #e2e8f0",
        width="100%",
    )


def _my_orders_modal() -> rx.Component:
    """Modal dialog showing the buyer's placed orders and live delivery status."""
    return rx.dialog.root(
        rx.dialog.content(
            rx.vstack(
                rx.hstack(
                    rx.hstack(
                        rx.icon("truck", size=20, color="#2563eb"),
                        rx.dialog.title("My Orders & Delivery Status", margin="0"),
                        spacing="2",
                        align="center",
                    ),
                    rx.spacer(),
                    rx.button(
                        rx.icon("refresh_cw", size=14),
                        "Refresh Status",
                        on_click=CartState.refresh_my_orders,
                        variant="soft",
                        color_scheme="blue",
                        size="2",
                        loading=CartState.is_loading_orders,
                        cursor="pointer",
                    ),
                    width="100%",
                    align="center",
                    wrap="wrap",
                    gap="8px",
                ),
                rx.dialog.description(
                    "Track your orders in real time as the store packs and ships your PC parts.",
                    margin="0",
                ),
                rx.cond(
                    CartState.is_loading_orders,
                    rx.center(
                        rx.vstack(
                            rx.spinner(size="3", color="green"),
                            rx.text("Loading your orders...", font_size="0.85rem", color="#64748b"),
                            spacing="2",
                            align="center",
                            padding_y="32px",
                        ),
                        width="100%",
                    ),
                    rx.cond(
                        CartState.my_orders.length() > 0,
                        rx.vstack(
                            rx.foreach(CartState.my_orders, _render_buyer_order_card),
                            spacing="3",
                            width="100%",
                            max_height="440px",
                            overflow_y="auto",
                            padding_right="4px",
                        ),
                        rx.center(
                            rx.vstack(
                                rx.icon("package", size=34, color="#94a3b8"),
                                rx.text(
                                    "You haven't placed any orders yet.",
                                    font_weight="600",
                                    color="#334155",
                                ),
                                rx.text(
                                    "Once you check out, your orders and delivery progress will appear here.",
                                    font_size="0.84rem",
                                    color="#64748b",
                                    text_align="center",
                                ),
                                spacing="2",
                                align="center",
                                padding_y="32px",
                            ),
                            width="100%",
                        ),
                    ),
                ),
                rx.hstack(
                    rx.dialog.close(
                        rx.button(
                            "Close",
                            variant="soft",
                            color_scheme="gray",
                            size="2",
                            cursor="pointer",
                        )
                    ),
                    justify="end",
                    width="100%",
                ),
                spacing="4",
                width="100%",
            ),
            max_width="640px",
        ),
        open=CartState.is_orders_modal_open,
        on_open_change=CartState.set_is_orders_modal_open,
    )


def _cart_item_row(item: CartItem) -> rx.Component:
    """Render a line item inside the shopping cart sidebar with optional thumbnail."""
    return rx.box(
        rx.vstack(
            rx.hstack(
                rx.cond(
                    item.image_url != "",
                    rx.image(
                        src=item.image_url,
                        width="40px",
                        height="40px",
                        object_fit="contain",
                        border_radius="6px",
                        border="1px solid #e2e8f0",
                        background="white",
                        padding="2px",
                        flex_shrink="0",
                    ),
                    rx.fragment(),
                ),
                rx.vstack(
                    rx.text(item.name, font_weight="600", font_size="0.88rem", color="#0f172a"),
                    rx.text(
                        item.price_formatted,
                        " each • Max stock: ",
                        item.max_stock,
                        font_size="0.75rem",
                        color="#64748b",
                    ),
                    spacing="0",
                    align="start",
                ),
                rx.spacer(),
                rx.icon_button(
                    rx.icon("trash_2", size=14),
                    on_click=CartState.remove_from_cart(item.product_id),
                    variant="ghost",
                    color_scheme="red",
                    size="1",
                    cursor="pointer",
                    aria_label="Remove from cart",
                ),
                width="100%",
                align="start",
                spacing="2",
            ),
            rx.hstack(
                rx.hstack(
                    rx.icon_button(
                        rx.icon("minus", size=13),
                        on_click=CartState.decrement_qty(item.product_id),
                        variant="soft",
                        color_scheme="gray",
                        size="1",
                        cursor="pointer",
                        aria_label="Decrease quantity",
                    ),
                    rx.text(
                        item.qty,
                        font_weight="700",
                        font_size="0.88rem",
                        min_width="24px",
                        text_align="center",
                    ),
                    rx.icon_button(
                        rx.icon("plus", size=13),
                        on_click=CartState.increment_qty(item.product_id),
                        disabled=item.qty >= item.max_stock,
                        variant="soft",
                        color_scheme="green",
                        size="1",
                        cursor=rx.cond(item.qty >= item.max_stock, "not-allowed", "pointer"),
                        aria_label="Increase quantity",
                    ),
                    spacing="2",
                    align="center",
                ),
                rx.spacer(),
                rx.text(
                    item.subtotal_formatted,
                    font_weight="700",
                    font_size="0.92rem",
                    color="#059669",
                ),
                width="100%",
                align="center",
            ),
            spacing="2",
            width="100%",
        ),
        padding="12px",
        border_radius="10px",
        background="#f8fafc",
        border="1px solid #e2e8f0",
        width="100%",
    )


def _shopping_cart_panel() -> rx.Component:
    """Interactive Shopping Cart sidebar with live PHP total and stock-validated checkout."""
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.hstack(
                    rx.icon("shopping_cart", size=18, color="#059669"),
                    rx.heading("Shopping Cart", size="4", color="#0f172a"),
                    spacing="2",
                    align="center",
                ),
                rx.spacer(),
                rx.badge(
                    CartState.cart_item_count,
                    " item(s)",
                    color_scheme="green",
                    variant="soft",
                    radius="full",
                ),
                width="100%",
                align="center",
            ),
            rx.divider(),
            rx.cond(
                CartState.cart_is_empty,
                rx.center(
                    rx.vstack(
                        rx.icon("shopping_cart", size=32, color="#cbd5e1"),
                        rx.text("Your cart is empty", font_weight="600", color="#475569"),
                        rx.text(
                            "Add in-stock PC parts from the catalog to begin checkout.",
                            font_size="0.8rem",
                            color="#94a3b8",
                            text_align="center",
                        ),
                        spacing="2",
                        align="center",
                        padding_y="32px",
                    ),
                    width="100%",
                ),
                rx.vstack(
                    rx.foreach(CartState.cart, _cart_item_row),
                    spacing="3",
                    width="100%",
                    max_height="420px",
                    overflow_y="auto",
                ),
            ),
            rx.divider(),
            rx.hstack(
                rx.text("Total Cost", font_size="0.95rem", font_weight="600", color="#334155"),
                rx.spacer(),
                rx.text(
                    CartState.cart_total_formatted,
                    font_size="1.25rem",
                    font_weight="800",
                    color="#059669",
                ),
                width="100%",
                align="center",
            ),
            rx.button(
                rx.icon("check", size=16),
                "Checkout Now",
                on_click=CartState.checkout,
                disabled=CartState.cart_is_empty | CartState.is_checking_out,
                loading=CartState.is_checking_out,
                color_scheme="green",
                size="3",
                width="100%",
                cursor=rx.cond(CartState.cart_is_empty, "not-allowed", "pointer"),
            ),
            rx.cond(
                ~CartState.cart_is_empty,
                rx.button(
                    "Clear Cart",
                    on_click=CartState.clear_cart,
                    variant="ghost",
                    color_scheme="gray",
                    size="1",
                    width="100%",
                    cursor="pointer",
                ),
                rx.fragment(),
            ),
            spacing="3",
            width="100%",
        ),
        size="3",
        width="100%",
        background="white",
        border="1px solid #e2e8f0",
        box_shadow="0 8px 24px rgba(15, 23, 42, 0.05)",
        position=rx.breakpoints(initial="static", lg="sticky"),
        top="84px",
    )


def _storefront_content() -> rx.Component:
    """Full Shopper Storefront rendered only after user role verification."""
    return rx.box(
        navbar(),
        _product_detail_modal(),
        _my_orders_modal(),
        rx.vstack(
            # Order Confirmation Banner (with direct Track Orders shortcut)
            rx.cond(
                CartState.last_order_confirmation != "",
                rx.box(
                    rx.hstack(
                        rx.icon("check", size=18, color="#047857"),
                        rx.text(
                            CartState.last_order_confirmation,
                            font_size="0.9rem",
                            font_weight="600",
                            color="#065f46",
                        ),
                        rx.spacer(),
                        rx.button(
                            rx.icon("truck", size=14),
                            "Track Order",
                            on_click=CartState.open_my_orders_modal,
                            size="1",
                            color_scheme="green",
                            variant="solid",
                            cursor="pointer",
                        ),
                        rx.icon_button(
                            rx.icon("x", size=14),
                            on_click=CartState.dismiss_confirmation,
                            variant="ghost",
                            color_scheme="green",
                            size="1",
                            cursor="pointer",
                            aria_label="Dismiss confirmation",
                        ),
                        width="100%",
                        align="center",
                        spacing="3",
                        wrap="wrap",
                    ),
                    width="100%",
                    padding="14px 16px",
                    border_radius="12px",
                    background="#ecfdf5",
                    border="1px solid #6ee7b7",
                ),
                rx.fragment(),
            ),
            # Storefront Header + Search + Category Filter Dropdown + Refresh
            rx.flex(
                rx.vstack(
                    rx.heading("PC Parts Storefront", size="6", color="#0f172a"),
                    rx.text(
                        "Browse hardware components priced in Philippine Pesos (₱). Click any product for full specs.",
                        font_size="0.9rem",
                        color="#64748b",
                    ),
                    spacing="1",
                    align="start",
                ),
                rx.spacer(),
                rx.hstack(
                    # Quota-safe live auto-sync indicator for Buyer catalog & order statuses
                    rx.hstack(
                        rx.box(
                            width="8px",
                            height="8px",
                            border_radius="999px",
                            background="#10b981",
                        ),
                        rx.text(
                            "Live Sync",
                            font_size="0.76rem",
                            font_weight="600",
                            color="#047857",
                        ),
                        rx.moment(
                            interval=2500,
                            on_change=CartState.poll_storefront_updates,
                            format="HH:mm:ss",
                            font_size="0.76rem",
                            color="#475569",
                        ),
                        spacing="2",
                        align="center",
                        padding_x="10px",
                        padding_y="5px",
                        border_radius="999px",
                        background="#ecfdf5",
                        border="1px solid #a7f3d0",
                    ),
                    rx.debounce_input(
                        rx.input(
                            value=CartState.search_query,
                            on_change=CartState.set_search_query,
                            placeholder="Search products...",
                            size="2",
                            width=rx.breakpoints(initial="100%", sm="220px"),
                        ),
                        debounce_timeout=200,
                    ),
                    rx.hstack(
                        rx.icon("filter", size=15, color="#475569"),
                        rx.select(
                            STOREFRONT_CATEGORIES,
                            value=CartState.selected_category,
                            on_change=CartState.set_selected_category,
                            size="2",
                            width=rx.breakpoints(initial="100%", sm="165px"),
                        ),
                        spacing="2",
                        align="center",
                        width=rx.breakpoints(initial="100%", sm="auto"),
                    ),
                    rx.button(
                        rx.icon("refresh_cw", size=15),
                        "Refresh Stock",
                        on_click=CartState.load_storefront,
                        variant="outline",
                        color_scheme="green",
                        size="2",
                        loading=CartState.is_loading,
                        cursor="pointer",
                        width=rx.breakpoints(initial="100%", sm="auto"),
                    ),
                    spacing="3",
                    align="center",
                    wrap="wrap",
                    width=rx.breakpoints(initial="100%", lg="auto"),
                    justify=rx.breakpoints(initial="start", lg="end"),
                ),
                width="100%",
                align="center",
                wrap="wrap",
                gap="12px",
            ),
            # Main Split Layout: Catalog Grid + Shopping Cart Sidebar
            rx.flex(
                # Product Catalog Grid
                rx.box(
                    rx.cond(
                        CartState.filtered_store_products.length() > 0,
                        rx.vstack(
                            rx.grid(
                                rx.foreach(CartState.paged_storefront_products, _product_card),
                                columns=rx.breakpoints(initial="1", sm="2", xl="3"),
                                spacing="4",
                                width="100%",
                            ),
                            rx.hstack(
                                rx.button(
                                    rx.icon("chevron_left", size=15),
                                    "Previous",
                                    on_click=CartState.previous_storefront_page,
                                    disabled=CartState.storefront_page <= 1,
                                    variant="outline",
                                    size="2",
                                ),
                                rx.text(
                                    "Page ",
                                    CartState.storefront_page,
                                    " of ",
                                    CartState.storefront_page_count,
                                    font_size="0.82rem",
                                    color="#64748b",
                                ),
                                rx.button(
                                    "Next",
                                    rx.icon("chevron_right", size=15),
                                    on_click=CartState.next_storefront_page,
                                    disabled=CartState.storefront_page >= CartState.storefront_page_count,
                                    variant="outline",
                                    size="2",
                                ),
                                spacing="3",
                                align="center",
                                justify="center",
                                wrap="wrap",
                                width="100%",
                            ),
                            spacing="4",
                            width="100%",
                        ),
                        rx.card(
                            rx.center(
                                rx.vstack(
                                    rx.icon("package", size=34, color="#94a3b8"),
                                    rx.text(
                                        "No active PC parts available for this filter.",
                                        font_weight="600",
                                        color="#334155",
                                    ),
                                    rx.text(
                                        "Try clearing your search or category filter, or check back later.",
                                        font_size="0.85rem",
                                        color="#64748b",
                                        text_align="center",
                                    ),
                                    spacing="2",
                                    align="center",
                                    padding_y="40px",
                                ),
                                width="100%",
                            ),
                            size="3",
                            background="white",
                            border="1px solid #e2e8f0",
                        ),
                    ),
                    flex="1",
                    width="100%",
                ),
                # Sticky Cart Sidebar
                rx.box(
                    _shopping_cart_panel(),
                    width=rx.breakpoints(initial="100%", lg="360px"),
                    flex_shrink="0",
                ),
                direction=rx.breakpoints(initial="column", lg="row"),
                gap="24px",
                width="100%",
                align="start",
            ),
            width="100%",
            max_width="1400px",
            margin_x="auto",
            padding=rx.breakpoints(
                initial="12px 12px 32px",
                sm="16px 16px 40px",
                md="24px 20px 48px",
            ),
            spacing="5",
        ),
        width="100%",
        min_height="100vh",
        background="#f8fafc",
    )


def _unauthorized_placeholder() -> rx.Component:
    """Safe placeholder displayed during route guard redirects."""
    return rx.center(
        rx.vstack(
            rx.spinner(size="3", color="green"),
            rx.text("Verifying shopper session...", color="#475569", font_size="0.95rem"),
            spacing="3",
            align="center",
        ),
        min_height="100vh",
        width="100%",
        background="#f8fafc",
    )


def shop_page() -> rx.Component:
    """Protected `/shop` route view."""
    return rx.cond(
        (AuthState.is_authenticated) & (AuthState.role == "user"),
        _storefront_content(),
        _unauthorized_placeholder(),
    )
