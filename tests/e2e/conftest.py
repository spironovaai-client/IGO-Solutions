"""Starts the app with uvicorn on a free port for Playwright browser tests."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
E2E_ADMIN = {"email": "e2e.admin@igosolutions.eu", "password": "E2E-Harbour-Crane-2026"}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def live_server():
    port = _free_port()
    tmp = Path(tempfile.mkdtemp(prefix="igo-e2e-"))
    env = {**os.environ, "ENVIRONMENT": "test", "EMAIL_BACKEND": "console",
           "CONTACT_MIN_FILL_SECONDS": "0", "CONTACT_RATE_LIMIT": "100",
           "SECRET_KEY": "e2e-secret-key-0123456789abcdef-0123456789",
           "DATABASE_URL": f"sqlite:///{tmp / 'e2e.db'}", "MEDIA_DIR": str(tmp / "media"),
           "IGO_ADMIN_PASSWORD": E2E_ADMIN["password"]}
    env.pop("TEST_DATABASE_URL", None)
    for args in (["init-db"], ["create-user", "--email", E2E_ADMIN["email"], "--name", "E2E Admin", "--role", "admin"]):
        subprocess.run([sys.executable, "-m", "app.cli", *args], cwd=ROOT, env=env, check=True,
                       stdout=subprocess.DEVNULL)
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT, env=env,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "/healthz", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        proc.terminate()
        raise RuntimeError("server did not start")
    yield url
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="session")
def base_url(live_server):
    return live_server
