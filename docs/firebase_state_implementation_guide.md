# Firebase REST API & Reflex State Architecture Guide

Follow these exact implementation details when generating `app/services/firebase_service.py`, `app/models.py`, and the `app/state/` modules so there are no runtime errors or missing dependencies.

---

## 1. Environment Variables (`.env.example`)
```env
FIREBASE_API_KEY=your_firebase_web_api_key_here
FIREBASE_PROJECT_ID=your_firebase_project_id_here
```

---

## 2. Firebase REST API Endpoints (`app/services/firebase_service.py`)
Use `httpx.AsyncClient` for all requests. Do NOT import `firebase_admin`.

### Authentication Endpoints
- **Sign Up:**
  `POST https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={FIREBASE_API_KEY}`
  Body: `{"email": email, "password": password, "returnSecureToken": True}`
  Response provides `localId` (`uid`), `idToken`, and `email`.
- **Sign In:**
  `POST https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={FIREBASE_API_KEY}`
  Body: `{"email": email, "password": password, "returnSecureToken": True}`

### Cloud Firestore REST Endpoints
Base URL:
`https://firestore.googleapis.com/v1/projects/{FIREBASE_PROJECT_ID}/databases/(default)/documents`

Include header `{"Authorization": f"Bearer {id_token}"}` on Firestore requests when `id_token` is present.

- **Firestore Value Serialization Helpers:**
  Write clean helper functions `to_firestore_fields(data: dict) -> dict` and `from_firestore_doc(doc: dict) -> dict` to convert Python types (`str`, `int`, `float`, `bool`, `list`, `dict`) to and from Firestore REST JSON format (`stringValue`, `integerValue`, `doubleValue`, `booleanValue`, `arrayValue`, `mapValue`).
  - Note: Extract document ID from `doc["name"].split("/")[-1]`.
  - Note: Firestore returns `integerValue` as a string in JSON—cast it back to `int()` when parsing!

### Collections Schema
1. **`users/{uid}`**
   - `email`: `str`
   - `role`: `str` (`"admin"` or `"user"`)
   - `created_at`: `str` (ISO 8601 UTC timestamp)
2. **`products/{product_id}`**
   - `name`: `str`
   - `category`: `str`
   - `description`: `str`
   - `price`: `float`
   - `stock`: `int`
   - `is_archived`: `bool`
3. **`orders/{order_id}`**
   - `user_email`: `str`
   - `items`: `list[dict]` (`[{"product_id": str, "name": str, "qty": int, "price": float, "subtotal": float}]`)
   - `total_amount`: `float`
   - `created_at`: `str` (ISO 8601 UTC timestamp)

### Checkout Stock Deduction Logic
When `process_checkout(user_email: str, cart_items: list[dict], id_token: str)` runs:
1. Fetch the latest `products` documents from Firestore to prevent overselling stale stock.
2. Verify for every item in `cart_items` that `latest_stock >= item["qty"]`. If any item has insufficient stock, raise a descriptive `ValueError` so `CartState` can alert the user via `rx.toast.error`.
3. Patch each purchased product's `stock` field (`latest_stock - item["qty"]`) using `PATCH .../products/{product_id}?updateMask.fieldPaths=stock`.
4. Create a new document in `orders` via `POST .../orders`.

---

## 3. Reflex State Separation (`app/state/`)

### `AuthState` (`app/state/auth_state.py`)
- State vars:
  - `is_authenticated: bool = False`
  - `user_id: str = ""`
  - `user_email: str = ""`
  - `id_token: str = ""`
  - `role: str = ""`  # "admin" or "user"
  - `is_loading: bool = False`
- Event handlers:
  - `handle_login(form_data: dict)` -> Signs in, fetches `users/{uid}` role, redirects to `/admin` or `/shop`.
  - `handle_signup(form_data: dict)` -> Creates auth user, writes `users/{uid}` with chosen role, logs in, redirects to `/admin` or `/shop`.
  - `check_admin_access()` -> Attached to `/admin` `on_load`; redirects to `/` if not authenticated or `/shop` if `role != "admin"`, then triggers initial inventory/order fetch.
  - `check_user_access()` -> Attached to `/shop` `on_load`; redirects to `/` if not authenticated or `/admin` if `role != "user"`, then triggers active product fetch.
  - `logout()` -> Resets all session fields to empty/False and redirects to `/`.

### `InventoryState` (`app/state/inventory_state.py`)
- State vars:
  - `products: list[Product] = []`
  - `orders: list[Order] = []`
  - `show_archived: bool = False`
  - `editing_product_id: str = ""`
  - Form fields for Add/Edit modals (`form_name`, `form_category`, `form_description`, `form_price`, `form_stock`)
- Computed vars (`@rx.var`):
  - `filtered_products(self) -> list[Product]`
  - `total_inventory_value(self) -> float`
  - `low_stock_count(self) -> int`
  - `overstock_count(self) -> int`
- Event handlers:
  - `load_dashboard_data()` -> Fetches both `products` and `orders` (sorted newest first) from Firestore. Used on page load, manual refresh, and background sync polling.
  - `create_product()`, `open_edit_modal(product)`, `update_product()`, `toggle_archive(product_id, current_status)`, `delete_product(product_id)`, `seed_sample_products()`.

### `CartState` (`app/state/cart_state.py`)
- State vars:
  - `available_products: list[Product] = []`
  - `cart: list[CartItem] = []`
  - `selected_category: str = "All"`
  - `search_query: str = ""`
  - `is_checking_out: bool = False`
  - `last_order_confirmation: str = ""`
- Computed vars (`@rx.var`):
  - `filtered_store_products(self) -> list[Product]`
  - `cart_total(self) -> float`
  - `cart_item_count(self) -> int`
- Event handlers:
  - `load_storefront()` -> Fetches non-archived products and reconciles cart quantities if stock dropped.
  - `add_to_cart(product: Product)` -> Validates `current_qty + 1 <= product.stock`.
  - `increment_qty(product_id: str)` -> Validates against current product `stock`.
  - `decrement_qty(product_id: str)` -> Decrements or removes item if qty reaches 0.
  - `remove_from_cart(product_id: str)`
  - `checkout()` -> Calls `firebase_service.process_checkout(...)`, clears `self.cart`, refreshes `self.available_products`, sets `last_order_confirmation`, and triggers `rx.toast.success`.

---

## 4. Sample Seed Data (Philippine Pesos `₱`)
Include these 6 realistic Tech/PC parts in `seed_sample_products()`:
1. **AMD Ryzen 5 5600X** | `CPU` | `6-Core, 12-Thread Unlocked Desktop Processor` | `₱8,450.00` | Stock: `14` *(In Stock)*
2. **NVIDIA GeForce RTX 4060 8GB** | `GPU` | `GDDR6 Dual Fan OC Graphics Card` | `₱18,950.00` | Stock: `3` *(Low Stock)*
3. **Kingston Fury Beast 16GB DDR4** | `RAM` | `2x8GB 3200MHz CL16 Desktop Memory Kit` | `₱2,450.00` | Stock: `55` *(Overstock)*
4. **Samsung 980 PRO 1TB NVMe SSD** | `Storage` | `PCIe 4.0 M.2 Internal Solid State Drive` | `₱4,890.00` | Stock: `4` *(Low Stock)*
5. **Corsair CX650 650W 80+ Bronze** | `PSU` | `Non-Modular Low-Noise ATX Power Supply` | `₱3,150.00` | Stock: `0` *(Out of Stock)*
6. **Keychron K2 Mechanical Keyboard** | `Peripherals` | `75% Layout Wireless/Wired Tactile Switch` | `₱4,250.00` | Stock: `22` *(In Stock)*