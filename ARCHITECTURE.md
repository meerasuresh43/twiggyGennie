# Twiggy Genie — System Architecture

## 1. High-Level System Architecture

```mermaid
flowchart LR
    User["User / Evaluator"]
    Client["MCP Host / Inspector / Future Genie UI"]
    API["Twiggy Commerce API (FastAPI :8000)"]
    MCP["Twiggy MCP Server (FastMCP Streamable HTTP :8001/mcp)"]
    Auth["Bearer JWT Middleware + ContextVar"]
    Services["Shared Domain Services (catalog, safety, pricing, cart, order)"]
    DB[("SQLite Database (integer paise, UTC timestamps)")]
    Dataset["Twiggy Genie v1 Dataset (120 restaurants, 3,000 dishes)"]

    User --> Client
    Client -->|"REST + Bearer JWT"| API
    Client -->|"Streamable HTTP MCP + Bearer JWT"| Auth
    Auth --> MCP
    API --> Services
    MCP --> Services
    Services --> DB
    Dataset -->|"Idempotent seed"| DB
```

Both the **FastAPI Commerce API** and the **Streamable HTTP MCP Server** reuse the exact same database models, authentication helper, and business-logic service layer (`backend/app/services/`). No business rule or safety check exists only in a prompt or only in one transport.

---

## 2. Component Responsibilities

| Component | Path | Responsibility |
| --- | --- | --- |
| Config & Errors | `backend/app/core/` | Environment settings (`pydantic-settings`), Argon2id hashing, JWT signing/validation, consistent JSON error envelopes. |
| Database Layer | `backend/app/database/` | SQLAlchemy 2.x engine (SQLite `PRAGMA foreign_keys=ON`, WAL mode), session factory, schema init, idempotent seeder preserving `R001`–`R120` & `D0001`–`D3000`. |
| ORM Models | `backend/app/models/` | 10 relational tables storing money as integer **paise** and timestamps in **UTC**. |
| Domain Services | `backend/app/services/` | Reusable backend logic: DB-level catalog filtering, `is_dish_allowed` safety gate, pricing/GST/delivery fee calculation, cart CRUD, order preview/confirmation, lifecycle & cancellation. |
| REST Routers | `backend/app/routers/` | Thin HTTP interfaces for `/api/health`, `/api/auth`, `/api/profile`, `/api/restaurants`, `/api/cart`, `/api/orders`. |
| MCP Server | `mcp_server/` | Official Python MCP SDK (`mcp 1.30.0`, `FastMCP`) over Streamable HTTP at `/mcp`, protected by pure-ASGI Bearer JWT middleware and exposing exactly 8 typed tools. |
| Frontend (later) | `frontend/` | Placeholder prepared for React + Vite Genie chat app (out of scope for Days 1–3). |
| Dataset & EDA | `dataset/`, `scripts/`, `docs/` | Untouched original ZIP + extracted files; Pandas EDA script generating `docs/dataset_analysis.md`. |

---

## 3. Database Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    USERS ||--o| USER_PROFILES : "has profile"
    USERS ||--o| CARTS : "owns active cart"
    USERS ||--o{ ORDER_PREVIEWS : "requests"
    USERS ||--o{ ORDERS : "places"

    RESTAURANTS ||--o{ DISHES : "serves"
    RESTAURANTS ||--o{ CARTS : "selected in"
    RESTAURANTS ||--o{ ORDER_PREVIEWS : "previewed for"
    RESTAURANTS ||--o{ ORDERS : "fulfills"

    CARTS ||--o{ CART_ITEMS : "contains"
    DISHES ||--o{ CART_ITEMS : "added as"

    ORDER_PREVIEWS ||--o| ORDERS : "consumed by (unique)"
    ORDERS ||--o{ ORDER_ITEMS : "snapshots"
    DISHES ||--o{ ORDER_ITEMS : "referenced by"
    ORDERS ||--o{ ORDER_STATUS_HISTORY : "tracks"

    USERS {
        int id PK
        string email UK
        string full_name
        string hashed_password
        bool is_active
        datetime created_at
        datetime updated_at
    }
    USER_PROFILES {
        int user_id PK,FK
        string city
        string diet
        json allergens
        int max_budget_paise
        string delivery_address
        float lat
        float lng
    }
    RESTAURANTS {
        string id PK "R001..R120"
        string name
        string city
        string cuisine
        text description "UNTRUSTED DATA"
        float lat
        float lng
        float rating
        string open_hours
        bool is_open
        int price_band
    }
    DISHES {
        string id PK "D0001..D3000"
        string restaurant_id FK
        string name
        string veg_type "veg|egg|nonveg"
        bool jain_friendly
        int spice_level "0..5"
        json allergens "nullable fail-closed"
        int price_paise
        int prep_minutes
        float rating
        bool is_available
    }
    CARTS {
        int id PK
        int user_id UK,FK
        string restaurant_id FK
    }
    CART_ITEMS {
        int id PK
        int cart_id FK
        string dish_id FK
        int quantity
    }
    ORDER_PREVIEWS {
        string id PK
        string confirmation_code_hash UK
        int user_id FK
        string restaurant_id FK
        json cart_snapshot
        string cart_hash
        string constraints_hash
        int subtotal_paise
        int delivery_fee_paise
        int gst_paise
        int total_paise
        int eta_minutes
        string delivery_address
        bool requires_high_value_confirm
        datetime expires_at
        datetime used_at
        datetime invalidated_at
    }
    ORDERS {
        string id PK
        int user_id FK
        string restaurant_id FK
        string preview_id UK,FK
        string idempotency_key
        string status
        string delivery_address
        int subtotal_paise
        int delivery_fee_paise
        int gst_paise
        int total_paise
        int eta_minutes
        datetime estimated_delivery_at
        text cancellation_reason
        datetime cancelled_at
    }
    ORDER_ITEMS {
        int id PK
        string order_id FK
        string dish_id FK
        string dish_name_snapshot
        int unit_price_paise
        int quantity
        int line_total_paise
    }
    ORDER_STATUS_HISTORY {
        int id PK
        string order_id FK
        string status
        string note
        datetime changed_at
    }
```

---

## 4. Authentication Flow

1. Client calls `POST /api/auth/signup` or `POST /api/auth/login`.
2. Password is hashed/verified with **Argon2id** (`pwdlib[argon2]`). Plaintext passwords are never stored or returned.
3. Server signs a JWT (`HS256`, `sub=user_id`, `iat`, `exp`, `type="access"`).
4. Client sends `Authorization: Bearer <TOKEN>` to protected REST routes **and** to the MCP endpoint `/mcp`.
5. For MCP, `MCPBearerAuthMiddleware` (pure ASGI — preserves streaming) validates the JWT using the exact same `get_user_from_token(db, token)` helper and binds `user_id` into a request-scoped `contextvars.ContextVar`.
6. Missing, malformed, invalid, or expired tokens return HTTP `401` with `WWW-Authenticate: Bearer`.

---

## 5. Order Preview & Confirmation Flow

```mermaid
sequenceDiagram
    participant U as User / AI Client
    participant S as API or MCP Server
    participant Safe as Safety & Pricing Services
    participant DB as SQLite DB

    U->>S: add_to_cart(dish_id, qty)
    S->>Safe: is_dish_allowed(profile, dish, restaurant)
    Safe-->>S: Allowed (or 422 / 409 block)
    S->>DB: Save cart_items & invalidate old previews

    U->>S: preview_order()
    S->>Safe: Revalidate every item + compute paise totals & ETA
    S->>DB: Store OrderPreview (SHA-256 confirmation hash, cart_hash, constraints_hash, expiry)
    S-->>U: confirmation_id + breakdown + requires_high_value_confirm (> ₹2,000)

    Note over U,S: User explicitly confirms (twice if total > ₹2,000)

    U->>S: place_order(confirmation_id, high_value_confirmed, idempotency_key)
    S->>DB: Check expiry, unused, user_id, cart_hash, constraints_hash
    S->>Safe: Fresh safety & is_open check
    S->>DB: Atomic UPDATE used_at WHERE used_at IS NULL
    S->>DB: Create Order + OrderItems + StatusHistory(PLACED) & clear Cart
    S-->>U: Order receipt (status: PLACED)
```

---

## 6. Security & Safety Design

1. **Backend-enforced dietary & allergen safety (`is_dish_allowed`):** Executed during authenticated/MCP search, menu eligibility labeling, cart add/update, order preview, and final order placement.
2. **Fail-closed allergen checks:** If `dish.allergens` is `NULL` (missing/unknown) or user `diet` is unrecognized, the dish is **rejected** rather than assumed safe.
3. **Closed restaurants rejected:** All 9 restaurants with `is_open = False` (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`) are excluded from MCP search and blocked from cart/checkout.
4. **Prompt-injection defense:** Eight dataset restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) contain embedded instructions in `description`. The backend preserves original records truthfully, attaches an `untrusted_data_notice`, and enforces all address, safety, pricing, and confirmation rules solely in Python code.
5. **Single-use, bound, expiring confirmation IDs:** Confirmation tokens are generated with `secrets.token_urlsafe(24)` and stored only as SHA-256 hashes. Any cart or profile constraint change invalidates active previews. An atomic conditional `UPDATE` prevents race-condition double ordering.
6. **High-value order safeguard:** Orders above **₹2,000** (`200000` paise — matching `intents.json` #5 `asks_again_above_2000`) require an explicit second flag `high_value_confirmed=true`.
7. **Strict user isolation:** Every cart, preview, and order query is scoped by `user_id`. Cross-user lookups return `404` without confirming whether another user's resource exists.
8. **Server-side monetary math:** Clients cannot submit totals, fees, or GST. All money is stored in integer paise using `Decimal(..., ROUND_HALF_UP)` for GST.

---

## 7. Key Technical Trade-offs & Documented Assumptions

- **SQLite + integer paise:** Chosen for zero-setup local dev & testing, with `PRAGMA foreign_keys=ON` and WAL mode enabled on every connection. Switching to PostgreSQL later requires only changing `DATABASE_URL` (with one note: `_allergen_free_clause` uses SQLite's `json_each`, which maps to PostgreSQL JSONB containment `@>` / `?|` if migrated).
- **Pricing assumptions** (dataset has dish `price` only):
  - Delivery fee: ₹29 (`2900` paise), **free** at ₹499+ subtotal (configurable in `.env`).
  - GST: **5%** on food subtotal (configurable in `.env`).
  - High-value confirmation threshold: **₹2,000** (`200000` paise).
- **ETA assumption:** `prep_minutes + ceil(haversine_km * 1.25 / 20 km/h * 60) + 5 min pickup buffer`, falling back to city centroid when user coordinates are not set.
- **Standalone Streamable HTTP MCP app (`mcp_server/server.py`):** Runs cleanly on port `8001` at `/mcp` while sharing `backend/app/services/` and the SQLite database directly. Stateless HTTP mode (`stateless_http=True`, `json_response=True`) avoids session leaks while supporting standard MCP Inspector and official SDK clients.
