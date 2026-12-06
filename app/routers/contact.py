"""Contact page and form handling.

Works with and without JavaScript:
* without JS the form posts normally; errors re-render the page, success uses
  POST/Redirect/GET to /contact/thank-you;
* with JS (Accept: application/json) the same endpoint returns JSON.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.dependencies import client_ip, contact_rate_limiter, csrf, email_service, render, repo
from app.schemas.contact import SUBJECTS, ContactForm, ContactSubmission, friendly_errors
from app.security import CSRF_COOKIE, CSRF_FIELD, HONEYPOT_FIELD
from app.seo import PageMeta, crumbs
from app.services.email_service import EmailDeliveryError, EmailUnavailableError

router = APIRouter()
log = logging.getLogger("igo.contact")


def interest_groups() -> list[tuple[str, list[tuple[str, str]]]]:
    content = repo()
    return [
        ("Products", [(f"product:{p.slug}", p.name) for p in content.products.published()]),
        ("Services", [(f"service:{s.slug}", s.title) for s in content.services.published()]),
    ]


def interest_label(value: str | None) -> str | None:
    if not value:
        return None
    for _, options in interest_groups():
        for key, label in options:
            if key == value:
                return label
    return None


def _set_token_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        CSRF_COOKIE, token, max_age=s.contact_token_max_age_seconds, path="/contact",
        httponly=True, samesite="lax", secure=s.is_production,
    )


def _contact_page(request: Request, *, values: dict | None = None, errors: dict | None = None,
                  form_error: str | None = None, status_code: int = 200) -> Response:
    content = repo()
    page = content.pages.contact
    token = csrf().issue()
    meta = PageMeta(title=page.seo.title or "Contact Us", description=page.seo.description,
                    path="/contact", breadcrumbs=crumbs(("Contact", "/contact")), nav_key="contact")
    response = render(
        request, "contact.html", meta, status_code=status_code, page=page,
        values=values or {}, errors=errors or {}, form_error=form_error, csrf_token=token,
        csrf_field=CSRF_FIELD, honeypot_field=HONEYPOT_FIELD, subjects=SUBJECTS,
        interest_groups=interest_groups(), email_available=email_service().available,
        dev_email=email_service().is_development_backend,
    )
    response.headers["Cache-Control"] = "no-store"
    _set_token_cookie(response, token)
    return response


@router.get("/contact", name="contact")
async def contact_page(request: Request, subject: str | None = None, interest: str | None = None):
    values = {}
    if subject in SUBJECTS:
        values["subject"] = subject
    if interest_label(interest):
        values["interest"] = interest
    return _contact_page(request, values=values)


@router.get("/contact/thank-you", name="contact_thanks")
async def contact_thanks(request: Request):
    meta = PageMeta(title="Thank you", description="Thank you for contacting IGO Solutions. "
                    "Our team will review your enquiry and respond as soon as possible.",
                    path="/contact/thank-you", noindex=True,
                    breadcrumbs=crumbs(("Contact", "/contact"), ("Thank you", "/contact/thank-you")))
    return render(request, "contact_thanks.html", meta,
                  dev_email=email_service().is_development_backend)


@router.post("/contact", name="contact_submit")
async def contact_submit(request: Request):
    s = get_settings()
    site = repo().pages.site
    wants_json = "application/json" in request.headers.get("accept", "")
    form = await request.form(max_files=0, max_fields=40)  # no uploads on the contact form
    data = {k: v for k, v in form.items() if isinstance(v, str)}
    values = {k: v for k, v in data.items() if k not in (CSRF_FIELD, HONEYPOT_FIELD)}

    def fail(status: int, message: str, errors: dict | None = None) -> Response:
        if wants_json:
            token = csrf().issue()
            resp = JSONResponse({"ok": False, "message": message, "errors": errors or {},
                                 "csrf_token": token}, status_code=status)
            _set_token_cookie(resp, token)
            return resp
        return _contact_page(request, values=values, errors=errors, form_error=message,
                             status_code=status)

    def succeed() -> Response:
        if wants_json:
            return JSONResponse({
                "ok": True,
                "message": "Thank you. Your message has been sent and our team will respond as soon as possible.",
                "development": email_service().is_development_backend,
            })
        return RedirectResponse("/contact/thank-you", status_code=303)

    # 1. Honeypot: silently accept so bots learn nothing; nothing is sent.
    if data.get(HONEYPOT_FIELD):
        log.info("contact honeypot triggered from %s", client_ip(request))
        return succeed()

    # 2. CSRF + minimum fill time.
    check = csrf().verify(data.get(CSRF_FIELD), request.cookies.get(CSRF_COOKIE),
                          min_age=s.contact_min_fill_seconds, max_age=s.contact_token_max_age_seconds)
    if not check.ok:
        if check.reason == "too_fast":
            return fail(400, "That was very quick. Please review your message and submit it again.")
        if check.reason == "expired":
            return fail(400, "This form expired. Please submit it again.")
        return fail(403, "We could not verify this form submission. Please reload the page and try again.")

    # 3. Field validation.
    try:
        form_data = ContactForm.model_validate(values)
    except ValidationError as exc:
        return fail(422, "Please correct the highlighted fields.", friendly_errors(exc))
    label = interest_label(form_data.interest)
    if form_data.interest and label is None:
        return fail(422, "Please correct the highlighted fields.",
                    {"interest": "Please choose an option from the list."})

    # 4. Rate limit accepted submissions per client (may query the database: run off the event loop).
    allowed, retry_after = await run_in_threadpool(contact_rate_limiter().hit, client_ip(request))
    if not allowed:
        minutes = max(1, round(retry_after / 60))
        return fail(429, f"You have sent several messages in a short time. Please try again in about "
                         f"{minutes} minute{'s' if minutes != 1 else ''} or email {site.email}.")

    # 5. Deliver. Never report success unless delivery succeeded.
    submission = ContactSubmission(**form_data.model_dump(), subject_label=SUBJECTS[form_data.subject],
                                   interest_label=label)
    try:
        await email_service().send_contact(submission)
    except EmailUnavailableError:
        return fail(503, f"Online enquiries are temporarily unavailable. Please email {site.email} "
                         f"or call {site.phone}.")
    except EmailDeliveryError:
        return fail(502, f"Sorry, we could not send your message just now. Please try again later, "
                         f"or email {site.email} directly.")
    return succeed()
