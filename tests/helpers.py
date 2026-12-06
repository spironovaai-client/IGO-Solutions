"""Test helpers (no side effects at import time; fixtures live in conftest.py)."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from app.admin.auth import hash_password
from app.db import session_scope
from app.models import User

ADMIN_PASSWORD = "Harbour-Crane-Signal-2026"
HR_PASSWORD = "Container-Yard-Lights-77"


def csrf_from(html: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match, "CSRF token not found in form"
    return match.group(1)


def make_user(email: str, password: str, role: str, name: str) -> int:
    with session_scope() as db:
        user = User(email=email, full_name=name, role=role, password_hash=hash_password(password))
        db.add(user)
        db.flush()
        return user.id


def login(client: TestClient, email: str, password: str):
    page = client.get("/admin/login")
    token = csrf_from(page.text)
    return client.post("/admin/login", data={"csrf_token": token, "email": email, "password": password,
                                             "next": "/admin"})


def admin_csrf(client: TestClient) -> str:
    return csrf_from(client.get("/admin").text)
