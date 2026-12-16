"""Admin Inventory CRUD Dashboard, Separate Archived Table, and Live Incoming Orders Log (`/admin`)."""

from __future__ import annotations

import reflex as rx

from app.frontend.components.navbar import navbar
from app.frontend.components.stock_badge import stock_badge
from app.backend.models.models import ORDER_STATUSES, Order, OrderItem, PRODUCT_CATEGORIES, Product
from app.backend.states.auth_state import AuthState
from app.backend.states.inventory_state import InventoryState


def _stat_card(
    title: str,
    value: rx.Var[str] | rx.Var[int] | str,
    subtitle: rx.Component | str,
    icon_name: str,
    accent_bg: str,
    accent_color: str,
) -> rx.Component:
    """Render a dashboard KPI metric card."""
    return rx.card(
        rx.hstack(
            rx.vstack(
                rx.text(title, font_size="0.8rem", font_weight="600", color="#64748b"),
                rx.heading(value, size="6", color="#0f172a"),
                rx.box(subtitle, font_size="0.75rem", color="#64748b"),
                spacing="1",
                align="start",
            ),
            rx.spacer(),
            rx.box(
                rx.icon(icon_name, size=20, color=accent_color),
                padding="10px",
                border_radius="12px",
                background=accent_bg,
            ),
            width="100%",
            align="start",
        ),
        size="3",
        background="white",
        border="1px solid #e2e8f0",
    )


def _product_thumbnail(image_url: rx.Var[str]) -> rx.Component:
    """Render a compact 44x44 product image thumbnail or clean fallback box."""
    return rx.cond(
        image_url != "",
        rx.image(
            src=image_url,
            width="44px",
            height="44px",
            object_fit="cover",
            border_radius="8px",
            border="1px solid #e2e8f0",
            background="#f8fafc",
            flex_shrink="0",
        ),
        rx.center(
            rx.icon("cpu", size=18, color="#64748b"),
            width="44px",
            height="44px",
            border_radius="8px",
            background="#f1f5f9",
            border="1px solid #e2e8f0",
            flex_shrink="0",
        ),
    )


def _order_status_badge(status: rx.Var[str]) -> rx.Component:
    """Render a color-coded badge for Packing / On Transit / Delivered."""
    return rx.cond(
        status == "Delivered",
        rx.badge(
            rx.icon("check", size=12),
            "Delivered",
            color_scheme="green",
            variant="soft",
            radius="full",
            size="2",
        ),
        rx.cond(
            status == "On Transit",
            rx.badge(
                rx.icon("truck", size=12),
                "On Transit",
                color_scheme="blue",
                variant="soft",
                radius="full",
                size="2",
            ),
            rx.badge(
                rx.icon("package", size=12),
                "Packing",
                color_scheme="amber",
                variant="soft",
                radius="full",
                size="2",
            ),
        ),
    )


def _product_form_fields(upload_id: str) -> rx.Component:
    """Shared controlled input fields (including image URL & upload) for Add/Edit dialogs."""
    return rx.vstack(
        rx.vstack(
            rx.text("Item Name *", font_size="0.85rem", font_weight="600", color="#334155"),
            rx.debounce_input(
                rx.input(
                    value=InventoryState.form_name,
                    on_change=InventoryState.set_form_name,
                    placeholder="Enter product name",
                    size="3",
                    width="100%",
                ),
                debounce_timeout=150,
            ),
            spacing="1",
            width="100%",
            align="start",
        ),
        rx.grid(
            rx.vstack(
                rx.text("Category *", font_size="0.85rem", font_weight="600", color="#334155"),
                rx.select(
                    PRODUCT_CATEGORIES,
                    value=InventoryState.form_category,
                    on_change=InventoryState.set_form_category,
                    size="3",
                    width="100%",
                ),
                spacing="1",
                width="100%",
                align="start",
            ),
            rx.vstack(
                rx.text("Price (PHP ₱) *", font_size="0.85rem", font_weight="600", color="#334155"),
                rx.debounce_input(
                    rx.input(
                        value=InventoryState.form_price,
                        on_change=InventoryState.set_form_price,
                        type="number",
                        step="0.01",
                        min="0",
                        placeholder="0.00",
                        size="3",
                        width="100%",
                    ),
                    debounce_timeout=150,
                ),
                spacing="1",
                width="100%",
                align="start",
            ),
            columns=rx.breakpoints(initial="1", sm="2"),
            spacing="3",
            width="100%",
        ),
        rx.vstack(
            rx.text("Stock Quantity *", font_size="0.85rem", font_weight="600", color="#334155"),
            rx.debounce_input(
                rx.input(
                    value=InventoryState.form_stock,
                    on_change=InventoryState.set_form_stock,
                    type="number",
                    step="1",
                    min="0",
                    placeholder="0",
                    size="3",
                    width="100%",
                ),
                debounce_timeout=150,
            ),
            rx.text(
                "Automatic stock tags: 0 = Out of Stock • 1–5 = Low Stock • 6–49 = In Stock • 50+ = Overstock",
                font_size="0.72rem",
                color="#64748b",
            ),
            spacing="1",
            width="100%",
            align="start",
        ),
        # Product Picture (Image URL or File Upload + Live Preview)
        rx.vstack(
            rx.text("Product Picture", font_size="0.85rem", font_weight="600", color="#334155"),
            rx.debounce_input(
                rx.input(
                    value=InventoryState.form_image_url,
                    on_change=InventoryState.set_form_image_url,
                    placeholder="Paste image URL (https://...) or upload below",
                    size="2",
                    width="100%",
                ),
                debounce_timeout=200,
            ),
            rx.upload(
                rx.hstack(
                    rx.icon("upload", size=15, color="#059669"),
                    rx.text(
                        "Click or drag an image file here (PNG, JPG, WebP • max 500 KB)",
                        font_size="0.78rem",
                        color="#475569",
                    ),
                    spacing="2",
                    align="center",
                    justify="center",
                    width="100%",
                ),
                id=upload_id,
                accept={
                    "image/png": [".png"],
                    "image/jpeg": [".jpg", ".jpeg"],
                    "image/webp": [".webp"],
                    "image/gif": [".gif"],
                },
                max_files=1,
                multiple=False,
                on_drop=InventoryState.handle_image_upload(
                    rx.upload_files(upload_id=upload_id)
                ),
                border="1px dashed #94a3b8",
                border_radius="8px",
                padding="10px 12px",
                width="100%",
                background="#f8fafc",
                cursor="pointer",
            ),
            rx.cond(
                InventoryState.form_image_url != "",
                rx.hstack(
                    rx.image(
                        src=InventoryState.form_image_url,
                        width="64px",
                        height="64px",
                        object_fit="cover",
                        border_radius="8px",
                        border="1px solid #cbd5e1",
                        background="white",
                    ),
                    rx.vstack(
                        rx.text("Image preview ready", font_size="0.78rem", font_weight="600", color="#047857"),
                        rx.button(
                            rx.icon("x", size=12),
                            "Remove Picture",
                            on_click=InventoryState.clear_form_image,
                            size="1",
                            variant="soft",
                            color_scheme="red",
                            cursor="pointer",
                        ),
                        spacing="1",
                        align="start",
                    ),
                    spacing="3",
                    align="center",
                    padding="8px",
                    border_radius="8px",
                    background="#ecfdf5",
                    border="1px solid #a7f3d0",
                    width="100%",
                ),
                rx.fragment(),
            ),
            spacing="2",
            width="100%",
            align="start",
        ),
        rx.vstack(
            rx.text("Product Description", font_size="0.85rem", font_weight="600", color="#334155"),
            rx.debounce_input(
                rx.text_area(
                    value=InventoryState.form_description,
                    on_change=InventoryState.set_form_description,
                    placeholder="Short overview shown on the storefront card",
                    rows="2",
                    width="100%",
                ),
                debounce_timeout=150,
            ),
            spacing="1",
            width="100%",
            align="start",
        ),
        rx.vstack(
            rx.text("Technical Specifications", font_size="0.85rem", font_weight="600", color="#334155"),
            rx.debounce_input(
                rx.text_area(
                    value=InventoryState.form_specs,
                    on_change=InventoryState.set_form_specs,
                    placeholder="Detailed specs (e.g., Cores/Threads, Clock Speed, Memory, Interface, TDP)",
                    rows="4",
                    width="100%",
                ),
                debounce_timeout=150,
            ),
            spacing="1",
            width="100%",
            align="start",
        ),
        spacing="3",
        width="100%",
    )


def _add_product_dialog() -> rx.Component:
    """Modal dialog for creating a new PC part."""
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title("Add New PC Part"),
            rx.dialog.description(
                "Add a new hardware component priced in Philippine Pesos (₱). Newly added parts appear at the top of the list.",
                margin_bottom="14px",
            ),
            _product_form_fields("add_product_img"),
            rx.hstack(
                rx.dialog.close(
                    rx.button("Cancel", variant="soft", color_scheme="gray", cursor="pointer")
                ),
                rx.button(
                    rx.icon("plus", size=15),
                    "Add Part",
                    on_click=InventoryState.create_product,
                    color_scheme="green",
                    loading=InventoryState.is_submitting,
                    cursor="pointer",
                ),
                justify="end",
                spacing="3",
                margin_top="18px",
                width="100%",
            ),
            max_width="540px",
        ),
        open=InventoryState.is_add_modal_open,
        on_open_change=InventoryState.set_is_add_modal_open,
    )


def _edit_product_dialog() -> rx.Component:
    """Modal dialog for editing an existing PC part."""
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title("Edit PC Part"),
            rx.dialog.description(
                "Update item details, picture, PHP price, or stock count. Stock badges update automatically.",
                margin_bottom="14px",
            ),
            _product_form_fields("edit_product_img"),
            rx.hstack(
                rx.dialog.close(
                    rx.button("Cancel", variant="soft", color_scheme="gray", cursor="pointer")
                ),
                rx.button(
                    rx.icon("check", size=15),
                    "Save Changes",
                    on_click=InventoryState.update_product,
                    color_scheme="green",
                    loading=InventoryState.is_submitting,
                    cursor="pointer",
                ),
                justify="end",
                spacing="3",
                margin_top="18px",
                width="100%",
            ),
            max_width="540px",
        ),
        open=InventoryState.is_edit_modal_open,
        on_open_change=InventoryState.set_is_edit_modal_open,
    )


def _delete_confirm_dialog() -> rx.Component:
    """Confirmation dialog before permanently deleting a product from Firestore."""
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title("Permanently Delete Item?"),
            rx.dialog.description(
                "You are about to permanently remove ",
                rx.text(InventoryState.deleting_product_name, as_="span", font_weight="700"),
                " from Cloud Firestore. Consider archiving instead if you want to keep it hidden from shoppers while preserving catalog records.",
                margin_bottom="16px",
            ),
            rx.hstack(
                rx.dialog.close(
                    rx.button("Cancel", variant="soft", color_scheme="gray", cursor="pointer")
                ),
                rx.button(
                    rx.icon("trash_2", size=15),
                    "Delete Permanently",
                    on_click=InventoryState.confirm_delete_product,
                    color_scheme="red",
                    loading=InventoryState.is_submitting,
                    cursor="pointer",
                ),
                justify="end",
                spacing="3",
                width="100%",
            ),
            max_width="440px",
        ),
        open=InventoryState.is_delete_modal_open,
        on_open_change=InventoryState.set_is_delete_modal_open,
    )


def _render_active_product_row(product: Product) -> rx.Component:
    """Render a row in the Active PC Parts Inventory table."""
    return rx.table.row(
        rx.table.row_header_cell(
            rx.hstack(
                _product_thumbnail(product.image_url),
                rx.vstack(
                    rx.text(product.name, font_weight="600", color="#0f172a"),
                    rx.text(
                        product.description,
                        font_size="0.78rem",
                        color="#64748b",
                        max_width="290px",
                    ),
                    spacing="1",
                    align="start",
                ),
                spacing="3",
                align="center",
            )
        ),
        rx.table.cell(
            rx.badge(product.category, color_scheme="gray", variant="surface", radius="medium")
        ),
        rx.table.cell(
            rx.text(product.price_formatted, font_weight="600", color="#059669")
        ),
        rx.table.cell(
            rx.text(product.stock, font_weight="700", color="#0f172a")
        ),
        rx.table.cell(stock_badge(product.stock)),
        rx.table.cell(
            rx.hstack(
                rx.button(
                    rx.icon("pencil", size=14),
                    "Edit",
                    on_click=InventoryState.open_edit_modal(product),
                    size="1",
                    variant="soft",
                    color_scheme="green",
                    cursor="pointer",
                ),
                rx.button(
                    rx.icon("archive", size=14),
                    "Archive",
                    on_click=InventoryState.toggle_archive(product.id, product.is_archived),
                    size="1",
                    variant="soft",
                    color_scheme="amber",
                    cursor="pointer",
                ),
                rx.button(
                    rx.icon("trash_2", size=14),
                    on_click=InventoryState.open_delete_modal(product.id, product.name),
                    size="1",
                    variant="soft",
                    color_scheme="red",
                    cursor="pointer",
                    aria_label="Delete item",
                ),
                spacing="2",
                align="center",
            )
        ),
        align="center",
    )


def _render_archived_product_row(product: Product) -> rx.Component:
    """Render a row in the separate Archived Products table."""
    return rx.table.row(
        rx.table.row_header_cell(
            rx.hstack(
                _product_thumbnail(product.image_url),
                rx.vstack(
                    rx.text(product.name, font_weight="600", color="#475569"),
                    rx.text(
                        product.description,
                        font_size="0.78rem",
                        color="#94a3b8",
                        max_width="290px",
                    ),
                    spacing="1",
                    align="start",
                ),
                spacing="3",
                align="center",
            )
        ),
        rx.table.cell(
            rx.badge(product.category, color_scheme="gray", variant="surface", radius="medium")
        ),
        rx.table.cell(
            rx.text(product.price_formatted, font_weight="600", color="#64748b")
        ),
        rx.table.cell(
            rx.text(product.stock, font_weight="700", color="#475569")
        ),
        rx.table.cell(stock_badge(product.stock)),
        rx.table.cell(
            rx.hstack(
                rx.button(
                    rx.icon("rotate_ccw", size=14),
                    "Restore",
                    on_click=InventoryState.toggle_archive(product.id, product.is_archived),
                    size="1",
                    variant="soft",
                    color_scheme="blue",
                    cursor="pointer",
                ),
                rx.button(
                    rx.icon("pencil", size=14),
                    "Edit",
                    on_click=InventoryState.open_edit_modal(product),
                    size="1",
                    variant="soft",
                    color_scheme="gray",
                    cursor="pointer",
                ),
                rx.button(
                    rx.icon("trash_2", size=14),
                    on_click=InventoryState.open_delete_modal(product.id, product.name),
                    size="1",
                    variant="soft",
                    color_scheme="red",
                    cursor="pointer",
                    aria_label="Delete archived item",
                ),
                spacing="2",
                align="center",
            )
        ),
        align="center",
    )


def _archived_products_section() -> rx.Component:
    """Dedicated separate card & table for Archived Products."""
    return rx.card(
        rx.vstack(
            rx.flex(
                rx.hstack(
                    rx.icon("archive", size=18, color="#d97706"),
                    rx.heading("Archived Products", size="4", color="#0f172a"),
                    rx.badge(
                        InventoryState.archived_product_count,
                        " archived",
                        color_scheme="amber",
                        variant="soft",
                        radius="full",
                    ),
                    spacing="2",
                    align="center",
                ),
                rx.spacer(),
                rx.button(
                    rx.icon("x", size=14),
                    "Hide Archived",
                    on_click=InventoryState.toggle_show_archived,
                    variant="soft",
                    color_scheme="gray",
                    size="2",
                    cursor="pointer",
                ),
                width="100%",
                align="center",
                wrap="wrap",
                gap="10px",
            ),
            rx.cond(
                InventoryState.archived_products.length() > 0,
                rx.vstack(
                    rx.box(
                        rx.table.root(
                            rx.table.header(
                                rx.table.row(
                                    rx.table.column_header_cell("Item & Specs"),
                                    rx.table.column_header_cell("Category"),
                                    rx.table.column_header_cell("Price (₱)"),
                                    rx.table.column_header_cell("Stock"),
                                    rx.table.column_header_cell("Stock Status"),
                                    rx.table.column_header_cell("Actions"),
                                )
                            ),
                            rx.table.body(
                                rx.foreach(
                                    InventoryState.paged_archived_products,
                                    _render_archived_product_row,
                                )
                            ),
                            variant="surface",
                            width="100%",
                        ),
                        width="100%",
                        overflow_x="auto",
                    ),
                    _pagination_bar(
                        InventoryState.archived_page,
                        InventoryState.archived_page_count,
                        InventoryState.previous_archived_page,
                        InventoryState.next_archived_page,
                    ),
                    spacing="2",
                    width="100%",
                ),
                rx.text("No archived products.", color="#64748b"),
            ),
            spacing="3",
            width="100%",
        ),
        size="3",
        width="100%",
        background="#fffdf7",
        border="1px solid #fde68a",
    )


def _render_order_item_pill(item: OrderItem) -> rx.Component:
    """Render a compact line-item chip inside an order row."""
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


def _render_order_row(order: Order) -> rx.Component:
    """Render a single incoming customer order row with editable fulfillment status."""
    return rx.table.row(
        rx.table.row_header_cell(
            rx.vstack(
                rx.text(order.user_email, font_weight="600", color="#0f172a"),
                rx.text("ID: ", order.id, font_size="0.72rem", color="#94a3b8"),
                spacing="0",
                align="start",
            )
        ),
        rx.table.cell(
            rx.flex(
                rx.foreach(order.line_items, _render_order_item_pill),
                wrap="wrap",
                gap="6px",
                max_width="400px",
            )
        ),
        rx.table.cell(
            rx.badge(order.item_count, " unit(s)", color_scheme="teal", variant="soft")
        ),
        rx.table.cell(
            rx.text(order.total_formatted, font_weight="700", color="#059669")
        ),
        rx.table.cell(
            rx.vstack(
                _order_status_badge(order.status),
                rx.select(
                    ORDER_STATUSES,
                    value=order.status,
                    on_change=lambda new_status: InventoryState.update_order_status(
                        order.id, new_status
                    ),
                    size="1",
                    width="130px",
                ),
                spacing="2",
                align="start",
            )
        ),
        rx.table.cell(
            rx.text(order.created_at_formatted, font_size="0.8rem", color="#475569")
        ),
        align="center",
    )


def _pagination_bar(
    current_page: rx.Var[int],
    page_count: rx.Var[int],
    previous_event,
    next_event,
) -> rx.Component:
    """Reusable compact pagination control for tables and storefront lists."""
    return rx.hstack(
        rx.button(
            rx.icon("chevron_left", size=15),
            "Previous",
            on_click=previous_event,
            disabled=current_page <= 1,
            variant="outline",
            size="2",
        ),
        rx.text(
            "Page ",
            current_page,
            " of ",
            page_count,
            font_size="0.82rem",
            color="#64748b",
        ),
        rx.button(
            "Next",
            rx.icon("chevron_right", size=15),
            on_click=next_event,
            disabled=current_page >= page_count,
            variant="outline",
            size="2",
        ),
        spacing="3",
        align="center",
        justify="center",
        wrap="wrap",
        width="100%",
        padding_top="8px",
    )


def _admin_dashboard_content() -> rx.Component:
    """Full Admin Dashboard rendered only after role verification."""
    return rx.box(
        navbar(),
        _add_product_dialog(),
        _edit_product_dialog(),
        _delete_confirm_dialog(),
        rx.vstack(
            # Header & Live Sync controls
            rx.flex(
                rx.vstack(
                    rx.heading("Inventory Management Dashboard", size="6", color="#0f172a"),
                    rx.text(
                        "Manage PC hardware stock in Philippine Pesos (₱) and track customer order fulfillment.",
                        font_size="0.9rem",
                        color="#64748b",
                    ),
                    spacing="1",
                    align="start",
                ),
                rx.spacer(),
                rx.hstack(
                    # Quota-safe live sync pill (2.5s in-app sync, 0 reads when idle) + pause toggle
                    rx.hstack(
                        rx.box(
                            width="8px",
                            height="8px",
                            border_radius="999px",
                            background=rx.cond(
                                InventoryState.live_sync_enabled,
                                "#10b981",
                                "#94a3b8",
                            ),
                        ),
                        rx.text(
                            rx.cond(
                                InventoryState.live_sync_enabled,
                                "Live Sync",
                                "Sync Paused",
                            ),
                            font_size="0.78rem",
                            font_weight="600",
                            color=rx.cond(
                                InventoryState.live_sync_enabled,
                                "#047857",
                                "#64748b",
                            ),
                        ),
                        rx.switch(
                            checked=InventoryState.live_sync_enabled,
                            on_change=InventoryState.set_live_sync_enabled,
                            size="1",
                            color_scheme="green",
                        ),
                        rx.text("•", color="#94a3b8", font_size="0.78rem"),
                        rx.moment(
                            interval=2500,
                            on_change=InventoryState.poll_dashboard_data,
                            format="HH:mm:ss",
                            font_size="0.78rem",
                            color="#475569",
                        ),
                        spacing="2",
                        align="center",
                        padding_x="12px",
                        padding_y="6px",
                        border_radius="999px",
                        background=rx.cond(
                            InventoryState.live_sync_enabled,
                            "#ecfdf5",
                            "#f1f5f9",
                        ),
                        border=rx.cond(
                            InventoryState.live_sync_enabled,
                            "1px solid #a7f3d0",
                            "1px solid #cbd5e1",
                        ),
                    ),
                    rx.button(
                        rx.icon("refresh_cw", size=15),
                        "Sync Now",
                        on_click=InventoryState.manual_sync,
                        variant="outline",
                        color_scheme="green",
                        size="2",
                        loading=InventoryState.is_syncing,
                        cursor="pointer",
                    ),
                    spacing="3",
                    align="center",
                    wrap="wrap",
                ),
                rx.vstack(
                    rx.text(
                        "Sync health: ",
                        InventoryState.sync_status,
                        " • Last success: ",
                        InventoryState.last_sync_success_at,
                        " • Failures: ",
                        InventoryState.sync_failure_count,
                        font_size="0.75rem",
                        color=rx.cond(
                            InventoryState.sync_status == "error",
                            "#b91c1c",
                            "#64748b",
                        ),
                    ),
                    rx.cond(
                        InventoryState.sync_failure_count > 0,
                        rx.text(
                            InventoryState.last_sync_error,
                            font_size="0.72rem",
                            color="#b91c1c",
                        ),
                        rx.fragment(),
                    ),
                    width="100%",
                    spacing="1",
                    align="start",
                ),
                width="100%",
                align="center",
                wrap="wrap",
                gap="12px",
            ),
            # KPI Stat Cards
            rx.grid(
                _stat_card(
                    title="Active Products",
                    value=InventoryState.active_product_count,
                    subtitle=rx.text(InventoryState.archived_product_count, " archived"),
                    icon_name="package",
                    accent_bg="#ecfdf5",
                    accent_color="#059669",
                ),
                _stat_card(
                    title="Total Inventory Value",
                    value=InventoryState.total_inventory_value_formatted,
                    subtitle="Across active catalog items",
                    icon_name="trending_up",
                    accent_bg="#ecfdf5",
                    accent_color="#059669",
                ),
                _stat_card(
                    title="Low & Out of Stock",
                    value=InventoryState.low_stock_count,
                    subtitle=rx.text(InventoryState.out_of_stock_count, " out of stock (0 units)"),
                    icon_name="activity",
                    accent_bg="#fffbeb",
                    accent_color="#d97706",
                ),
                _stat_card(
                    title="Overstock / Orders",
                    value=InventoryState.overstock_count,
                    subtitle=rx.text(
                        InventoryState.total_orders_count,
                        " orders • ",
                        InventoryState.total_revenue_formatted,
                    ),
                    icon_name="layers",
                    accent_bg="#eff6ff",
                    accent_color="#2563eb",
                ),
                columns=rx.breakpoints(initial="1", sm="2", lg="4"),
                spacing="4",
                width="100%",
            ),
            rx.grid(
                rx.card(
                    rx.vstack(
                        rx.heading("Inventory by Category", size="4", color="#0f172a"),
                        rx.cond(
                            InventoryState.active_product_count > 0,
                            rx.recharts.bar_chart(
                                rx.recharts.cartesian_grid(stroke_dasharray="3 3"),
                                rx.recharts.x_axis(
                                    data_key="category",
                                    tick_line=False,
                                    axis_line=False,
                                    font_size=11,
                                ),
                                rx.recharts.y_axis(
                                    allow_decimals=False,
                                    tick_line=False,
                                    axis_line=False,
                                ),
                                rx.recharts.graphing_tooltip(),
                                rx.recharts.bar(
                                    data_key="units",
                                    fill="#059669",
                                    radius=[6, 6, 0, 0],
                                ),
                                data=InventoryState.category_chart_data,
                                width="100%",
                                height=280,
                                margin={"top": 10, "right": 10, "left": 0, "bottom": 20},
                            ),
                            rx.center(
                                rx.text(
                                    "No active inventory data to visualize.",
                                    color="#64748b",
                                    font_size="0.85rem",
                                ),
                                height="280px",
                                width="100%",
                            ),
                        ),
                        spacing="3",
                        width="100%",
                    ),
                    size="3",
                    width="100%",
                    background="white",
                    border="1px solid #e2e8f0",
                ),
                rx.card(
                    rx.vstack(
                        rx.heading("Stock Status", size="4", color="#0f172a"),
                        rx.cond(
                            InventoryState.active_product_count > 0,
                            rx.recharts.bar_chart(
                                rx.recharts.cartesian_grid(stroke_dasharray="3 3"),
                                rx.recharts.x_axis(
                                    data_key="name",
                                    tick_line=False,
                                    axis_line=False,
                                    font_size=11,
                                ),
                                rx.recharts.y_axis(
                                    allow_decimals=False,
                                    tick_line=False,
                                    axis_line=False,
                                ),
                                rx.recharts.graphing_tooltip(),
                                rx.recharts.bar(
                                    data_key="value",
                                    radius=[6, 6, 0, 0],
                                ),
                                data=InventoryState.stock_status_chart_data,
                                width="100%",
                                height=280,
                                margin={"top": 10, "right": 10, "left": 0, "bottom": 20},
                            ),
                            rx.center(
                                rx.text(
                                    "No stock status data to visualize.",
                                    color="#64748b",
                                    font_size="0.85rem",
                                ),
                                height="280px",
                                width="100%",
                            ),
                        ),
                        spacing="3",
                        width="100%",
                    ),
                    size="3",
                    width="100%",
                    background="white",
                    border="1px solid #e2e8f0",
                ),
                columns=rx.breakpoints(initial="1", lg="2"),
                spacing="4",
                width="100%",
            ),
            # Active Inventory CRUD Card (Newest First)
            rx.card(
                rx.vstack(
                    rx.flex(
                        rx.hstack(
                            rx.icon("boxes", size=18, color="#059669"),
                            rx.heading("Active PC Parts Inventory", size="4", color="#0f172a"),
                            rx.badge(
                                "Newest first",
                                color_scheme="green",
                                variant="soft",
                                radius="full",
                                size="1",
                            ),
                            spacing="2",
                            align="center",
                        ),
                        rx.spacer(),
                        rx.hstack(
                            rx.debounce_input(
                                rx.input(
                                    value=InventoryState.search_query,
                                    on_change=InventoryState.set_search_query,
                                    placeholder="Search parts or specs...",
                                    size="2",
                                    width="220px",
                                ),
                                debounce_timeout=200,
                            ),
                            rx.button(
                                rx.icon("archive", size=15),
                                rx.cond(
                                    InventoryState.show_archived,
                                    "Hide Archived",
                                    "Show Archived",
                                ),
                                rx.badge(
                                    InventoryState.archived_product_count,
                                    color_scheme="amber",
                                    variant="solid",
                                    radius="full",
                                    size="1",
                                ),
                                on_click=InventoryState.toggle_show_archived,
                                variant=rx.cond(InventoryState.show_archived, "solid", "outline"),
                                color_scheme="amber",
                                size="2",
                                cursor="pointer",
                            ),
                            rx.button(
                                rx.icon("plus", size=15),
                                "Add New PC Part",
                                on_click=InventoryState.open_add_modal,
                                color_scheme="green",
                                size="2",
                                cursor="pointer",
                            ),
                            spacing="3",
                            align="center",
                            wrap="wrap",
                        ),
                        width="100%",
                        align="center",
                        wrap="wrap",
                        gap="12px",
                    ),
                    rx.cond(
                        InventoryState.active_products.length() > 0,
                        rx.vstack(
                            rx.box(
                                rx.table.root(
                                rx.table.header(
                                    rx.table.row(
                                        rx.table.column_header_cell("Item & Specs"),
                                        rx.table.column_header_cell("Category"),
                                        rx.table.column_header_cell("Price (₱)"),
                                        rx.table.column_header_cell("Stock"),
                                        rx.table.column_header_cell("Stock Status"),
                                        rx.table.column_header_cell("Actions"),
                                    )
                                ),
                                rx.table.body(
                                    rx.foreach(
                                        InventoryState.paged_active_products,
                                        _render_active_product_row,
                                    )
                                ),
                                variant="surface",
                                width="100%",
                            ),
                            width="100%",
                            overflow_x="auto",
                        ),
                            _pagination_bar(
                                InventoryState.active_page,
                                InventoryState.active_page_count,
                                InventoryState.previous_active_page,
                                InventoryState.next_active_page,
                            ),
                            spacing="2",
                            width="100%",
                        ),
                        rx.center(
                            rx.vstack(
                                rx.icon("package", size=34, color="#94a3b8"),
                                rx.text(
                                    "No active PC parts match your current view.",
                                    font_weight="600",
                                    color="#334155",
                                ),
                                rx.text(
                                    "Click 'Add New PC Part' to add your first item to the catalog.",
                                    font_size="0.85rem",
                                    color="#64748b",
                                    text_align="center",
                                ),
                                spacing="2",
                                align="center",
                                padding_y="36px",
                            ),
                            width="100%",
                        ),
                    ),
                    spacing="4",
                    width="100%",
                ),
                size="3",
                width="100%",
                background="white",
                border="1px solid #e2e8f0",
            ),
            # Separate Archived Products Table (shown when Show Archived is clicked)
            rx.cond(
                InventoryState.show_archived,
                _archived_products_section(),
                rx.fragment(),
            ),
            # Live Incoming Orders Log Card (with Fulfillment Status Dropdown)
            rx.card(
                rx.vstack(
                    rx.flex(
                        rx.hstack(
                            rx.icon("receipt", size=18, color="#059669"),
                            rx.heading("Incoming Orders Log", size="4", color="#0f172a"),
                            rx.badge(
                                InventoryState.total_orders_count,
                                " total",
                                color_scheme="green",
                                variant="soft",
                                radius="full",
                            ),
                            spacing="2",
                            align="center",
                        ),
                        rx.spacer(),
                        rx.hstack(
                            rx.icon("clock", size=14, color="#64748b"),
                            rx.text(
                                "Last synced: ",
                                InventoryState.last_synced_at,
                                font_size="0.8rem",
                                color="#64748b",
                            ),
                            spacing="1",
                            align="center",
                        ),
                        width="100%",
                        align="center",
                        wrap="wrap",
                        gap="8px",
                    ),
                    rx.cond(
                        InventoryState.orders.length() > 0,
                        rx.vstack(
                            rx.box(
                                rx.table.root(
                                rx.table.header(
                                    rx.table.row(
                                        rx.table.column_header_cell("Customer"),
                                        rx.table.column_header_cell("Purchased Items"),
                                        rx.table.column_header_cell("Qty"),
                                        rx.table.column_header_cell("Total (₱)"),
                                        rx.table.column_header_cell("Order Status"),
                                        rx.table.column_header_cell("Timestamp"),
                                    )
                                ),
                                rx.table.body(
                                    rx.foreach(InventoryState.paged_orders, _render_order_row)
                                ),
                                variant="surface",
                                width="100%",
                            ),
                            width="100%",
                            overflow_x="auto",
                        ),
                            _pagination_bar(
                                InventoryState.order_page,
                                InventoryState.order_page_count,
                                InventoryState.previous_order_page,
                                InventoryState.next_order_page,
                            ),
                            spacing="2",
                            width="100%",
                        ),
                        rx.center(
                            rx.vstack(
                                rx.icon("receipt", size=30, color="#94a3b8"),
                                rx.text(
                                    "No incoming orders yet.",
                                    font_weight="600",
                                    color="#334155",
                                ),
                                rx.text(
                                    "Completed customer orders and stock updates will appear here automatically.",
                                    font_size="0.85rem",
                                    color="#64748b",
                                    text_align="center",
                                ),
                                spacing="2",
                                align="center",
                                padding_y="28px",
                            ),
                            width="100%",
                        ),
                    ),
                    spacing="4",
                    width="100%",
                ),
                size="3",
                width="100%",
                background="white",
                border="1px solid #e2e8f0",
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
    """Safe placeholder displayed during route guard redirects (never renders admin UI)."""
    return rx.center(
        rx.vstack(
            rx.spinner(size="3", color="green"),
            rx.text("Verifying admin session...", color="#475569", font_size="0.95rem"),
            spacing="3",
            align="center",
        ),
        min_height="100vh",
        width="100%",
        background="#f8fafc",
    )


def admin_page() -> rx.Component:
    """Protected `/admin` route view."""
    return rx.cond(
        (AuthState.is_authenticated) & (AuthState.role == "admin"),
        _admin_dashboard_content(),
        _unauthorized_placeholder(),
    )
