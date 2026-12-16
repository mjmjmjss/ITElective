"""Firebase Authentication & Cloud Firestore REST API client using httpx."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import secrets
import ssl
from datetime import datetime, timezone
from typing import Any

import certifi
import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

IDENTITY_TOOLKIT_BASE = "https://identitytoolkit.googleapis.com/v1"
FIRESTORE_API_BASE = "https://firestore.googleapis.com/v1"
REQUEST_TIMEOUT_SECONDS = 15.0

# Build the SSL context ONCE at import time so every request avoids reloading
# the CA bundle from disk (which blocks the asyncio event loop on Windows).
_SSL_CONTEXT: ssl.SSLContext = ssl.create_default_context(cafile=certifi.where())
_HTTP_CLIENTS: dict[int, httpx.AsyncClient] = {}

# In-memory cross-session sync bus & snapshot cache to protect Firebase Spark
# free-tier daily read quotas (50,000 reads/day) while keeping side-by-side
# Admin/Shopper updates instant.
_SYNC_VERSION: int = 0
_CACHED_PRODUCTS: list[dict[str, Any]] | None = None
_CACHED_ORDERS: list[dict[str, Any]] | None = None


def get_sync_version() -> int:
    """Return the current in-memory mutation counter (0 Firestore reads)."""
    return _SYNC_VERSION


def get_cached_products(include_archived: bool = True) -> list[dict[str, Any]] | None:
    """Return a copy of the cached products snapshot if warm, else None."""
    if _CACHED_PRODUCTS is None:
        return None
    if include_archived:
        return [dict(item) for item in _CACHED_PRODUCTS]
    return [
        dict(item)
        for item in _CACHED_PRODUCTS
        if not bool(item.get("is_archived", False))
    ]


def get_cached_orders() -> list[dict[str, Any]] | None:
    """Return a copy of the cached orders snapshot if warm, else None."""
    if _CACHED_ORDERS is None:
        return None
    return [dict(item) for item in _CACHED_ORDERS]


def _bump_sync_version() -> None:
    """Increment the cross-session sync counter after any Firestore mutation."""
    global _SYNC_VERSION
    _SYNC_VERSION += 1


def _sort_products_newest_first(items: list[dict[str, Any]]) -> None:
    """Sort products with the most recently added item at the top."""
    items.sort(
        key=lambda item: (
            str(item.get("created_at", "")),
            str(item.get("id", "")),
        ),
        reverse=True,
    )


def _upsert_cached_product(product: dict[str, Any]) -> None:
    """Insert or replace a single product inside the in-memory cache."""
    global _CACHED_PRODUCTS
    if _CACHED_PRODUCTS is None:
        return
    pid = str(product.get("id", ""))
    updated = [dict(p) for p in _CACHED_PRODUCTS if str(p.get("id", "")) != pid]
    updated.append(dict(product))
    _sort_products_newest_first(updated)
    _CACHED_PRODUCTS = updated


def _remove_cached_product(product_id: str) -> None:
    """Remove a deleted product from the in-memory cache."""
    global _CACHED_PRODUCTS
    if _CACHED_PRODUCTS is None:
        return
    _CACHED_PRODUCTS = [
        dict(p) for p in _CACHED_PRODUCTS if str(p.get("id", "")) != product_id
    ]


def _prepend_cached_order(order: dict[str, Any]) -> None:
    """Insert or replace an order inside the cached orders list (newest first)."""
    global _CACHED_ORDERS
    if _CACHED_ORDERS is None:
        return
    oid = str(order.get("id", ""))
    updated = [dict(o) for o in _CACHED_ORDERS if str(o.get("id", "")) != oid]
    updated.insert(0, dict(order))
    updated.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
    _CACHED_ORDERS = updated


def _upsert_cached_order(order: dict[str, Any]) -> None:
    """Update an existing order inside the cached orders list."""
    _prepend_cached_order(order)


def _get_http_client() -> httpx.AsyncClient:
    """Return a warm, keep-alive httpx.AsyncClient bound to the active event loop."""
    loop = asyncio.get_running_loop()
    loop_key = id(loop)
    client = _HTTP_CLIENTS.get(loop_key)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            verify=_SSL_CONTEXT,
            timeout=REQUEST_TIMEOUT_SECONDS,
            limits=httpx.Limits(
                max_connections=20,
                max_keepalive_connections=10,
                keepalive_expiry=60.0,
            ),
        )
        _HTTP_CLIENTS[loop_key] = client
    return client


async def close_http_clients() -> None:
    """Close cached clients during application shutdown without hiding cleanup errors."""
    clients = list(_HTTP_CLIENTS.values())
    _HTTP_CLIENTS.clear()
    for client in clients:
        try:
            await client.aclose()
        except Exception as exc:
            logger.exception(
                "Failed to close a Firebase HTTP client",
                extra={
                    "event": "firebase_client_close_failed",
                    "operation": "shutdown",
                    "error_type": type(exc).__name__,
                },
            )


AUTH_ERROR_MESSAGES: dict[str, str] = {
    "EMAIL_EXISTS": "An account with this email already exists.",
    "EMAIL_NOT_FOUND": "No account found with that email address.",
    "INVALID_PASSWORD": "Incorrect password. Please try again.",
    "INVALID_LOGIN_CREDENTIALS": "Invalid email or password. Please try again.",
    "INVALID_EMAIL": "Please enter a valid email address.",
    "USER_DISABLED": "This user account has been disabled.",
    "WEAK_PASSWORD": "Password must be at least 6 characters long.",
    "OPERATION_NOT_ALLOWED": "Email/Password sign-in is not enabled in Firebase Authentication.",
    "TOO_MANY_ATTEMPTS_TRY_LATER": "Too many failed attempts. Please try again later.",
    "CONFIGURATION_NOT_FOUND": "Firebase Authentication is not configured for this project.",
}


class FirebaseServiceError(Exception):
    """Raised when Firebase Auth or Firestore REST API calls fail."""


def _network_error(
    operation: str,
    message: str,
    cause: httpx.HTTPError,
) -> FirebaseServiceError:
    """Log the underlying transport failure without returning request details to users."""
    logger.exception(
        "Firebase network request failed",
        extra={
            "event": "firebase_network_error",
            "operation": operation,
            "error_type": type(cause).__name__,
        },
    )
    return FirebaseServiceError(message)


def _get_api_key() -> str:
    """Return FIREBASE_API_KEY from environment or raise a clear configuration error."""
    api_key = os.getenv("FIREBASE_API_KEY", "").strip()
    if not api_key:
        load_dotenv(override=False)
        api_key = os.getenv("FIREBASE_API_KEY", "").strip()
    if not api_key or api_key == "your_firebase_web_api_key_here":
        raise FirebaseServiceError(
            "FIREBASE_API_KEY is not configured. Copy .env.example to .env and set your Firebase Web API key."
        )
    return api_key


def _get_project_id() -> str:
    """Return FIREBASE_PROJECT_ID from environment or raise a clear configuration error."""
    project_id = os.getenv("FIREBASE_PROJECT_ID", "").strip()
    if not project_id:
        load_dotenv(override=False)
        project_id = os.getenv("FIREBASE_PROJECT_ID", "").strip()
    if not project_id or project_id == "your_firebase_project_id_here":
        raise FirebaseServiceError(
            "FIREBASE_PROJECT_ID is not configured. Copy .env.example to .env and set your Firebase project ID."
        )
    return project_id


def _firestore_documents_url() -> str:
    """Construct the Cloud Firestore REST documents base URL."""
    project_id = _get_project_id()
    return f"{FIRESTORE_API_BASE}/projects/{project_id}/databases/(default)/documents"


def _build_headers(id_token: str = "") -> dict[str, str]:
    """Build HTTP headers including Bearer token when available."""
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if id_token:
        headers["Authorization"] = f"Bearer {id_token}"
    return headers


def _extract_error_message(response: httpx.Response, default_msg: str) -> str:
    """Parse a human-readable error message from a Firebase REST error response."""
    logger.warning(
        "Firebase API request returned an error",
        extra={
            "event": "firebase_api_error",
            "operation": "firebase_request",
            "status_code": response.status_code,
        },
    )
    try:
        payload = response.json()
    except ValueError:
        return f"{default_msg} (HTTP {response.status_code})"

    raw_message = str(payload.get("error", {}).get("message", "")).strip()
    if not raw_message:
        return f"{default_msg} (HTTP {response.status_code})"

    code = raw_message.split(":")[0].strip()
    if code in AUTH_ERROR_MESSAGES:
        return AUTH_ERROR_MESSAGES[code]
    return raw_message


# ---------------------------------------------------------------------------
# Firestore REST Value Serialization Helpers
# ---------------------------------------------------------------------------


def to_firestore_value(value: Any) -> dict[str, Any]:
    """Convert a Python value into a Firestore REST API typed Value object."""
    if value is None:
        return {"nullValue": None}
    # Check bool BEFORE int because bool is a subclass of int in Python.
    if isinstance(value, bool):
        return {"booleanValue": value}
    if isinstance(value, int):
        return {"integerValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    if isinstance(value, str):
        return {"stringValue": value}
    if isinstance(value, list):
        if not value:
            return {"arrayValue": {}}
        return {"arrayValue": {"values": [to_firestore_value(item) for item in value]}}
    if isinstance(value, dict):
        return {"mapValue": {"fields": to_firestore_fields(value)}}
    return {"stringValue": str(value)}


def to_firestore_fields(data: dict[str, Any]) -> dict[str, Any]:
    """Convert a flat or nested Python dict into Firestore REST `fields` mapping."""
    return {key: to_firestore_value(val) for key, val in data.items()}


def from_firestore_value(value: dict[str, Any]) -> Any:
    """Convert a Firestore REST typed Value object back into a native Python value."""
    if "stringValue" in value:
        return str(value["stringValue"])
    if "integerValue" in value:
        # Firestore REST API encodes integerValue as a string in JSON.
        return int(value["integerValue"])
    if "doubleValue" in value:
        return float(value["doubleValue"])
    if "booleanValue" in value:
        return bool(value["booleanValue"])
    if "nullValue" in value:
        return None
    if "timestampValue" in value:
        return str(value["timestampValue"])
    if "arrayValue" in value:
        raw_values = value["arrayValue"].get("values", [])
        return [from_firestore_value(item) for item in raw_values]
    if "mapValue" in value:
        raw_fields = value["mapValue"].get("fields", {})
        return {k: from_firestore_value(v) for k, v in raw_fields.items()}
    return None


def from_firestore_doc(doc: dict[str, Any]) -> dict[str, Any]:
    """Parse a Firestore REST document payload into a Python dict including its `id`."""
    doc_name = str(doc.get("name", ""))
    doc_id = doc_name.split("/")[-1] if doc_name else ""
    raw_fields = doc.get("fields", {})
    parsed: dict[str, Any] = {"id": doc_id}
    for key, val in raw_fields.items():
        parsed[key] = from_firestore_value(val)
    return parsed


# ---------------------------------------------------------------------------
# Firebase Authentication REST API
# ---------------------------------------------------------------------------


async def sign_up(email: str, password: str) -> dict[str, Any]:
    """Register a new user via Firebase Auth REST API (`accounts:signUp`)."""
    api_key = _get_api_key()
    url = f"{IDENTITY_TOOLKIT_BASE}/accounts:signUp"
    payload = {
        "email": email.strip(),
        "password": password,
        "returnSecureToken": True,
    }
    try:
        client = _get_http_client()
        response = await client.post(url, params={"key": api_key}, json=payload)
    except httpx.HTTPError as exc:
        raise _network_error("sign_up", "Network error during sign up.", exc) from exc

    if response.status_code >= 400:
        raise FirebaseServiceError(_extract_error_message(response, "Sign up failed."))

    data = response.json()
    logger.info(
        "Firebase authentication request succeeded",
        extra={"event": "firebase_auth_succeeded", "operation": "sign_up"},
    )
    return {
        "uid": str(data.get("localId", "")),
        "id_token": str(data.get("idToken", "")),
        "email": str(data.get("email", email.strip())),
    }


async def sign_in(email: str, password: str) -> dict[str, Any]:
    """Authenticate an existing user via Firebase Auth REST API (`accounts:signInWithPassword`)."""
    api_key = _get_api_key()
    url = f"{IDENTITY_TOOLKIT_BASE}/accounts:signInWithPassword"
    payload = {
        "email": email.strip(),
        "password": password,
        "returnSecureToken": True,
    }
    try:
        client = _get_http_client()
        response = await client.post(url, params={"key": api_key}, json=payload)
    except httpx.HTTPError as exc:
        raise _network_error("sign_in", "Network error during sign in.", exc) from exc

    if response.status_code >= 400:
        raise FirebaseServiceError(_extract_error_message(response, "Sign in failed."))

    data = response.json()
    logger.info(
        "Firebase authentication request succeeded",
        extra={"event": "firebase_auth_succeeded", "operation": "sign_in"},
    )
    return {
        "uid": str(data.get("localId", "")),
        "id_token": str(data.get("idToken", "")),
        "email": str(data.get("email", email.strip())),
    }


# ---------------------------------------------------------------------------
# Password Hashing & Firestore: Users Collection (`users/{uid}`)
# ---------------------------------------------------------------------------


def hash_password(password: str) -> str:
    """Hash a password using salted PBKDF2-HMAC-SHA256 (never stores plaintext)."""
    salt = secrets.token_hex(16)
    iterations = 260_000
    derived_key = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        iterations,
    )
    return f"pbkdf2_sha256${iterations}${salt}${derived_key.hex()}"


async def create_user_profile(
    uid: str,
    email: str,
    role: str,
    id_token: str = "",
    password_hash: str = "",
) -> dict[str, Any]:
    """Create or overwrite a user's profile document in Firestore `users/{uid}`."""
    normalized_role = "admin" if role.strip().lower() == "admin" else "user"
    created_at = datetime.now(timezone.utc).isoformat()
    url = f"{_firestore_documents_url()}/users/{uid}"
    user_fields: dict[str, Any] = {
        "email": email.strip(),
        "role": normalized_role,
        "password_hash": password_hash,
        "created_at": created_at,
    }
    body = {"fields": to_firestore_fields(user_fields)}
    try:
        client = _get_http_client()
        response = await client.patch(
            url,
            headers=_build_headers(id_token),
            json=body,
        )
    except httpx.HTTPError as exc:
        raise _network_error(
            "create_user_profile", "Network error saving user profile.", exc
        ) from exc

    if response.status_code >= 400:
        raise FirebaseServiceError(
            _extract_error_message(response, "Failed to save user role in Firestore.")
        )

    return from_firestore_doc(response.json())


async def update_user_password_hash(
    uid: str,
    password_hash: str,
    id_token: str = "",
) -> dict[str, Any]:
    """Patch only `password_hash` on an existing Firestore `users/{uid}` document."""
    url = f"{_firestore_documents_url()}/users/{uid}"
    body = {"fields": to_firestore_fields({"password_hash": password_hash})}
    try:
        client = _get_http_client()
        response = await client.patch(
            url,
            headers=_build_headers(id_token),
            params=[("updateMask.fieldPaths", "password_hash")],
            json=body,
        )
    except httpx.HTTPError as exc:
        raise _network_error(
            "update_user_password_hash", "Network error updating password hash.", exc
        ) from exc

    if response.status_code >= 400:
        raise FirebaseServiceError(
            _extract_error_message(response, "Failed to save password hash in Firestore.")
        )

    return from_firestore_doc(response.json())


async def get_user_profile(uid: str, id_token: str = "") -> dict[str, Any] | None:
    """Fetch a user's profile document from Firestore `users/{uid}`."""
    url = f"{_firestore_documents_url()}/users/{uid}"
    try:
        client = _get_http_client()
        response = await client.get(url, headers=_build_headers(id_token))
    except httpx.HTTPError as exc:
        raise _network_error(
            "get_user_profile", "Network error loading user profile.", exc
        ) from exc

    if response.status_code == 404:
        return None
    if response.status_code >= 400:
        raise FirebaseServiceError(
            _extract_error_message(response, "Failed to fetch user role from Firestore.")
        )

    return from_firestore_doc(response.json())


# ---------------------------------------------------------------------------
# Firestore: Products Collection (`products/{product_id}`)
# ---------------------------------------------------------------------------


async def list_products(
    id_token: str = "",
    include_archived: bool = True,
) -> list[dict[str, Any]]:
    """Fetch all documents from the `products` collection."""
    base_url = f"{_firestore_documents_url()}/products"
    documents: list[dict[str, Any]] = []
    next_page_token: str | None = None

    try:
        client = _get_http_client()
        headers = _build_headers(id_token)
        while True:
            params: dict[str, Any] = {"pageSize": 200}
            if next_page_token:
                params["pageToken"] = next_page_token

            response = await client.get(
                base_url,
                headers=headers,
                params=params,
            )
            if response.status_code == 404:
                break
            if response.status_code >= 400:
                raise FirebaseServiceError(
                    _extract_error_message(response, "Failed to load products.")
                )

            payload = response.json()
            for raw_doc in payload.get("documents", []):
                parsed = from_firestore_doc(raw_doc)
                parsed.setdefault("name", "Unnamed Part")
                parsed.setdefault("category", "Peripherals")
                parsed.setdefault("description", "")
                parsed.setdefault("specs", "")
                parsed.setdefault("price", 0.0)
                parsed.setdefault("stock", 0)
                parsed.setdefault("is_archived", False)
                parsed.setdefault("image_url", "")
                parsed.setdefault("created_at", "")
                if include_archived or not bool(parsed.get("is_archived", False)):
                    documents.append(parsed)

            next_page_token = payload.get("nextPageToken")
            if not next_page_token:
                break
    except httpx.HTTPError as exc:
        raise _network_error(
            "list_products", "Network error loading products.", exc
        ) from exc

    _sort_products_newest_first(documents)
    if include_archived:
        global _CACHED_PRODUCTS
        _CACHED_PRODUCTS = [dict(doc) for doc in documents]
    logger.info(
        "Product collection loaded",
        extra={
            "event": "firebase_collection_loaded",
            "operation": "list_products",
            "success_count": len(documents),
            "status_code": 200,
        },
    )
    return documents


async def create_product(
    product_data: dict[str, Any],
    id_token: str = "",
) -> dict[str, Any]:
    """Create a new product document in Firestore `products`."""
    url = f"{_firestore_documents_url()}/products"
    created_at = str(product_data.get("created_at", "")).strip() or datetime.now(
        timezone.utc
    ).isoformat()
    canonical_data = {
        "name": str(product_data["name"]).strip(),
        "category": str(product_data["category"]).strip(),
        "description": str(product_data.get("description", "")).strip(),
        "specs": str(product_data.get("specs", "")).strip(),
        "price": round(float(product_data["price"]), 2),
        "stock": max(0, int(product_data["stock"])),
        "is_archived": bool(product_data.get("is_archived", False)),
        "image_url": str(product_data.get("image_url", "")).strip(),
        "created_at": created_at,
    }
    body = {"fields": to_firestore_fields(canonical_data)}
    try:
        client = _get_http_client()
        response = await client.post(
            url,
            headers=_build_headers(id_token),
            json=body,
        )
    except httpx.HTTPError as exc:
        raise _network_error(
            "create_product", "Network error creating product.", exc
        ) from exc

    if response.status_code >= 400:
        raise FirebaseServiceError(
            _extract_error_message(response, "Failed to create product.")
        )

    created = from_firestore_doc(response.json())
    _upsert_cached_product(created)
    _bump_sync_version()
    logger.info(
        "Product created",
        extra={"event": "product_created", "operation": "create_product"},
    )
    return created


async def update_product(
    product_id: str,
    updates: dict[str, Any],
    id_token: str = "",
) -> dict[str, Any]:
    """Patch specific fields of a product document using `updateMask.fieldPaths`."""
    if not updates:
        raise ValueError("No fields provided to update.")

    url = f"{_firestore_documents_url()}/products/{product_id}"
    params = [("updateMask.fieldPaths", field_name) for field_name in updates.keys()]
    body = {"fields": to_firestore_fields(updates)}

    try:
        client = _get_http_client()
        response = await client.patch(
            url,
            headers=_build_headers(id_token),
            params=params,
            json=body,
        )
    except httpx.HTTPError as exc:
        raise _network_error(
            "update_product", "Network error updating product.", exc
        ) from exc

    if response.status_code >= 400:
        raise FirebaseServiceError(
            _extract_error_message(response, "Failed to update product.")
        )

    updated = from_firestore_doc(response.json())
    _upsert_cached_product(updated)
    _bump_sync_version()
    logger.info(
        "Product updated",
        extra={"event": "product_updated", "operation": "update_product"},
    )
    return updated


async def toggle_product_archive(
    product_id: str,
    is_archived: bool,
    id_token: str = "",
) -> dict[str, Any]:
    """Update only the `is_archived` flag of a product document."""
    return await update_product(
        product_id=product_id,
        updates={"is_archived": bool(is_archived)},
        id_token=id_token,
    )


async def delete_product(product_id: str, id_token: str = "") -> None:
    """Permanently delete a product document from Firestore `products/{product_id}`."""
    url = f"{_firestore_documents_url()}/products/{product_id}"
    try:
        client = _get_http_client()
        response = await client.delete(url, headers=_build_headers(id_token))
    except httpx.HTTPError as exc:
        raise _network_error(
            "delete_product", "Network error deleting product.", exc
        ) from exc

    if response.status_code >= 400 and response.status_code != 404:
        raise FirebaseServiceError(
            _extract_error_message(response, "Failed to delete product.")
        )

    _remove_cached_product(product_id)
    _bump_sync_version()
    logger.info(
        "Product deleted",
        extra={"event": "product_deleted", "operation": "delete_product"},
    )


# ---------------------------------------------------------------------------
# Firestore: Orders Collection & Checkout Stock Deduction
# ---------------------------------------------------------------------------


async def list_orders(id_token: str = "") -> list[dict[str, Any]]:
    """Fetch all orders from Firestore `orders`, sorted newest first."""
    base_url = f"{_firestore_documents_url()}/orders"
    orders: list[dict[str, Any]] = []
    next_page_token: str | None = None

    try:
        client = _get_http_client()
        headers = _build_headers(id_token)
        while True:
            params: dict[str, Any] = {"pageSize": 200}
            if next_page_token:
                params["pageToken"] = next_page_token

            response = await client.get(
                base_url,
                headers=headers,
                params=params,
            )
            if response.status_code == 404:
                break
            if response.status_code >= 400:
                raise FirebaseServiceError(
                    _extract_error_message(response, "Failed to load orders.")
                )

            payload = response.json()
            for raw_doc in payload.get("documents", []):
                parsed = from_firestore_doc(raw_doc)
                parsed.setdefault("user_email", "unknown@example.com")
                parsed.setdefault("items", [])
                parsed.setdefault("total_amount", 0.0)
                parsed.setdefault("status", "Packing")
                parsed.setdefault("created_at", "")
                orders.append(parsed)

            next_page_token = payload.get("nextPageToken")
            if not next_page_token:
                break
    except httpx.HTTPError as exc:
        raise _network_error("list_orders", "Network error loading orders.", exc) from exc

    orders.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
    global _CACHED_ORDERS
    _CACHED_ORDERS = [dict(order) for order in orders]
    logger.info(
        "Order collection loaded",
        extra={
            "event": "firebase_collection_loaded",
            "operation": "list_orders",
            "success_count": len(orders),
            "status_code": 200,
        },
    )
    return orders


async def update_order_status(
    order_id: str,
    status: str,
    id_token: str = "",
) -> dict[str, Any]:
    """Patch an order's fulfillment `status` field in Firestore `orders/{order_id}`."""
    url = f"{_firestore_documents_url()}/orders/{order_id}"
    body = {"fields": to_firestore_fields({"status": status.strip()})}
    try:
        client = _get_http_client()
        response = await client.patch(
            url,
            headers=_build_headers(id_token),
            params=[("updateMask.fieldPaths", "status")],
            json=body,
        )
    except httpx.HTTPError as exc:
        raise _network_error(
            "update_order_status", "Network error updating order status.", exc
        ) from exc

    if response.status_code >= 400:
        raise FirebaseServiceError(
            _extract_error_message(response, "Failed to update order status.")
        )

    updated = from_firestore_doc(response.json())
    updated.setdefault("status", status.strip())
    _upsert_cached_order(updated)
    _bump_sync_version()
    logger.info(
        "Order status updated",
        extra={"event": "order_status_updated", "operation": "update_order_status"},
    )
    return updated


async def process_checkout(
    user_email: str,
    cart_items: list[dict[str, Any]],
    id_token: str = "",
) -> dict[str, Any]:
    """Validate live stock, deduct quantities in Firestore, and record the order.

    Steps:
    1. Fetch the latest `products` documents from Firestore to prevent overselling.
    2. Verify every cart item exists, is active, and has `latest_stock >= qty`.
    3. Patch each purchased product's `stock` concurrently via `updateMask.fieldPaths=stock`.
    4. Create a new order document in `orders` via `POST .../orders`.
    """
    if not cart_items:
        raise ValueError("Your shopping cart is empty.")

    # Step 1: Fetch latest products directly from Firestore.
    latest_products = await list_products(id_token=id_token, include_archived=True)
    products_by_id: dict[str, dict[str, Any]] = {
        str(prod["id"]): prod for prod in latest_products
    }

    # Step 2: Validate every requested item against live stock.
    stock_deductions: list[tuple[str, int]] = []
    verified_items: list[dict[str, Any]] = []
    total_amount = 0.0

    for item in cart_items:
        product_id = str(item.get("product_id", ""))
        requested_qty = int(item.get("qty", 0))
        fallback_name = str(item.get("name", "Unknown Item"))

        if requested_qty <= 0:
            raise ValueError(f"Invalid quantity requested for '{fallback_name}'.")

        live_product = products_by_id.get(product_id)
        if live_product is None:
            raise ValueError(
                f"'{fallback_name}' is no longer in inventory. Please refresh your cart."
            )

        live_name = str(live_product.get("name", fallback_name))
        if bool(live_product.get("is_archived", False)):
            raise ValueError(
                f"'{live_name}' has been archived and is no longer available for purchase."
            )

        latest_stock = int(live_product.get("stock", 0))
        if latest_stock < requested_qty:
            raise ValueError(
                f"Insufficient stock for '{live_name}': only {latest_stock} left, "
                f"but {requested_qty} requested."
            )

        live_price = round(float(live_product.get("price", item.get("price", 0.0))), 2)
        subtotal = round(live_price * requested_qty, 2)
        total_amount = round(total_amount + subtotal, 2)

        stock_deductions.append((product_id, latest_stock - requested_qty))
        verified_items.append(
            {
                "product_id": product_id,
                "name": live_name,
                "qty": requested_qty,
                "price": live_price,
                "subtotal": subtotal,
            }
        )

    # Step 3: Patch each purchased product's stock count concurrently in Firestore.
    headers = _build_headers(id_token)
    docs_base = _firestore_documents_url()
    client = _get_http_client()

    async def _patch_stock(pid: str, remaining_stock: int) -> None:
        patch_url = f"{docs_base}/products/{pid}"
        patch_body = {"fields": to_firestore_fields({"stock": remaining_stock})}
        patch_resp = await client.patch(
            patch_url,
            headers=headers,
            params=[("updateMask.fieldPaths", "stock")],
            json=patch_body,
        )
        if patch_resp.status_code >= 400:
            raise FirebaseServiceError(
                _extract_error_message(
                    patch_resp,
                    f"Failed to deduct stock for product {pid}.",
                )
            )

    try:
        await asyncio.gather(
            *[_patch_stock(pid, new_stock) for pid, new_stock in stock_deductions]
        )

        # Step 4: Create the order document in `orders`.
        created_at = datetime.now(timezone.utc).isoformat()
        order_payload = {
            "user_email": user_email.strip(),
            "items": verified_items,
            "total_amount": total_amount,
            "status": "Packing",
            "created_at": created_at,
        }
        order_resp = await client.post(
            f"{docs_base}/orders",
            headers=headers,
            json={"fields": to_firestore_fields(order_payload)},
        )
        if order_resp.status_code >= 400:
            raise FirebaseServiceError(
                _extract_error_message(
                    order_resp, "Stock was updated, but recording the order failed."
                )
            )

        created_order = from_firestore_doc(order_resp.json())

        # Update in-memory caches and bump sync version so open Admin
        # dashboards pick up the new order & stock counts with 0 extra reads.
        for pid, new_stock in stock_deductions:
            if pid in products_by_id:
                updated_prod = dict(products_by_id[pid])
                updated_prod["stock"] = new_stock
                _upsert_cached_product(updated_prod)
        _prepend_cached_order(created_order)
        _bump_sync_version()

        logger.info(
            "Checkout completed",
            extra={"event": "checkout_completed", "operation": "process_checkout"},
        )
        return created_order
    except httpx.HTTPError as exc:
        raise _network_error(
            "process_checkout", "Network error during checkout.", exc
        ) from exc
