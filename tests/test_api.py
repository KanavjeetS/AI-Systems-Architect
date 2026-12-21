from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from synapse_x.api import create_app
from synapse_x.llm import FakeLLM


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(cors_origins=["http://localhost:3000"]))


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {
        "status": "healthy",
        "service": "synapse-x",
        "version": "0.2.0",
        "llm": "none",
    }


def test_dashboard_served(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "SYNAPSE-X" in response.text


def test_build_returns_all_stages_and_files(client: TestClient) -> None:
    response = client.post("/build", json={"prompt": "Build a todo API and deploy it with docker"})
    assert response.status_code == 200
    body = response.json()
    assert set(body["stages"]) == {"1_parent_analysis", "2_dev_agent", "3_devops_agent", "4_doctor_healing"}
    assert body["stages"]["1_parent_analysis"]["metadata"]["engine"] == "rule-based"
    assert {"main.py", "requirements.txt", "Dockerfile", ".github/workflows/ci.yml"} <= set(body["files"])
    assert body["files"]["main.py"] == body["stages"]["4_doctor_healing"]["healed_code"]
    assert "mcp_activity" not in body  # the simulated activity feed is gone
    assert next(e["event"] for e in body["logs"]) == "pipeline_complete"


def test_build_skips_stages_the_plan_does_not_need(client: TestClient) -> None:
    body = client.post("/build", json={"prompt": "Deploy with docker"}).json()
    assert body["stages"]["2_dev_agent"] == {"agent": "dev_agent", "skipped": True}
    assert body["stages"]["4_doctor_healing"]["skipped"] is True
    assert "main.py" not in body["files"]


@pytest.mark.parametrize("prompt", ["", "ab", "x" * 2001])
def test_build_validates_prompt(client: TestClient, prompt: str) -> None:
    assert client.post("/build", json={"prompt": prompt}).status_code == 422


def test_logs_validation_and_filtering(client: TestClient) -> None:
    client.post("/build", json={"prompt": "Build a todo API"})
    assert client.get("/logs", params={"limit": 0}).status_code == 422
    assert client.get("/logs", params={"limit": 501}).status_code == 422
    assert client.get("/logs", params={"level": "loud"}).status_code == 422
    entries = client.get("/logs", params={"agent": "dev_agent"}).json()
    assert entries
    assert all(e["agent"] == "dev_agent" for e in entries)


def test_mcp_servers_lists_real_tools(client: TestClient) -> None:
    servers = {s["name"]: s for s in client.get("/mcp/servers").json()}
    assert set(servers) == {"synapse-x-repo", "synapse-x-review"}
    assert {t["name"] for t in servers["synapse-x-repo"]["tools"]} == {
        "read_dependency_manifest",
        "component_inventory",
        "check_design_doc_file",
    }
    assert {t["name"] for t in servers["synapse-x-review"]["tools"]} == {
        "check_design_doc",
        "audit_python_service",
        "plan_system",
        "scaffold_service",
    }


def test_cors_allows_only_configured_origins(client: TestClient) -> None:
    ok = client.options("/build", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:3000"
    bad = client.options("/build", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


def test_llm_engine_reported() -> None:
    client = TestClient(create_app(llm=FakeLLM([]), cors_origins=[]))
    assert client.get("/health").json()["llm"] == "fake"
    body = client.post("/build", json={"prompt": "Build a todo API"}).json()
    assert body["metadata"]["engine"] == "rule-based"  # FakeLLM had no answer, so it fell back
    assert body["stages"]["1_parent_analysis"]["notes"]
