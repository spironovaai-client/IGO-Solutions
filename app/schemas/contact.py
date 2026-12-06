"""Contact form validation."""

from __future__ import annotations

import re
import unicodedata

from pydantic import BaseModel, ConfigDict, EmailStr, Field, ValidationError, field_validator

SUBJECTS: dict[str, str] = {
    "general": "General enquiry",
    "demo": "Product demonstration",
    "services": "Services and consulting",
    "partnership": "Partnership",
    "careers": "Careers",
    "tenders": "Tenders",
    "other": "Other",
}

FIELD_LABELS = {
    "full_name": "Full name",
    "email": "Email address",
    "phone": "Phone number",
    "company": "Company name",
    "subject": "Subject",
    "interest": "Product or service of interest",
    "message": "Message",
    "privacy_consent": "Privacy consent",
}

FRIENDLY_DEFAULTS = {
    "full_name": "Please enter your full name.",
    "email": "Please enter a valid email address, for example name@company.com.",
    "phone": "Please enter a valid phone number or leave this field empty.",
    "company": "Please enter your company name.",
    "subject": "Please choose a subject.",
    "interest": "Please choose an option from the list.",
    "message": "Please enter a message of at least 20 characters.",
    "privacy_consent": "Please confirm that you have read the privacy notice.",
}

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_PHONE = re.compile(r"^[0-9+()\-.\s]{6,30}$")
_URL = re.compile(r"https?://|www\.", re.I)


def _single_line(v: str) -> str:
    v = unicodedata.normalize("NFC", v).strip()
    if "\n" in v or "\r" in v or _CONTROL.search(v):
        raise ValueError("must be a single line of text")
    return re.sub(r"\s+", " ", v)


class ContactForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    full_name: str = Field(min_length=2, max_length=100)
    email: EmailStr = Field(max_length=254)
    phone: str | None = Field(default=None, max_length=30)
    company: str = Field(min_length=2, max_length=120)
    subject: str
    interest: str | None = None
    message: str = Field(min_length=20, max_length=5000)
    privacy_consent: bool

    @field_validator("full_name", "company")
    @classmethod
    def _one_line(cls, v: str) -> str:
        return _single_line(v)

    @field_validator("phone", "interest", mode="before")
    @classmethod
    def _blank_to_none(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v is not None and not _PHONE.match(v):
            raise ValueError("invalid phone number")
        return v

    @field_validator("subject")
    @classmethod
    def _subject(cls, v: str) -> str:
        if v not in SUBJECTS:
            raise ValueError("unknown subject")
        return v

    @field_validator("message")
    @classmethod
    def _message(cls, v: str) -> str:
        v = _CONTROL.sub("", unicodedata.normalize("NFC", v))
        if len(_URL.findall(v)) > 3:
            raise ValueError("too many links")
        return v

    @field_validator("privacy_consent", mode="before")
    @classmethod
    def _consent(cls, v: object) -> bool:
        if v in (True, "on", "true", "1", "yes"):
            return True
        raise ValueError("consent required")


class ContactSubmission(ContactForm):
    subject_label: str
    interest_label: str | None = None


def friendly_errors(exc: ValidationError) -> dict[str, str]:
    """Map pydantic errors to one human-readable message per field."""
    errors: dict[str, str] = {}
    for err in exc.errors():
        field = str(err["loc"][0]) if err["loc"] else "form"
        if field in errors:
            continue
        msg = FRIENDLY_DEFAULTS.get(field, "Please check this field.")
        if field == "message":
            ctx_msg = str(err.get("msg", ""))
            if "too many links" in ctx_msg:
                msg = "Please include no more than three links in your message."
            elif err["type"] == "string_too_long":
                msg = "Please keep your message under 5,000 characters."
        if field in ("full_name", "company") and "single line" in str(err.get("msg", "")):
            msg = f"{FIELD_LABELS[field]} must be a single line of text."
        errors[field] = msg
    return errors
