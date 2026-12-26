import os

# Les variables doivent exister AVANT d'importer main.py (fail fast).
os.environ["JWT_SECRET"] = "secret-de-test-uniquement-pour-pytest-0123456789"
os.environ.pop("ADMIN_PASSWORD", None)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from main import User, app, get_session, password_hash


@pytest.fixture
def session():
    # Base SQLite en mémoire : neuve pour chaque test, détruite à la fin.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def client(session):
    # On remplace la vraie session (tasks.db) par la session de test.
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


def make_user(client, username, password):
    response = client.post("/users", json={"username": username, "password": password})
    assert response.status_code == 201
    response = client.post("/token", data={"username": username, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def alice(client):
    return make_user(client, "alice", "alicepass1")


@pytest.fixture
def bob(client):
    return make_user(client, "bob", "bobpass123")


@pytest.fixture
def admin(client, session):
    session.add(User(username="admin", hashed_password=password_hash.hash("adminpass1"), role="admin"))
    session.commit()
    response = client.post("/token", data={"username": "admin", "password": "adminpass1"})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
