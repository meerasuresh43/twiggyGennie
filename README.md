# Twiggy Genie — AccioJob India AI Open 2026

Production-minded food ordering platform where users can discover food, manage carts, preview orders, confirm, track, and cancel via either REST APIs (**Twiggy Commerce API**) or any MCP-compatible AI assistant (**Twiggy MCP Server** over Streamable HTTP).

> **Example request:** *"Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian."*

---

## Implemented Status (Days 1–3)

| Stage | Status | Highlights |
| --- | --- | --- |
| **Day 1 – Foundation** | Complete | Pandas EDA report ([dataset_analysis.md](docs/dataset_analysis.md)), SQLAlchemy 2.x schema (10 tables), idempotent seeding (`R001`–`R120`, `D0001`–`D3000`), FastAPI `/api/health`, `/api/restaurants`, `/api/restaurants/{id}`, `/api/restaurants/{id}/menu`, Swagger `/docs`. |
| **Day 2 – Commerce Backend** | Complete | Argon2id password hashing, JWT auth, `signup`/`login`/`profile`, fail-closed `is_dish_allowed` safety engine, cart CRUD with server-side pricing/GST/ETA/budget checks, bound single-use expiring order previews, high-value (>₹2,000) double confirmation, idempotency, delivery status simulator (`PLACED → ACCEPTED → PREPARING → PICKED_UP → DELIVERED`), cancellation, strict user isolation. |
| **Day 3 – MCP Server** | Complete | Real remote Streamable HTTP MCP server (`mcp 1.30.0`, `FastMCP`) at `/mcp`, pure-ASGI per-user Bearer JWT middleware, exact 8 required tools tested live over HTTP with the official MCP Python client. |
| **Frontend (React + Vite)** | Planned (post Day 3) | Placeholder folder ready at `frontend/`. |

---

## Tech Stack

- **Backend:** Python 3.12, FastAPI, Uvicorn, SQLAlchemy 2.x, SQLite (WAL + foreign keys), Pydantic v2, pydantic-settings, Pandas, python-dotenv, PyJWT, pwdlib (Argon2id), email-validator
- **MCP Server:** Official Python MCP SDK (`mcp 1.30.0`, Streamable HTTP transport)
- **Testing:** pytest, httpx, official MCP `ClientSession` + `streamablehttp_client`

---

## Project Structure

```text
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app factory, CORS, lifespan seeding
│   │   ├── core/                # config.py, security.py, errors.py
│   │   ├── database/            # base.py, session.py, init_db.py, seed.py
│   │   ├── models/              # user.py, catalog.py, cart.py, order.py
│   │   ├── schemas/             # common.py, catalog.py, auth.py, cart.py, order.py
│   │   ├── routers/             # health.py, auth.py, restaurants.py, cart.py, orders.py
│   │   ├── services/            # catalog, safety, pricing, auth, cart, order
│   │   ├── utils/               # geo.py, money.py, time.py, text.py
│   │   └── dependencies/        # db.py, auth.py
│   ├── tests/                   # test_day1.py, test_day2.py, test_day3_mcp.py
│   ├── requirements.txt
│   └── .env.example
├── mcp_server/
│   ├── server.py                # Streamable HTTP ASGI server (/mcp, /health)
│   ├── bootstrap.py             # Shared backend import path helper
│   ├── auth/bearer.py           # Pure-ASGI Bearer JWT auth + ContextVar isolation
│   ├── services/commerce.py     # Thin bridge to backend services
│   └── tools/twiggy_tools.py    # Exactly 8 required MCP tools
├── dataset/
│   ├── raw/                     # Original twiggy_genie_v1.zip
│   └── extracted/               # Untouched extracted dataset files
├── scripts/analyze_dataset.py   # Pandas EDA generator
├── docs/dataset_analysis.md     # Generated EDA report
├── frontend/                    # Placeholder for future React + Vite UI
├── ARCHITECTURE.md
└── pytest.ini
```

---

## Setup Instructions (Windows PowerShell)

### 1. Create virtual environment & install dependencies

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 2. Configure environment variables

```powershell
Copy-Item backend\.env.example backend\.env
# Generate a strong JWT secret and paste it into backend\.env -> JWT_SECRET_KEY:
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

> **Never commit `backend/.env` or real secrets.**

### 3. Dataset setup

The official **Twiggy Genie v1** dataset is already extracted at `dataset/extracted/twiggy_genie_v1/` with the original archive preserved at `dataset/raw/twiggy_genie_v1.zip`.

To regenerate the Pandas dataset analysis report:

```powershell
.\.venv\Scripts\python.exe scripts\analyze_dataset.py
```

### 4. Initialize & seed the SQLite database

Seeding is idempotent — running it multiple times never duplicates rows or alters IDs (`R001`–`R120`, `D0001`–`D3000`).

```powershell
$env:PYTHONPATH="backend"
.\.venv\Scripts\python.exe -m app.database.seed
```

---

## Running the Servers

### Single-Command Startup (Recommended)

```powershell
.\scripts\start_dev.ps1
```

This creates `backend/.env` with a fresh random secret (if missing) and starts both servers in separate PowerShell windows.

### Manual Startup — A. Twiggy Commerce API (FastAPI — port `8000`)

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/api/health`
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

### Manual Startup — B. Twiggy MCP Server (Streamable HTTP — port `8001`)

```powershell
.\.venv\Scripts\uvicorn.exe mcp_server.server:app --host 127.0.0.1 --port 8001
```

- MCP endpoint: `http://127.0.0.1:8001/mcp` (requires `Authorization: Bearer <USER_JWT>`)
- MCP health check: `http://127.0.0.1:8001/health`

---

## REST API Endpoints (15 Paths / 19 Operations)

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/health` | Public | API status, DB connectivity & catalog counts |
| `POST` | `/api/auth/signup` | Public | Register account + dietary profile, return JWT |
| `POST` | `/api/auth/login` | Public | Authenticate and return Bearer JWT |
| `GET` | `/api/profile` | Bearer | Get current user's profile & constraints |
| `PUT` | `/api/profile` | Bearer | Update profile (invalidates active order previews) |
| `GET` | `/api/restaurants` | Public | Paginated search & DB-level filtering |
| `GET` | `/api/restaurants/{restaurant_id}` | Public | Restaurant detail with veg/jain availability |
| `GET` | `/api/restaurants/{restaurant_id}/menu` | Public | Paginated, filtered menu for a restaurant |
| `GET` | `/api/cart` | Bearer | Server-calculated cart, GST, fee, ETA & warnings |
| `POST` | `/api/cart/items` | Bearer | Add/set/remove dish (enforces safety checks) |
| `PUT` | `/api/cart/items/{item_id}` | Bearer | Update line item quantity (`0` removes) |
| `DELETE` | `/api/cart/items/{item_id}` | Bearer | Remove a dish from current user's cart |
| `DELETE` | `/api/cart` | Bearer | Clear current user's cart |
| `POST` | `/api/orders/preview` | Bearer | Create bound, single-use, expiring confirmation ID |
| `POST` | `/api/orders` | Bearer | Place order with valid confirmation (+ >₹2,000 flag) |
| `GET` | `/api/orders` | Bearer | List current user's order history |
| `GET` | `/api/orders/{order_id}` | Bearer | Track owned order, ETA & status history |
| `POST` | `/api/orders/{order_id}/advance-status` | Bearer | Advance simulated delivery lifecycle one step |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer | Cancel eligible order (`PLACED` / `ACCEPTED`) |

---

## Exact Eight MCP Tools

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

---

## Authentication & Creating a Test Account

No real credentials are committed in this repository. Create a test user locally via Swagger UI (`/docs`) or PowerShell:

```powershell
$body = @{
  email = "demo.veg@example.com"
  password = "ChangeMe!12345"
  full_name = "Demo Veg User"
  city = "Bengaluru"
  diet = "veg"
  allergens = @("peanut")
  max_budget_rupees = 350
  delivery_address = "Indiranagar, Bengaluru"
} | ConvertTo-Json

$resp = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/auth/signup" -ContentType "application/json" -Body $body
$TOKEN = $resp.access_token
```

Pass `Authorization: Bearer $TOKEN` on protected REST routes and on every `/mcp` call.

---

## Testing with MCP Inspector

1. Keep the MCP server running at `http://127.0.0.1:8001/mcp`.
2. Launch MCP Inspector (requires Node.js):
   ```powershell
   npx @modelcontextprotocol/inspector
   ```
3. In the Inspector UI:
   - **Transport Type:** `Streamable HTTP`
   - **URL:** `http://127.0.0.1:8001/mcp`
   - **Authentication / Custom Header:** `Authorization: Bearer <YOUR_JWT_TOKEN>`
4. Click **Connect**, then verify:
   - Initialization succeeds (`twiggy-genie-mcp`).
   - `tools/list` shows exactly the 8 tools above.
   - Removing/altering the Bearer header fails with HTTP `401`.
   - Call `search_restaurants` → `get_menu` (`R001`) → `add_to_cart` (`D0002` rejected, `D0010` rejected, `D0005` accepted) → `view_cart` → `preview_order` → `place_order` → `track_order` → `cancel_order`.

*(Note: Automated end-to-end verification using the official Python MCP client over HTTP passed in pytest; interactive GUI testing via `npx @modelcontextprotocol/inspector` is left for you to run locally.)*

---

## Running Automated Tests

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -v
```

Latest verified result: **26 passed, 0 failed** (`test_day1.py`: 11, `test_day2.py`: 8, `test_day3_mcp.py`: 2, `test_integration_and_security.py`: 5).

Verification reports:
- [DAY1_VERIFICATION.md](DAY1_VERIFICATION.md)
- [DAY2_VERIFICATION.md](DAY2_VERIFICATION.md)
- [DAY3_VERIFICATION.md](DAY3_VERIFICATION.md)

---

## Known Limitations & Assumptions

- **Simulated payments & delivery:** No real payment gateway; order status advances via `/api/orders/{order_id}/advance-status`.
- **Pricing assumptions:** Dataset contains dish prices only; flat delivery fee (₹29, free ≥ ₹499 subtotal) and GST (5%) are configurable via `.env`.
- **ETA model:** Distance-based estimate from restaurant `lat`/`lng` to user coordinates (or city centroid fallback) + `prep_minutes` + 5-min pickup buffer.
- **SQLite allergen filter:** Uses SQLite `json_each()`; migrating to PostgreSQL would replace that clause with JSONB operators.
- **Frontend UI:** Intentionally deferred beyond Days 1–3.

## AI Usage Log

- Built collaboratively with an AI coding assistant step-by-step across Phase 1 (Inspect & EDA), Day 1 (Foundation), Day 2 (Commerce & Security Backend), and Day 3 (Streamable HTTP MCP Server), with every module backed by executed automated tests.
