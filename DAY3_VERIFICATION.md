# DAY 3 Verification Report — Remote Streamable HTTP MCP Server

**Status:** VERIFIED (PASS — automated official Python MCP client; interactive GUI Inspector pending manual run)  
**Verified At:** 2026-12-22

## 1. Server & Transport
- **Implementation:** `mcp_server/server.py` using official Python MCP SDK **`mcp 1.30.0`** (`FastMCP`).
- **Transport:** Streamable HTTP (`stateless_http=True`, `json_response=True`) at `/mcp`.
- **Auth Middleware:** `mcp_server/auth/bearer.py` (`MCPBearerAuthMiddleware` — pure ASGI, request-scoped `ContextVar` user isolation).
- **Shared Services:** Directly reuses `backend/app/services/` and the single resolved SQLite DB (`backend/twiggy_genie.db`).

## 2. Exact Eight Required MCP Tools
Verified via live MCP `tools/list`:
1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

Every tool exposes a valid JSON Schema `inputSchema` (`type: "object"`) and typed `ToolEnvelope` output.

## 3. Live Endpoint Checks
- `GET http://127.0.0.1:8001/health` → `200 OK`: `{"status": "ok", "service": "twiggy-genie-mcp", "transport": "streamable-http", "endpoint": "/mcp", "tools_count": 8}`
- Unauthenticated `POST http://127.0.0.1:8001/mcp` → `401 Unauthorized` (`AUTH_REQUIRED`)
- Invalid JWT & expired JWT → `401 Unauthorized` (`INVALID_TOKEN` / `TOKEN_EXPIRED`)

## 4. Automated End-to-End MCP Tests (Official Python SDK Client)
Executed via `.\.venv\Scripts\python.exe -m pytest backend\tests -v` (**26 passed, 0 failed**):
- `test_day3_mcp.py`: **2/2 passed**
  - Auth rejection (`401` missing, invalid, expired token).
  - Full `streamablehttp_client` + `ClientSession` handshake (`twiggy-genie-mcp`).
  - Exact 8 tool names & non-empty schemas.
  - `search_restaurants` filters to open Bengaluru veg peanut-free dishes under budget & spice constraints.
  - `get_menu` (`R001`) marks `D0002` (chicken) & `D0010` (peanut) ineligible, `D0005` eligible.
  - `add_to_cart` blocks `D0002` (`DIET_VIOLATION_VEG`) & `D0010` (`ALLERGEN_VIOLATION`), accepts `D0005`.
  - `view_cart` matches exact server total (`32930` paise = `₹329.30`).
  - `preview_order` issues single-use `confirmation_id` without creating an order.
  - `place_order` creates order once, blocks reuse (`CONFIRMATION_ALREADY_USED`).
  - `track_order` returns live status & history for owner.
  - Cross-user isolation: Bob gets `ORDER_NOT_FOUND` on Alice's `track_order` & `cancel_order`.
  - `cancel_order` cancels Alice's eligible `PLACED` order.
- `test_integration_and_security.py`: verified REST↔MCP shared cart/order state, closed restaurant `R013` rejected (`RESTAURANT_CLOSED`), different-restaurant conflict (`DIFFERENT_RESTAURANT_IN_CART`), `mode="set"` + `quantity=0` removal, prompt-injection immunity (`R023` never changes delivery address to `221B Baker Street`), and high-value (> ₹2,000) double confirmation via MCP.

## 5. Manual MCP Inspector Note
Interactive GUI testing using `npx @modelcontextprotocol/inspector` has **not** been executed here (instructions are in `README.md`). Remember to restart any MCP server process launched before the `resolved_database_url` fix so both servers share `backend/twiggy_genie.db`.
