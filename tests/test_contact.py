"""Contact form: validation, CSRF, spam controls, rate limiting and delivery truthfulness."""

from __future__ import annotations

import time

import pytest

from app import dependencies
from app.config import get_settings
from app.security import CsrfTokens
from app.services import email_service as email_module
from app.services.email_service import EmailDeliveryError, EmailService

JSON = {"Accept": "application/json"}


def test_contact_page_sets_csrf_cookie(client):
    resp = client.get("/contact")
    assert resp.status_code == 200
    cookie = resp.headers["set-cookie"]
    assert "igo_csrf=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert resp.headers["cache-control"] == "no-store"


def test_valid_submission_without_js_redirects_and_writes_outbox(client, contact_form):
    _, payload = contact_form
    resp = client.post("/contact", data=payload)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/contact/thank-you"
    files = list(email_module.OUTBOX.glob("*.eml"))
    assert len(files) == 1
    body = files[0].read_text()
    assert "Ada Lovelace" in body and "i-CATS" in body and "Reply-To: Ada Lovelace <ada@example.com>" in body


def test_valid_submission_with_js_returns_json(client, contact_form):
    _, payload = contact_form
    resp = client.post("/contact", data=payload, headers=JSON)
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True and data["development"] is True


@pytest.mark.parametrize("field,value,expected", [
    ("full_name", "", "full_name"),
    ("email", "not-an-email", "email"),
    ("phone", "call me maybe", "phone"),
    ("company", "", "company"),
    ("subject", "hacking", "subject"),
    ("message", "too short", "message"),
    ("privacy_consent", "", "privacy_consent"),
    ("full_name", "Line one\nLine two", "full_name"),
    ("interest", "product:does-not-exist", "interest"),
])
def test_field_validation(client, contact_form, field, value, expected):
    _, payload = contact_form
    payload[field] = value
    resp = client.post("/contact", data=payload, headers=JSON)
    assert resp.status_code == 422
    data = resp.json()
    assert data["ok"] is False and expected in data["errors"]
    assert data["csrf_token"], "a fresh token is issued after a failed attempt"
    assert not list(email_module.OUTBOX.glob("*.eml"))


def test_validation_errors_rerender_accessibly_without_js(client, contact_form):
    _, payload = contact_form
    payload["email"] = "nope"
    resp = client.post("/contact", data=payload)
    assert resp.status_code == 422
    html = resp.text
    assert 'aria-invalid="true"' in html
    assert "Please enter a valid email address" in html
    assert 'value="Ada Lovelace"' in html, "submitted values are preserved"


def test_too_many_links_rejected(client, contact_form):
    _, payload = contact_form
    payload["message"] = "See http://a.example http://b.example http://c.example http://d.example now"
    data = client.post("/contact", data=payload, headers=JSON).json()
    assert "message" in data["errors"]


def test_missing_csrf_is_rejected(client, contact_form):
    _, payload = contact_form
    payload.pop("csrf_token")
    resp = client.post("/contact", data=payload, headers=JSON)
    assert resp.status_code == 403
    assert not list(email_module.OUTBOX.glob("*.eml"))


def test_forged_csrf_is_rejected(client, contact_form):
    _, payload = contact_form
    payload["csrf_token"] = CsrfTokens("some-other-secret").issue()
    resp = client.post("/contact", data=payload, headers=JSON)
    assert resp.status_code == 403


def test_csrf_cookie_must_match(client, contact_form):
    _, payload = contact_form
    client.cookies.set("igo_csrf", CsrfTokens(get_settings().secret_key.get_secret_value()).issue())
    resp = client.post("/contact", data=payload, headers=JSON)
    assert resp.status_code == 403


def test_csrf_token_rules():
    tokens = CsrfTokens("secret")
    t = tokens.issue(now=1000.0)
    assert tokens.verify(t, t, min_age=3, max_age=60, now=1010).ok
    assert tokens.verify(t, t, min_age=3, max_age=60, now=1001).reason == "too_fast"
    assert tokens.verify(t, t, min_age=3, max_age=60, now=2000).reason == "expired"
    assert tokens.verify(t, t + "x", min_age=0, max_age=60, now=1001).reason == "mismatch"
    forged = t[:-2] + ("11" if t.endswith("00") else "00")  # always differs from the real signature
    assert tokens.verify(forged, forged, min_age=0, max_age=60, now=1001).reason == "signature"


def test_too_fast_submission_is_rejected(client, contact_form, monkeypatch):
    _, payload = contact_form
    monkeypatch.setattr(get_settings(), "contact_min_fill_seconds", 30.0)
    resp = client.post("/contact", data=payload, headers=JSON)
    assert resp.status_code == 400
    assert "quick" in resp.json()["message"]


def test_honeypot_accepts_silently_without_sending(client, contact_form):
    _, payload = contact_form
    payload["website_url"] = "http://spam.example"
    resp = client.post("/contact", data=payload, headers=JSON)
    assert resp.status_code == 200 and resp.json()["ok"] is True
    assert not list(email_module.OUTBOX.glob("*.eml"))


def test_rate_limit(client, contact_form, monkeypatch):
    _, payload = contact_form
    limiter = dependencies.contact_rate_limiter()
    monkeypatch.setattr(limiter, "limit", 2)
    for _ in range(2):
        assert client.post("/contact", data=payload, headers=JSON).status_code == 200
    resp = client.post("/contact", data=payload, headers=JSON)
    assert resp.status_code == 429
    assert "try again" in resp.json()["message"]


def test_delivery_failure_is_reported_not_hidden(client, contact_form, monkeypatch):
    _, payload = contact_form

    async def boom(self, sub):
        raise EmailDeliveryError("smtp down")

    monkeypatch.setattr(EmailService, "send_contact", boom)
    resp = client.post("/contact", data=payload, headers=JSON)
    assert resp.status_code == 502
    data = resp.json()
    assert data["ok"] is False and "could not send" in data["message"]
    resp_html = client.post("/contact", data={**payload, "csrf_token": data["csrf_token"]})
    assert resp_html.status_code == 502
    html = resp_html.text
    assert "could not send your message" in html
    assert "data-form-success hidden" in html, "success state must stay hidden"
    assert not list(email_module.OUTBOX.glob("*.eml"))


def test_disabled_backend_reports_unavailable(client, contact_form, monkeypatch):
    _, payload = contact_form
    monkeypatch.setattr(dependencies.email_service().settings, "email_backend", "disabled")
    try:
        resp = client.post("/contact", data=payload, headers=JSON)
        assert resp.status_code == 503
        assert "temporarily unavailable" in resp.json()["message"]
    finally:
        monkeypatch.undo()


def test_rate_limiter_window():
    from app.security import RateLimiter
    rl = RateLimiter(limit=2, window_seconds=10)
    assert rl.hit("ip", now=0)[0] and rl.hit("ip", now=1)[0]
    allowed, retry = rl.hit("ip", now=2)
    assert not allowed and retry > 0
    assert rl.hit("ip", now=11.5)[0], "old hits expire"


def test_production_settings_guardrails(monkeypatch):
    from pydantic import ValidationError

    from app.config import Settings
    with pytest.raises(ValidationError):
        Settings(environment="production", secret_key="short", email_backend="smtp")
    with pytest.raises(ValidationError):
        Settings(environment="production", secret_key="x" * 40, email_backend="console")
    with pytest.raises(ValidationError):  # SQLite is refused in production
        Settings(environment="production", secret_key="x" * 40, email_backend="smtp",
                 smtp_host="smtp.example.com", database_url="sqlite:///x.db")
    ok = Settings(environment="production", secret_key="x" * 40, email_backend="smtp",
                  smtp_host="smtp.example.com", database_url="postgresql://igo:pw@db/igo")
    assert ok.hsts_enabled and not ok.show_content_placeholders and ok.indexable
    _ = time  # keep import for clarity of time-based tests
