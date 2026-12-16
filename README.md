# ITElective

## TechVault PH — Tech & PC Parts Inventory & Order System

A full-stack, multi-role **Python Reflex (`reflex`)** web application backed by **Firebase Authentication** and **Cloud Firestore** via the **Firebase REST API (`httpx`)** — no `firebase-admin` SDK or Service Account JSON key required. All prices are displayed in **Philippine Pesos (`₱`)**.

---

## Features

- **Role-Based Authentication & Strict Route Protection (`/`)**
  - Dual-tab **Sign In** and **Create Account** screen backed by Firebase Authentication REST API and Firestore `users/{uid}` role profiles.
  - `/admin` is strictly locked to authenticated `admin` accounts; `/shop` is strictly locked to authenticated `user` accounts. Restricted views are never rendered while redirecting.
  - Role-aware top navigation bar with user badge and **Logout** button that clears all auth, cart, and cached inventory state.

- **Admin Inventory Dashboard (`/admin`)**
  - Full **Create, Read, Update, Archive/Restore, and Permanent Delete** (with confirmation dialog) for PC parts.
  - **Automatic Dynamic Stock Status Tagging**:
    - `stock == 0` -> Red badge: **Out of Stock**
    - `1 <= stock <= 5` -> Amber badge: **Low Stock**
    - `6 <= stock < 50` -> Green badge: **In Stock**
    - `stock >= 50` -> Blue badge: **Overstock**
  - **Show Archived** toggle to manage archived items (archived items are hidden from `/shop`).
  - **Quota-Safe Live Sync & Incoming Orders Log**: Lock-free version-gated background polling with a **Live Sync** pause/resume toggle and manual **Sync Now** button so customer checkouts appear in real time while staying well within Firebase Spark's free daily limits.

- **User Storefront & Shopping Cart (`/shop`)**
  - Responsive catalog grid with category filters (`All`, `CPU`, `GPU`, `RAM`, `Storage`, `Motherboard`, `PSU`, `Peripherals`) and debounced search.
  - Interactive Shopping Cart sidebar with `+` / `-` quantity controls, remove item, clear cart, and live **Total Cost (`₱`)**.
  - Strict stock enforcement (disables **Add to Cart** at `0` stock and `+` at max stock, with `rx.toast.warning` feedback) and live Firestore verification + stock deduction upon checkout.

---

## Project Structure

```text
├── rxconfig.py
├── requirements.txt            # reflex, httpx, certifi, python-dotenv, pydantic
├── .env.example                # Firebase, Reflex secret, and logging settings
├── .gitignore
├── README.md
├── assets/
│   └── products/               # Product images used by the storefront
├── docs/                       # Project specification and implementation guide
├── tests/                      # Focused observability tests
└── app/
    ├── __init__.py
    ├── app.py                  # Main Reflex app initialization, routes, and page-load guards
    ├── frontend/
    │   ├── components/         # Navbar and reusable UI components
    │   ├── layouts/            # Shared page layouts
    │   └── pages/              # Login, storefront, and admin pages
    └── backend/
        ├── models/             # Typed Pydantic domain models
        ├── services/           # Firebase Auth and Firestore REST integration
        ├── states/             # Auth, cart, and inventory state classes
        ├── health.py           # Liveness and dependency-readiness endpoints
        └── utils/              # Structured logging and sync monitoring helpers
```

---

## 1. Firebase Configuration

1. Create or open a project in the [Firebase Console](https://console.firebase.google.com/).
2. Enable **Email/Password** under **Build → Authentication → Sign-in method**.
3. Create a **Cloud Firestore** database under **Build → Firestore Database**.
4. Apply authenticated Firestore Security Rules:
   ```javascript
   rules_version = '2';
   service cloud.firestore {
     match /databases/{database}/documents {
       match /users/{userId} {
         allow read, write: if request.auth != null && request.auth.uid == userId;
       }
       match /products/{productId} {
         allow read, write: if request.auth != null;
       }
       match /orders/{orderId} {
         allow read, write: if request.auth != null;
       }
     }
   }
   ```
5. Copy your **Web API Key** and **Project ID** from **Project Settings → General**.

---

## 2. Local Development

```bash
python -m venv .venv

# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # Fill in FIREBASE_API_KEY and FIREBASE_PROJECT_ID
reflex run
```

Open **http://localhost:3000**.

---

## 3. Production Deployment

### Option A: Reflex Cloud (Fastest)

```bash
reflex login
reflex deploy --envfile .env
```

Or pass environment variables directly:

```bash
reflex deploy --env FIREBASE_API_KEY=your_api_key --env FIREBASE_PROJECT_ID=your_project_id
```

### Option B: Self-Hosted Production Build

1. Set environment variables `FIREBASE_API_KEY` and `FIREBASE_PROJECT_ID` on your hosting provider (Render, Railway, Fly.io, or VPS).
2. Install dependencies: `pip install -r requirements.txt`.
3. Run in production mode:
   ```bash
   reflex run --env prod
   ```
   Or export static frontend assets and run the backend separately:
   ```bash
   reflex export --frontend-only
   reflex run --env prod --backend-only
   ```

## Health Checks and Operations

- `GET /health/live` returns HTTP `200` while the application process can serve requests.
- `GET /health/ready` checks required Firebase configuration and Firestore API network reachability. It returns HTTP `503` when configuration is missing, the API is unreachable, or the API reports an unavailable project/database.
- The readiness probe is intentionally unauthenticated and read-only. Firestore data access uses each signed-in user's Firebase ID token, so the public probe does **not** validate user authorization, Firestore security rules, or the ability to read a specific collection. A `reachable` result confirms API reachability only.
- Application logs are JSON lines written to standard output. They include UTC timestamps, severity, module, operation/event, and relevant status or duration fields. Passwords, Firebase tokens, API keys, and user emails are not intentionally logged; known credential formats are redacted.
- During local development, logs appear in the terminal. In Reflex Cloud, view them in the deployment's runtime/build logs; the application does not depend on a persistent local log file. Set `LOG_LEVEL=DEBUG` only temporarily when diagnosing an issue; the default is `INFO`.
- Startup/shutdown, authentication outcomes, Firebase API errors, inventory/order mutations, and checkout outcomes are logged. Unexpected errors include tracebacks for developers; users receive a non-technical error message.
- Admin inventory displays the last successful synchronization, status, failure count, and a short error reference. Background polling retries **read-only** synchronization after bounded exponential delays (2.5 seconds up to 60 seconds). Writes and checkout are not automatically retried because their outcome may be ambiguous after a network failure.
- If readiness fails, confirm that `FIREBASE_API_KEY` and `FIREBASE_PROJECT_ID` are set in the deployment environment and that the host can reach `firestore.googleapis.com`. Then use the relevant user's Firebase sign-in/session and Firestore security rules to investigate data-access errors; do not put ID tokens or service credentials in health-check settings.

Run the focused observability checks locally with:

```bash
python -m unittest discover -s tests
```
