import pytest


@pytest.mark.asyncio
async def test_auth_endpoints_removed(client):
    # Phase 8: no login/registration surface exists.
    assert (await client.post("/auth/login", json={
        "username": "x", "password": "y"})).status_code in (404, 405)
    assert (await client.get("/api/agents")).status_code == 200  # open locally


@pytest.mark.asyncio
async def test_owner_auto_provisioned(client, auth):
    r = await client.get("/api/founder/context", headers=auth)
    assert r.status_code == 200
    assert r.json()["username"] == "founder"


@pytest.mark.asyncio
async def test_agents_registered(client, auth):
    r = await client.get("/api/agents", headers=auth)
    assert r.status_code == 200
    agents = r.json()["agents"]
    assert len(agents) == 15
    ids = {a["id"] for a in agents}
    assert "executive" in ids and "lead_gen" in ids and "technology" in ids


@pytest.mark.asyncio
async def test_brain_write_and_search(client, auth):
    r = await client.post("/api/brain/records", headers=auth, json={
        "kind": "goal", "subject_key": "primary-business",
        "content": "Sell digital ordering to Kolkata cafes"})
    assert r.status_code == 200
    r2 = await client.get("/api/brain/search?q=cafes", headers=auth)
    assert any("cafes" in rec["content"] for rec in r2.json()["records"])


@pytest.mark.asyncio
async def test_agent_enable_disable(client, auth):
    assert (await client.post("/api/agents/research/disable",
                              headers=auth)).status_code == 200
    agents = (await client.get("/api/agents", headers=auth)).json()["agents"]
    assert next(a for a in agents if a["id"] == "research")["enabled"] is False
    await client.post("/api/agents/research/enable", headers=auth)


@pytest.mark.asyncio
async def test_settings_roundtrip(client, auth):
    r = await client.put("/api/settings", headers=auth,
                         json={"values": {"briefing_hour": "9"}})
    assert r.json()["settings"]["briefing_hour"] == "9"


@pytest.mark.asyncio
async def test_docs_disabled(client):
    # No public API schema surface in single-owner mode.
    assert (await client.get("/docs")).status_code == 404
    assert (await client.get("/openapi.json")).status_code == 404
