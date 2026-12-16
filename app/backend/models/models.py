"""Typed Pydantic models and formatting helpers for the PC Parts Inventory & Storefront."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

PRODUCT_CATEGORIES: list[str] = [
    "CPU",
    "GPU",
    "RAM",
    "Storage",
    "Motherboard",
    "PSU",
    "Peripherals",
]

STOREFRONT_CATEGORIES: list[str] = ["All", *PRODUCT_CATEGORIES]

ORDER_STATUSES: list[str] = [
    "Packing",
    "On Transit",
    "Delivered",
]


def format_php(amount: float) -> str:
    """Format a numeric amount in Philippine Pesos (₱X,XXX.XX)."""
    return f"₱{amount:,.2f}"


def compute_stock_status(stock: int) -> str:
    """Compute automatic stock status label from available quantity."""
    if stock <= 0:
        return "Out of Stock"
    if stock <= 5:
        return "Low Stock"
    if stock < 50:
        return "In Stock"
    return "Overstock"


def format_timestamp(iso_str: str) -> str:
    """Format an ISO 8601 UTC timestamp into a readable UTC display string."""
    if not iso_str:
        return "—"
    try:
        normalized = iso_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except ValueError:
        return iso_str


class Product(BaseModel):
    """Represents a Tech/PC Part stored in Firestore `products/{product_id}`."""

    id: str = ""
    name: str
    category: str
    description: str = ""
    specs: str = ""
    price: float
    stock: int
    is_archived: bool = False
    image_url: str = ""
    created_at: str = ""
    price_formatted: str = ""
    stock_status: str = ""

    @model_validator(mode="after")
    def populate_display_fields(self) -> Product:
        """Compute formatted PHP price and dynamic stock status label."""
        self.price = round(float(self.price), 2)
        self.stock = max(0, int(self.stock))
        self.specs = str(self.specs or "").strip()
        self.image_url = str(self.image_url or "").strip()
        self.created_at = str(self.created_at or "").strip()
        self.price_formatted = format_php(self.price)
        self.stock_status = compute_stock_status(self.stock)
        return self

    def to_firestore_dict(self) -> dict[str, Any]:
        """Serialize only the canonical Firestore product fields."""
        return {
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "specs": self.specs,
            "price": float(self.price),
            "stock": int(self.stock),
            "is_archived": bool(self.is_archived),
            "image_url": self.image_url,
            "created_at": self.created_at,
        }


class CartItem(BaseModel):
    """Represents an item currently inside the shopper's shopping cart."""

    product_id: str
    name: str
    category: str = ""
    image_url: str = ""
    price: float
    qty: int
    max_stock: int
    subtotal: float = 0.0
    price_formatted: str = ""
    subtotal_formatted: str = ""

    @model_validator(mode="after")
    def populate_display_fields(self) -> CartItem:
        """Compute subtotal and PHP-formatted strings."""
        self.price = round(float(self.price), 2)
        self.qty = max(1, int(self.qty))
        self.max_stock = max(0, int(self.max_stock))
        self.subtotal = round(self.price * self.qty, 2)
        self.price_formatted = format_php(self.price)
        self.subtotal_formatted = format_php(self.subtotal)
        return self

    def to_checkout_dict(self) -> dict[str, Any]:
        """Serialize item payload expected by `firebase_service.process_checkout`."""
        return {
            "product_id": self.product_id,
            "name": self.name,
            "qty": int(self.qty),
            "price": float(self.price),
            "subtotal": float(self.subtotal),
        }


class OrderItem(BaseModel):
    """Represents a single purchased line item stored inside an order document."""

    product_id: str
    name: str
    qty: int
    price: float
    subtotal: float
    price_formatted: str = ""
    subtotal_formatted: str = ""

    @model_validator(mode="after")
    def populate_display_fields(self) -> OrderItem:
        """Compute PHP-formatted unit price and line subtotal."""
        self.price = round(float(self.price), 2)
        self.qty = max(1, int(self.qty))
        self.subtotal = round(float(self.subtotal), 2)
        self.price_formatted = format_php(self.price)
        self.subtotal_formatted = format_php(self.subtotal)
        return self


class Order(BaseModel):
    """Represents a completed checkout order stored in Firestore `orders/{order_id}`."""

    id: str = ""
    user_email: str
    items: list[OrderItem] = Field(default_factory=list)
    # Alias field so Reflex ObjectVar lookup does not collide with dict.items().
    line_items: list[OrderItem] = Field(default_factory=list)
    total_amount: float
    status: str = "Packing"
    created_at: str
    total_formatted: str = ""
    created_at_formatted: str = ""
    item_count: int = 0

    @model_validator(mode="after")
    def populate_display_fields(self) -> Order:
        """Compute formatted PHP total, readable timestamp, and total quantity."""
        self.total_amount = round(float(self.total_amount), 2)
        if self.status not in ORDER_STATUSES:
            self.status = ORDER_STATUSES[0]
        self.total_formatted = format_php(self.total_amount)
        self.created_at_formatted = format_timestamp(self.created_at)
        if self.items and not self.line_items:
            self.line_items = list(self.items)
        self.item_count = sum(item.qty for item in self.items)
        return self
