# DAY 1 Verification Report — Foundation

**Status:** VERIFIED (PASS)  
**Verified At:** 2026-12-22

## 1. Dataset Verification (`twiggy_genie_v1`)
- Original archive preserved at `dataset/raw/twiggy_genie_v1.zip` (`87,361` bytes).
- Unmodified extracted files at `dataset/extracted/twiggy_genie_v1/` (`restaurants.json`/`.csv`, `dishes.json`/`.csv`, `intents.json`, `README.md`).
- Pandas EDA script: `scripts/analyze_dataset.py` → report at `docs/dataset_analysis.md`.
- Actual verified counts:
  - Restaurants: **120** (`R001`–`R120`) — 111 open, 9 closed (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`)
  - Dishes: **3,000** (`D0001`–`D3000`) — 25 per restaurant, 0 orphan foreign keys
  - Cities (20 each): Bengaluru, Chennai, Delhi, Hyderabad, Mumbai, Pune
  - Cuisines (8): South Indian, Chinese, Street Food, Healthy, North Indian, Seafood, Biryani, Desserts
  - `veg_type`: `veg` (2,032), `nonveg` (775), `egg` (193); `jain_friendly`: 768
  - `spice_level`: **0–5** (430 dishes at level `0`, contradicting README's `1–5` note)
  - Prompt injections audited: **8** restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`)
  - Exact duplicate dish rows (ignoring `id`): **2** (`D0763 == D0774`, `D2284 == D2286`), preserved to keep IDs intact

## 2. Database & Seeding Verification
- Resolved single SQLite database: `backend/twiggy_genie.db` (`Settings.resolved_database_url` prevents root vs `backend/` split-brain).
- All 10 SQLAlchemy tables present: `users`, `user_profiles`, `restaurants`, `dishes`, `carts`, `cart_items`, `order_previews`, `orders`, `order_items`, `order_status_history`.
- Foreign key check (`PRAGMA foreign_key_check`): **`[]` (0 violations)**.
- Idempotent seed test (2 consecutive CLI runs):
  - Run 1: `restaurants_inserted: 120`, `dishes_inserted: 3000`
  - Run 2: `restaurants_inserted: 0`, `dishes_inserted: 0` (`120` / `3000` total)

## 3. Live API Verification
- `GET http://127.0.0.1:8000/api/health` → `200 OK` (`database_connected: true`, `restaurants_count: 120`, `dishes_count: 3000`)
- `GET http://127.0.0.1:8000/docs` → `200 OK` (Swagger UI)
- `GET http://127.0.0.1:8000/api/restaurants?city=Bengaluru&page_size=2` → `200 OK` (`total: 20`)

## 4. Automated Test Results
Command: `.\.venv\Scripts\python.exe -m pytest backend\tests\test_day1.py -v`
- Included in full suite run: **`test_day1.py`: 11/11 passed** (health, Swagger/OpenAPI, idempotent seed, IDs & paise pricing, city pagination, open filter, cuisine+rating filter, veg/price/spice/allergen menu filter, `spice_level=0`, 404 envelope, empty search message).
