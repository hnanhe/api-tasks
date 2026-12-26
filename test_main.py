import base64
import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from main import JWT_ALGORITHM, JWT_SECRET


# ---------- Santé ----------

def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ---------- Comptes ----------

def test_register(client):
    response = client.post("/users", json={"username": "alice", "password": "alicepass1"})
    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "alice"
    assert body["role"] == "user"
    assert "password" not in body and "hashed_password" not in body


def test_register_duplicate_username(client, alice):
    response = client.post("/users", json={"username": "alice", "password": "autrepass1"})
    assert response.status_code == 409


def test_register_short_password(client):
    response = client.post("/users", json={"username": "bob", "password": "court"})
    assert response.status_code == 422


def test_login_wrong_password(client, alice):
    response = client.post("/token", data={"username": "alice", "password": "mauvais"})
    assert response.status_code == 401


def test_login_unknown_user(client):
    response = client.post("/token", data={"username": "fantome", "password": "peuimporte"})
    assert response.status_code == 401


def test_me(client, alice):
    response = client.get("/users/me", headers=alice)
    assert response.status_code == 200
    assert response.json()["username"] == "alice"


# ---------- Jetons invalides ----------

def test_no_token(client):
    response = client.get("/users/me")
    assert response.status_code == 401


def test_forged_token(client, alice):
    header, payload, signature = alice["Authorization"].removeprefix("Bearer ").split(".")
    data = json.loads(base64.urlsafe_b64decode(payload + "=="))
    data["role"] = "admin"
    forged_payload = base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()
    forged = f"{header}.{forged_payload}.{signature}"

    response = client.get("/users/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401


def test_expired_token(client, alice):
    expired = jwt.encode(
        {"sub": "alice", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    response = client.get("/users/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401


# ---------- Tâches : création et lecture ----------

def test_create_task_requires_auth(client):
    response = client.post("/tasks", json={"title": "Anonyme"})
    assert response.status_code == 401


def test_create_and_read_task(client, alice):
    response = client.post("/tasks", json={"title": "  Apprendre pytest  "}, headers=alice)
    assert response.status_code == 201
    task = response.json()
    assert task["title"] == "Apprendre pytest"
    assert task["completed"] is False

    response = client.get(f"/tasks/{task['id']}")
    assert response.status_code == 200
    assert response.json() == task


@pytest.mark.parametrize("title", ["", "     ", "a" * 101])
def test_invalid_title(client, alice, title):
    response = client.post("/tasks", json={"title": title}, headers=alice)
    assert response.status_code == 422


def test_unknown_task(client):
    response = client.get("/tasks/999")
    assert response.status_code == 404


# ---------- Tâches : droits ----------

@pytest.fixture
def alice_task(client, alice):
    return client.post("/tasks", json={"title": "Tâche d'Alice"}, headers=alice).json()


def test_owner_can_patch(client, alice, alice_task):
    response = client.patch(f"/tasks/{alice_task['id']}", json={"completed": True}, headers=alice)
    assert response.status_code == 200
    assert response.json()["completed"] is True
    assert response.json()["title"] == "Tâche d'Alice"


def test_other_user_cannot_edit(client, bob, alice_task):
    response = client.patch(f"/tasks/{alice_task['id']}", json={"completed": True}, headers=bob)
    assert response.status_code == 403


def test_admin_can_edit_any_task(client, admin, alice_task):
    response = client.put(f"/tasks/{alice_task['id']}", json={"title": "Revu par l'admin"}, headers=admin)
    assert response.status_code == 200
    assert response.json()["title"] == "Revu par l'admin"


def test_put_requires_title(client, alice, alice_task):
    response = client.put(f"/tasks/{alice_task['id']}", json={"completed": True}, headers=alice)
    assert response.status_code == 422


def test_user_cannot_delete(client, alice, alice_task):
    response = client.delete(f"/tasks/{alice_task['id']}", headers=alice)
    assert response.status_code == 403


def test_admin_can_delete(client, admin, alice_task):
    response = client.delete(f"/tasks/{alice_task['id']}", headers=admin)
    assert response.status_code == 204

    response = client.get(f"/tasks/{alice_task['id']}")
    assert response.status_code == 404
