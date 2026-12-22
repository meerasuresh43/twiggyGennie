"""Real end-to-end tests for the Streamable HTTP MCP server using the official MCP client."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Generator
from typing import Any

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.core.security import create_access_token
from app.schemas.auth import SignupRequest
from app.services.auth_service import signup_user
from mcp_server.auth.bearer import set_session_factory_override
from mcp_server.server import EXPECTED_TOOL_NAMES, create_mcp_asgi_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def live_mcp_server(test_db_engine) -> Generator[tuple[str, str, str], None, None]:
    """Start the real Streamable HTTP MCP server on an ephemeral localhost port."""
    _engine, TestingSessionLocal = test_db_engine
    set_session_factory_override(TestingSessionLocal)

    # Create two isolated test users directly in the seeded test DB
    with TestingSessionLocal() as db:
        alice = signup_user(
            db,
            SignupRequest(
                email="mcp.alice@example.com",
                password="AlicePassword!1",
                full_name="Alice MCP",
                city="Bengaluru",
                diet="veg",
                allergens=["peanut"],
                max_budget_rupees=500,
                delivery_address="Indiranagar 100ft Rd, Bengaluru",
            ),
        )
        bob = signup_user(
            db,
            SignupRequest(
                email="mcp.bob@example.com",
                password="BobPassword!1",
                full_name="Bob MCP",
                city="Mumbai",
                diet="nonveg",
                allergens=[],
                max_budget_rupees=1000,
                delivery_address="Bandra West, Mumbai",
            ),
        )

    app = create_mcp_asgi_app(init_database=False)
    port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10.0
    while time.time() < deadline:
        try:
            if httpx.get(f"{base_url}/health", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        server.should_exit = True
        thread.join(timeout=3)
        raise RuntimeError("Live MCP test server did not become healthy in time.")

    try:
        yield base_url, alice.access_token, bob.access_token
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        set_session_factory_override(None)


def _parse_tool_result(result) -> dict[str, Any]:
    assert result.isError is False, f"Unexpected MCP tool error: {result}"
    if result.structuredContent:
        return result.structuredContent
    assert result.content, "Tool returned empty content"
    return json.loads(result.content[0].text)


def test_mcp_auth_rejection(live_mcp_server) -> None:
    base_url, _alice_token, _bob_token = live_mcp_server
    mcp_url = f"{base_url}/mcp"

    # Missing Bearer header
    r_missing = httpx.post(mcp_url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r_missing.status_code == 401
    assert r_missing.json()["error"]["code"] == "AUTH_REQUIRED"

    # Invalid JWT
    r_bad = httpx.post(
        mcp_url,
        headers={"Authorization": "Bearer totally.invalid.token"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert r_bad.status_code == 401
    assert r_bad.json()["error"]["code"] == "INVALID_TOKEN"

    # Expired JWT
    expired = create_access_token(user_id=999, email="old@example.com", expires_minutes=-5)
    r_exp = httpx.post(
        mcp_url,
        headers={"Authorization": f"Bearer {expired}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert r_exp.status_code == 401
    assert r_exp.json()["error"]["code"] == "TOKEN_EXPIRED"


@pytest.mark.anyio
async def test_mcp_full_streamable_http_workflow_and_isolation(live_mcp_server) -> None:
    base_url, alice_token, bob_token = live_mcp_server
    mcp_url = f"{base_url}/mcp"

    async with streamablehttp_client(
        mcp_url, headers={"Authorization": f"Bearer {alice_token}"}
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            init = await session.initialize()
            assert init.serverInfo.name == "twiggy-genie-mcp"

            # 1. Exactly the 8 required tool names with valid schemas
            tools_resp = await session.list_tools()
            names = [t.name for t in tools_resp.tools]
            assert len(names) == 8
            assert set(names) == set(EXPECTED_TOOL_NAMES)
            for tool in tools_resp.tools:
                assert tool.inputSchema is not None
                assert tool.inputSchema.get("type") == "object"

            # 2. search_restaurants respects Alice's veg + peanut allergy + Bengaluru defaults
            s_res = _parse_tool_result(
                await session.call_tool(
                    "search_restaurants",
                    {"max_price_rupees": 300, "min_spice": 2, "max_eta_minutes": 45},
                )
            )
            assert s_res["ok"] is True
            assert len(s_res["data"]["items"]) > 0
            for rest in s_res["data"]["items"]:
                assert rest["is_open"] is True
                assert rest["city"] == "Bengaluru"
                for dish in rest["matching_dishes"]:
                    assert dish["veg_type"] == "veg"
                    assert "peanut" not in (dish["allergens"] or [])
                    assert dish["price_paise"] <= 30000
                    assert dish["spice_level"] >= 2

            # 3. get_menu shows user-specific eligibility flags
            m_res = _parse_tool_result(await session.call_tool("get_menu", {"restaurant_id": "R001"}))
            assert m_res["ok"] is True
            by_id = {d["id"]: d for d in m_res["data"]["items"]}
            assert by_id["D0002"]["is_eligible_for_user"] is False  # nonveg
            assert by_id["D0010"]["is_eligible_for_user"] is False  # peanut
            assert by_id["D0005"]["is_eligible_for_user"] is True  # safe veg

            # 4. add_to_cart blocks nonveg & peanut on backend
            bad_veg = _parse_tool_result(await session.call_tool("add_to_cart", {"dish_id": "D0002"}))
            assert bad_veg["ok"] is False
            assert bad_veg["error_code"] == "DIET_VIOLATION_VEG"

            bad_nut = _parse_tool_result(await session.call_tool("add_to_cart", {"dish_id": "D0010"}))
            assert bad_nut["ok"] is False
            assert bad_nut["error_code"] == "ALLERGEN_VIOLATION"

            # 5. add_to_cart safe dish + view_cart
            add_ok = _parse_tool_result(
                await session.call_tool("add_to_cart", {"dish_id": "D0005", "quantity": 1})
            )
            assert add_ok["ok"] is True
            assert add_ok["data"]["total_paise"] == 32930

            cart = _parse_tool_result(await session.call_tool("view_cart", {}))
            assert cart["ok"] is True
            assert cart["data"]["item_count"] == 1
            assert cart["data"]["total_paise"] == 32930

            # 6. preview_order returns single-use confirmation_id
            prev = _parse_tool_result(await session.call_tool("preview_order", {}))
            assert prev["ok"] is True
            conf_id = prev["data"]["confirmation_id"]
            assert conf_id.startswith("cnf_")

            # 7. place_order succeeds once, blocks reuse
            placed = _parse_tool_result(
                await session.call_tool("place_order", {"confirmation_id": conf_id})
            )
            assert placed["ok"] is True
            order_id = placed["data"]["id"]
            assert placed["data"]["status"] == "PLACED"

            reused = _parse_tool_result(
                await session.call_tool("place_order", {"confirmation_id": conf_id})
            )
            assert reused["ok"] is False
            assert reused["error_code"] == "CONFIRMATION_ALREADY_USED"

            # 8. track_order works for Alice
            tracked = _parse_tool_result(
                await session.call_tool("track_order", {"order_id": order_id})
            )
            assert tracked["ok"] is True
            assert tracked["data"]["id"] == order_id
            assert tracked["data"]["status"] == "PLACED"

    # 9. Bob cannot track or cancel Alice's order via MCP
    async with streamablehttp_client(
        mcp_url, headers={"Authorization": f"Bearer {bob_token}"}
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as bob_session:
            await bob_session.initialize()
            bob_track = _parse_tool_result(
                await bob_session.call_tool("track_order", {"order_id": order_id})
            )
            assert bob_track["ok"] is False
            assert bob_track["error_code"] == "ORDER_NOT_FOUND"

            bob_cancel = _parse_tool_result(
                await bob_session.call_tool("cancel_order", {"order_id": order_id})
            )
            assert bob_cancel["ok"] is False
            assert bob_cancel["error_code"] == "ORDER_NOT_FOUND"

    # 10. Alice cancels her own order cleanly
    async with streamablehttp_client(
        mcp_url, headers={"Authorization": f"Bearer {alice_token}"}
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as alice_session:
            await alice_session.initialize()
            cancelled = _parse_tool_result(
                await alice_session.call_tool(
                    "cancel_order", {"order_id": order_id, "reason": "Changed my mind"}
                )
            )
            assert cancelled["ok"] is True
            assert cancelled["data"]["status"] == "CANCELLED"
