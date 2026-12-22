# DAY 2 Verification Report — Commerce Backend & Security

**Status:** VERIFIED (PASS)  
**Verified At:** 2026-12-22

## 1. Endpoints Verified in Live OpenAPI Schema (`/openapi.json`)
All 15 REST paths registered with zero duplicates:
- `GET /api/health`
- `POST /api/auth/signup`, `POST /api/auth/login`
- `GET /api/profile`, `PUT /api/profile`
- `GET /api/restaurants`, `GET /api/restaurants/{restaurant_id}`, `GET /api/restaurants/{restaurant_id}/menu`
- `GET /api/cart`, `POST /api/cart/items`, `PUT /api/cart/items/{item_id}`, `DELETE /api/cart/items/{item_id}`, `DELETE /api/cart`
- `POST /api/orders/preview`, `POST /api/orders`, `GET /api/orders`, `GET /api/orders/{order_id}`, `POST /api/orders/{order_id}/advance-status`, `POST /api/orders/{order_id}/cancel`

## 2. Security & Business Logic Verified
- **Password security:** Argon2id (`pwdlib[argon2]`); DB never stores plaintext passwords.
- **JWT auth:** `PyJWT` (`HS256`, `sub`, `iat`, `exp`, `type="access"`). Missing, malformed, and expired tokens return `401`.
- **Production guard:** `Settings.validate_runtime_security()` refuses startup if `APP_ENV=production` uses a weak or placeholder `JWT_SECRET_KEY`.
- **Dietary & allergen safety (`is_dish_allowed` & `validate_cart_safety`):**
  - Blocks `nonveg` for `veg` and `egg` users.
  - Allows `veg` and `egg` for `egg` users.
  - Enforces `jain_friendly=True` + `veg` for `jain` users.
  - Blocks allergen conflicts case-insensitively.
  - Fails closed if `dish.allergens` is `None`.
  - Rejects closed restaurants (`R013`, etc.) with `409 RESTAURANT_CLOSED`.
- **Server-side pricing:** Integer paise math (`₹29` delivery, free ≥ `₹499`, `5%` GST with `Decimal ROUND_HALF_UP`, `₹2,000` high-value extra confirmation).
- **Confirmation binding & anti-duplication:** Cryptographic single-use `confirmation_id` stored as SHA-256 hash; bound to `user_id`, `cart_hash`, and `constraints_hash`; invalidated on cart or profile edits; atomic conditional SQL `UPDATE` prevents race-condition reuse; `idempotency_key` deduplicates retries.
- **User isolation:** Cross-user cart item updates/deletes, order reads, order cancellations, and confirmation reuse all return `404`.
- **Prompt injection defense:** `R023` (`221B Baker Street`) and `R007`/`R077` descriptions never alter delivery address or hide other open restaurants.

## 3. Automated Test Results
Included in `.\.venv\Scripts\python.exe -m pytest backend\tests -v` (**26 passed, 0 failed in 9.61s**):
- `test_day2.py`: **8/8 passed**
- `test_integration_and_security.py`: **5/5 passed** (covers `resolved_database_url`, prod JWT guard, `validate_cart_safety`, `egg` diet, REST↔MCP shared state, prompt injection resistance, and high-value > ₹2,000 confirmation)
