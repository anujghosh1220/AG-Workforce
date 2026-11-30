"""Coverage for custom agents (16+), data/document tools, outputs API,
integrations registry and diagnostics."""
import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.users import User
from app.services.outputs import list_documents, read_file, save_document
from app.tools.builtin import csv_parse
from app.tools.registry import ToolContext


# ---------- custom agents ----------

@pytest.mark.asyncio
async def test_custom_agent_lifecycle(client, auth):
    body = {
        "id": "data_analyst", "name": "Data Analyst",
        "division": "Custom", "role": "Analyses CSV and numeric data.",
        "system_prompt": "You are a data analyst agent. Analyse provided data carefully.",
        "tools": ["brain_search", "brain_write", "csv_parse", "calculate",
                  "submit_result"],
        "can_delegate_to": ["research"],
        "model_name": "qwen2.5:3b",
    }
    r = await client.post("/api/agents", headers=auth, json=body)
    assert r.status_code == 201, r.text
    agent = r.json()["agent"]
    assert agent["custom"] is True and agent["id"] == "data_analyst"

    # appears in roster
    agents = (await client.get("/api/agents", headers=auth)).json()["agents"]
    assert any(a["id"] == "data_analyst" for a in agents)
    assert len(agents) == 16

    # invalid tool rejected
    bad = dict(body, id="bad_agent", tools=["submit_result", "rm_rf"])
    assert (await client.post("/api/agents", headers=auth,
                              json=bad)).status_code == 400

    # missing submit_result rejected
    bad2 = dict(body, id="bad_agent2", tools=["brain_search"])
    assert (await client.post("/api/agents", headers=auth,
                              json=bad2)).status_code == 400

    # patch + delete
    r = await client.patch("/api/agents/data_analyst", headers=auth,
                           json={"temperature": 0.2})
    assert r.status_code == 200 and r.json()["agent"]["custom"] is True
    r = await client.delete("/api/agents/data_analyst", headers=auth)
    assert r.status_code == 200
    assert (await client.get("/api/agents/data_analyst",
                             headers=auth)).status_code == 404


@pytest.mark.asyncio
async def test_static_agent_not_deletable(client, auth):
    assert (await client.delete("/api/agents/research",
                                headers=auth)).status_code == 404


# ---------- tools ----------

@pytest.mark.asyncio
async def test_csv_parse_tool():
    ctx = ToolContext(user_id=1, agent_id="research")
    out = await csv_parse(ctx, {"csv_text":
        "name,revenue,city\nAcme,100,kolkata\nBeta,200,delhi\nGamma,,mum"})
    import json
    data = json.loads(out)
    assert data["ok"] and data["data"]["row_count"] == 3
    cols = {c["name"]: c for c in data["data"]["columns"]}
    assert cols["revenue"]["numeric"] is True
    assert cols["revenue"]["max"] == 200


@pytest.mark.asyncio
async def test_save_output_and_list(client, auth):
    async with SessionLocal() as db:
        u = (await db.execute(select(User))).scalars().first()
        res = await save_document(
            db, user_id=u.id, title="Test Report", content="# Hello\nworld",
            kind="report", source_agent="research", mission_id=None)
        await db.commit()
        assert res["filename"].endswith(".md")
        content = read_file(res["filename"])
        assert content and "Hello" in content
        docs = await list_documents(db, u.id)
        assert any(d["title"] == "Test Report" for d in docs["documents"])
        assert any(f["name"] == res["filename"] for f in docs["files"])

    r = await client.get("/api/outputs", headers=auth)
    assert r.status_code == 200
    assert any(d["title"] == "Test Report" for d in r.json()["documents"])

    r = await client.get("/api/outputs/file/Test-Report", headers=auth)
    # filename is slugged with timestamp — fetch actual name from listing
    files = r.json() if r.status_code == 200 else None
    listing = (await client.get("/api/outputs", headers=auth)).json()
    name = next(f["name"] for f in listing["files"]
                if f["name"].startswith("test-report"))
    r2 = await client.get(f"/api/outputs/file/{name}", headers=auth)
    assert r2.status_code == 200 and "Hello" in r2.text
    # traversal blocked
    assert (await client.get("/api/outputs/file/..%2F..%2Fetc",
                             headers=auth)).status_code in (404, 400)


# ---------- system surfaces ----------

@pytest.mark.asyncio
async def test_integrations_and_diagnostics(client, auth):
    r = await client.get("/api/integrations", headers=auth)
    assert r.status_code == 200
    names = {i["name"] for i in r.json()["integrations"]}
    assert {"ollama", "tavily", "duckduckgo", "embeddings",
            "email_send"} <= names
    # external actions honestly unavailable
    ext = {i["name"]: i for i in r.json()["integrations"]}
    assert ext["email_send"]["available"] is False

    r = await client.get("/api/system/diagnostics", headers=auth)
    assert r.status_code == 200
    d = r.json()
    assert d["database"]["type"] == "sqlite"
    assert "agents" in d["table_counts"] or "missions" in d["table_counts"]

    r = await client.get("/api/tools", headers=auth)
    assert r.status_code == 200
    tools = {t["name"]: t for t in r.json()["tools"]}
    assert "csv_parse" in tools and "save_output" in tools
    assert "executive" in tools["save_output"]["agents"]


@pytest.mark.asyncio
async def test_backup_endpoint(client, auth):
    r = await client.post("/api/system/backup", headers=auth)
    # sqlite temp db exists -> should succeed
    assert r.status_code == 200, r.text
    assert r.json()["bytes"] > 0
