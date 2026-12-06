"""Input hygiene shared by the admin forms and the content pipeline.

* `clean_text` normalises Unicode and removes characters that are invisible or that change
  how surrounding text is displayed: control characters, bidirectional overrides
  ("Trojan Source" style spoofing), byte-order marks. Joiners used by Indic scripts are kept.
* `is_person_name` accepts letters from any alphabet plus the punctuation real names use.
* `linkedin_profile_url` accepts only https links to a LinkedIn profile, normalised.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit

# Bidirectional embedding/override/isolate controls and the BOM.
_INVISIBLE = dict.fromkeys(map(ord, "‪‫‬‭‮⁦⁧⁨⁩﻿"))
_LINE_SEPARATORS = {ord(" "): "\n", ord(" "): "\n\n", ord("\x85"): "\n"}


def clean_text(value: str) -> str:
    """NFC-normalised text without control or direction-changing characters (\\n and \\t kept)."""
    value = unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n"))
    value = value.translate(_LINE_SEPARATORS).translate(_INVISIBLE)
    return "".join(ch for ch in value if ch in "\n\t" or unicodedata.category(ch) != "Cc")


NAME_PUNCTUATION = set(" .'’-")


def is_person_name(value: str) -> bool:
    """Letters (any script, including combining marks) separated by spaces, apostrophes,
    hyphens or full stops. Rejects digits, symbols, markup and URLs."""
    if not value or not value[0].isalpha():
        return False
    return all(ch.isalpha() or unicodedata.category(ch).startswith("M") or ch in NAME_PUNCTUATION
               for ch in value)


ROLE_RE = re.compile(r"^[\w][\w &,.'’()/+-]*$", re.UNICODE)


def is_job_title(value: str) -> bool:
    """Job titles: letters, digits and & , . ' ( ) / + - (e.g. "HR & Admin Manager")."""
    return bool(ROLE_RE.match(value)) and "_" not in value


LINKEDIN_HOSTS = re.compile(r"^(?:[a-z]{2,3}\.|www\.)?linkedin\.com$")
LINKEDIN_PATH = re.compile(r"^/in/[A-Za-z0-9\-_%]{3,100}/?$")


def linkedin_profile_url(value: str) -> str | None:
    """Return a normalised https://www.linkedin.com/in/<name> URL, or None if not acceptable."""
    value = value.strip()
    if not value or len(value) > 300 or any(ch.isspace() for ch in value):
        return None
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if (parts.scheme != "https" or port is not None or parts.username or parts.password
            or not LINKEDIN_HOSTS.match(host) or not LINKEDIN_PATH.match(parts.path)):
        return None
    return urlunsplit(("https", "www.linkedin.com", parts.path.rstrip("/"), "", ""))
