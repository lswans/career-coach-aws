from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

import coach.api as api_module
from coach.api import create_app
from coach.search import SearchResult
from tests.conftest import FakeGiftExtractor, FakeSearch, ScriptedChatModel

ETSY_HIT = SearchResult(
    "Handmade speckled mug",
    "https://www.etsy.com/listing/123456/handmade-speckled-mug",
    "A small-batch stoneware mug for tea and slow mornings.",
)
PEOPLE = [
    {
        "name": "Maya",
        "likes": ["pottery", "tea"],
        "brands": ["Fellow"],
        "stores": ["Etsy"],
        "hints": "She just moved into her first apartment.",
    },
    {
        "name": "Alex",
        "likes": ["climbing", "sci-fi"],
        "brands": [],
        "stores": ["REI"],
        "hints": "Training for a first outdoor trip.",
    },
]


@pytest.fixture
def chat_model():
    return ScriptedChatModel()


@pytest.fixture
def extractor():
    return FakeGiftExtractor()


@pytest.fixture
def search():
    return FakeSearch({"pottery": [ETSY_HIT]})


@pytest.fixture
def client(settings, store, chat_model, extractor, search, monkeypatch):
    monkeypatch.setattr(api_module, "model_status",
                        lambda s: {"reachable": True, "model_ready": True, "detail": "ok"})
    models = {"chat": chat_model, "extract": extractor}
    return TestClient(create_app(settings=settings, store=store, model_factory=models.__getitem__, search=search))


def events_of(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def save_people(client, people=None):
    return client.put("/api/users/local-user/recipients", json={"recipients": people or PEOPLE})


def test_health_describes_the_helper_not_a_memory_service(client):
    body = client.get("/api/health").json()
    assert body["knowledge_backend"] == "local"
    assert body["provider"] == "bedrock" and body["model"] == "test-model"
    assert body["web_search"] == "fake"
    assert body["rules"] == {"max_recipients": 5, "max_hints_chars": 1200}
    assert "memory_backend" not in body


def test_health_names_the_ergo_model_readably(settings, store, search, monkeypatch):
    monkeypatch.setattr(api_module, "model_status", lambda s: {
        "model": "us.amazon.ergo-1.0", "reachable": True, "model_ready": False,
        "detail": "Amazon Bedrock is still checking this model."})
    body = TestClient(create_app(settings=settings, store=store, search=search)).get("/api/health").json()
    assert (body["model"], body["model_id"]) == ("Ergo 1.0", "us.amazon.ergo-1.0")
    assert body["model_status"]["model_ready"] is False


def test_setup_saves_up_to_five_people_with_stable_ids(client):
    first = save_people(client)
    assert first.status_code == 200, first.text
    saved = first.json()["recipients"]
    assert [r["name"] for r in saved] == ["Maya", "Alex"]
    assert saved[0]["likes"] == ["pottery", "tea"]
    assert len({r["id"] for r in saved}) == 2

    edited = [dict(saved[0], likes=["ceramics"]), dict(saved[1])]
    second = save_people(client, edited).json()["recipients"]
    assert [r["id"] for r in second] == [r["id"] for r in saved]
    assert second[0]["likes"] == ["ceramics"]


def test_setup_rejects_six_people_and_bad_ids(client):
    response = save_people(client, [{"name": f"Person {n}"} for n in range(6)])
    assert response.status_code == 422
    response = client.put("/api/users/local-user/recipients",
                          json={"recipients": [{"id": "../escape", "name": "Bad"}]})
    assert response.status_code == 422


def test_bad_user_id_is_rejected(client):
    assert client.get("/api/users/Bad_User!/knowledge").status_code == 400


def test_ideas_are_grouped_by_person_and_use_real_product_links(client, chat_model, extractor):
    saved = save_people(client).json()["recipients"]
    maya = saved[0]
    chat_model.turns = [
        {"tool": "search_retailer", "input": {"retailer": "etsy", "query": "pottery tea"}},
        {"text": "A handmade mug fits Maya."},
    ]
    response = client.post("/api/users/local-user/ideas", json={"recipient_id": maya["id"]})
    assert response.status_code == 200, response.text
    events = events_of(response)
    assert events[0] == {"type": "started", "recipient_ids": [maya["id"]]}
    assert events[-1]["type"] == "done"
    idea_event = next(e for e in events if e["type"] == "ideas")
    assert idea_event["recipient_name"] == "Maya"
    assert [i["url"] for i in idea_event["items"]] == [ETSY_HIT.url]
    assert len(idea_event["items"][0]["description"].split()) == 15
    stored = client.get("/api/users/local-user/knowledge").json()
    assert [i["recipient_id"] for i in stored["ideas"]] == [maya["id"]]
    assert "OBSERVED PRODUCT LINKS" in extractor.prompts[0]


def test_ideas_require_at_least_one_person(client):
    response = client.post("/api/users/local-user/ideas", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "RECIPIENTS_REQUIRED"


def test_chat_routes_to_the_named_persons_agent_and_returns_sources(client, chat_model, search):
    saved = save_people(client, [PEOPLE[0]]).json()["recipients"]
    maya_id = saved[0]["id"]
    chat_model.turns = [
        {"tool": f"shop_for_{maya_id.replace('-', '_')}", "input": {"input": "Find Maya a pottery gift"}},
        {"tool": "search_retailer", "input": {"retailer": "etsy", "query": "pottery"}},
        {"text": "A handmade speckled mug fits Maya."},
        {"text": "Maya would like a handmade speckled mug from Etsy."},
    ]
    response = client.post("/api/users/local-user/chat",
                           json={"message": "Find something for Maya", "session_id": "s1"})
    assert response.status_code == 200, response.text
    events = events_of(response)
    assert events[0]["type"] == "agents" and events[0]["items"][0]["name"] == "Maya"
    assert {"type": "tool", "name": f"shop_for_{maya_id.replace('-', '_')}",
            "label": "Maya's shopper"} in events
    sources = next(e for e in events if e["type"] == "sources")
    assert sources["items"] == [{"title": ETSY_HIT.title, "url": ETSY_HIT.url}]
    assert events[-1]["type"] == "done" and "Maya" in events[-1]["text"]


def test_chat_history_is_session_local(client, chat_model):
    save_people(client, [PEOPLE[0]])
    chat_model.turns = [{"text": "Noted."}]
    client.post("/api/users/local-user/chat", json={"message": "Maya loves tea", "session_id": "same"})
    chat_model.turns = [{"text": "You said Maya loves tea."}]
    client.post("/api/users/local-user/chat", json={"message": "What did I say?", "session_id": "same"})
    seen = json.dumps(chat_model.calls[-1]["messages"])
    assert "Maya loves tea" in seen and "What did I say?" in seen


def test_cors_preflight_allows_local_ui_and_private_network(client):
    response = client.options("/api/users/local-user/chat", headers={
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
        "Access-Control-Request-Private-Network": "true",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers.get("access-control-allow-private-network") == "true"
    blocked = client.options("/api/health", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "GET",
    })
    assert blocked.status_code == 400