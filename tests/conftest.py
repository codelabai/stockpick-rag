import pytest
from fastapi.testclient import TestClient

from app.index import KnowledgeIndex
from app.main import _hits, app
from app.memory import ConversationStore
from app.rag import RagService


@pytest.fixture(scope="session")
def index():
    return KnowledgeIndex().build()


@pytest.fixture()
def service(index):
    return RagService(index, store=ConversationStore(redis_url=""))


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def login(client):
    _hits.clear()

    def _login(username="kim.pb"):
        r = client.post("/auth/login", json={"username": username, "password": "demo1234"})
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return _login
