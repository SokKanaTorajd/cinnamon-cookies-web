"""Shared pytest configuration, isolated SQLite DB setup, and reusable Admin helpers."""

from __future__ import annotations

import os
import re
import tempfile

# Configure isolated SQLite test database BEFORE importing any app modules
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["DATABASE_URL_UNPOOLED"] = f"sqlite:///{_tmp_db.name}"
os.environ["ENV"] = "development"
os.environ["ADMIN_PIN"] = "2468"
os.environ["SECRET_KEY"] = "test-secret-key-for-cinnamon-cookies-suite-123456"
os.environ["ADMIN_WA_NUMBER"] = "6281234567890"

import pytest
from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def initialize_test_db():
    init_db(force=True)
    yield


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "CSRF token not found in HTML response"
    return match.group(1)


def login_admin(client: TestClient, *, pin: str = "2468", ip: str = "10.50.0.1"):
    res = client.post(
        "/admin/login",
        data={"pin": pin},
        headers={"x-forwarded-for": ip},
        follow_redirects=False,
    )
    return res
