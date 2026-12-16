# Project Specification: Tech & PC Parts Inventory & Order System

## 1. Overview
Build a full-stack, multi-role web application using **Python Reflex (`reflex`)** and **Firebase (Firebase Authentication + Cloud Firestore)** for a **Tech & PC Parts Inventory and Storefront Checkout System** priced in **Philippine Pesos (`₱`)**.

The system supports two distinct user roles (**Admin** and **User**) with strict route protection, full Admin CRUD operations, automatic dynamic stock tagging, shopping cart validation, and real-time reactive synchronization between customer checkouts and the Admin dashboard.

---

## 2. Tech Stack & Architecture Rules
- **Framework:** Python Reflex (`reflex`)
- **Backend & Auth:** Firebase Authentication (Email/Password) & Cloud Firestore via **Firebase REST API** using `httpx` (no `firebase-admin` SDK or Service Account JSON key required).
- **Environment Config:** Load `FIREBASE_API_KEY` and `FIREBASE_PROJECT_ID` from `.env` using `python-dotenv`.
- **UI & Styling:** Clean, responsive interface using standard Reflex layout components (`rx.vstack`, `rx.hstack`, `rx.grid`, `rx.table`, `rx.dialog`, `rx.badge`, `rx.card`) with an emerald/green accent palette and `rx.toast` notifications for every user and admin action.
- **Code Quality:**
  - Strictly separate UI components (`rx.Component`) from state/business logic (`rx.State`).
  - Use full Python type hints (`str`, `int`, `float`, `bool`, `list`, `dict`, `pydantic.BaseModel`) on all models, state variables, and event handlers.
  - Keep event handlers modular, async-friendly, and readable.

---

## 3. Directory Structure
Generate the complete runnable project using this exact modular structure:

```text
├── rxconfig.py
├── requirements.txt            # reflex, httpx, python-dotenv, pydantic
├── .env.example                # FIREBASE_API_KEY, FIREBASE_PROJECT_ID
├── README.md                   # Local setup, Firebase setup, and demo walkthrough
└── app/
    ├── __init__.py
    ├── app.py                  # Main Reflex app initialization, routes, and page-load guards
    ├── models.py               # Typed Pydantic/dataclass models (Product, CartItem, Order)
    ├── services/
    │   ├── __init__.py
    │   └── firebase_service.py # Firebase Auth REST & Firestore REST CRUD + stock deduction
    ├── state/
    │   ├── __init__.py
    │   ├── auth_state.py       # Sign in, Sign up (with role), session state, route guards, logout
    │   ├── inventory_state.py  # Admin CRUD, archive/restore, dynamic stock tags, order logs, polling
    │   └── cart_state.py       # Storefront product listing, cart state, stock validation, checkout
    ├── components/
    │   ├── __init__.py
    │   ├── navbar.py           # Role-aware top navbar with user badge & Logout button
    │   └── stock_badge.py      # Dynamic badge component (Out of Stock / Low Stock / In Stock / Overstock)
    └── pages/
        ├── __init__.py
        ├── login_page.py       # Dual-tab Login & Register screen
        ├── admin_page.py       # Admin Inventory CRUD table, Seed button & Live Order Logs
        └── shop_page.py        # User Tech/PC Parts catalog grid & interactive Shopping Cart
```

---

## 4. Core Functional Requirements

### 4.1 Authentication & Role-Based Access Control (`/`)
- **Dual Login & Registration:**
  - Provide a clean authentication card at `/` with tabs for **Sign In** and **Create Account**.
  - On **Create Account**, include a role selector (`User` or `Admin`) so evaluators can easily create accounts for both roles during testing.
  - Authenticate credentials via Firebase Authentication REST API and store/fetch the user's role (`"admin"` or `"user"`) in Firestore `users/{uid}`.
- **Strict Route & View Protection:**
  - `/admin`: Accessible **only** when `is_authenticated == True` and `role == "admin"`. Unauthenticated visitors redirect to `/`. Authenticated `"user"` accounts redirect to `/shop` with an access-denied toast. Do not render restricted admin controls while redirecting.
  - `/shop`: Accessible **only** when `is_authenticated == True` and `role == "user"`. Unauthenticated visitors redirect to `/`. Authenticated `"admin"` accounts redirect to `/admin`.
- **Session Management:**
  - Include a **Logout** button in the top navigation bar that clears all auth, cart, and cached state variables and redirects to `/`.

### 4.2 Admin Inventory Management & Automatic Stock Tags (`/admin`)
- **Create & Add:** Modal or clean form to add new PC parts with fields:
  - `name` (Item Name, e.g., *"AMD Ryzen 5 5600X"*)
  - `category` (Category, e.g., *CPU, GPU, RAM, Storage, Motherboard, PSU, Peripherals*)
  - `description` (Short technical specs)
  - `price` (Float in PHP `₱`)
  - `stock` (Non-negative integer)
- **Read & View:** Structured `rx.table` showing all products, category badges, formatted PHP prices (`₱X,XXX.XX`), current stock count, dynamic stock status badge, active/archived status, and action buttons. Include a toggle to show/hide archived items.
- **Update:** Edit dialog/modal allowing Admins to edit item details, update PHP prices, and adjust stock counts.
- **Delete / Archive:**
  - **Archive / Restore** toggle (`is_archived: bool`) to remove items from active circulation without losing order history. Archived items must never appear on `/shop`.
  - **Delete** button (with confirmation) to permanently remove an item from Firestore.
- **Automatic Dynamic Stock Status Tagging:**
  - Compute stock status automatically from `stock`:
    - `stock == 0` -> Red badge: **Out of Stock**
    - `1 <= stock <= 5` -> Orange/Amber badge: **Low Stock**
    - `6 <= stock < 50` -> Green badge: **In Stock**
    - `stock >= 50` -> Blue/Purple badge: **Overstock**
- **Demo Seeder Button:** Include a **"Seed Sample PC Parts"** button on the Admin panel to populate 6 realistic tech/PC parts in PHP (`₱`) with varied stock levels (`0`, `3`, `15`, `60`) so Low Stock, Overstock, and Out of Stock states can be demonstrated immediately.

### 4.3 User Shopping Cart & Checkout Flow (`/shop`)
- **Storefront Browsing:** Responsive `rx.grid` displaying all active (`is_archived == False`) products with item name, category, specs/description, formatted price in `₱`, available stock count, and dynamic stock badge.
- **Cart Operations:**
  - Users can add active in-stock items to their shopping cart.
  - Cart drawer/sidebar shows each added item, unit price, `+` / `-` quantity controls, remove item button, and live computed **Total Cost (`₱`)**.
- **Stock Validation:**
  - Strictly block adding or incrementing items beyond the product's available `stock` (disable the `+` button at max stock and show an `rx.toast.warning` if attempted).
  - Disable **"Add to Cart"** when `stock == 0`.
- **Checkout Process:**
  - Clicking **"Checkout"** verifies current stock availability in Firestore, deducts the purchased quantities from each product's `stock` in Firestore, creates an order document in the `orders` collection, empties the user's cart, refreshes the storefront stock counts, and displays a clear order confirmation toast/banner.

### 4.4 Real-Time Admin Sync & Order Visibility
- **Automatic Stock Deduction:** Purchased quantities immediately decrement from Firestore inventory upon checkout.
- **Live Admin Dashboard Updates:** Implement automatic periodic background polling on `/admin` (e.g., via `rx.moment` interval every 3–5 seconds while on the Admin route, plus a manual **Sync Now** button) so that when a User checks out in one browser window, a side-by-side Admin window automatically updates stock counts, stock status badges, and the **Incoming Orders Log** without requiring a manual browser refresh.