"""The authenticator app's codes, URI, QR code and the encryption of its secret (design `totp-authenticator`,
decisions 7 to 10). No database here.

- TOTP per RFC 6238 over HOTP (RFC 4226) with the standard library only: SHA-1, 6 digits, 30-second steps; the
  parameters every authenticator app supports, constants in code.
- `match` accepts a code for the steps t-1, t and t+1, each candidate compared in constant time, and only a step
  greater than the last accepted one (replay).
- The QR code is an SVG made locally by `segno` and returned as a `data:` URI; no online service.
- The 160-bit secret (RFC 4226 §4) is encrypted with AES-256-GCM under `ASLMS_TOTP_KEY` with the associated data
  `aslms-totp:<authenticator id>`; `ASLMS_TOTP_KEY_PREVIOUS` decrypts only. A missing or invalid key makes setup and
  code checks answer 503 `authenticator_unavailable`.
- A secret is a `Secret` (bytes with a masked `repr` and `str`), so it never reaches a log or an error text."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
import secrets
import struct
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlencode

from aslms.services.otp import OtpError

ALGORITHM = "SHA1"
DIGITS = 6
PERIOD = 30
SECRET_BYTES = 20  # 160 bits (RFC 4226 §4)
KEY_BYTES = 32
NONCE_BYTES = 12
WINDOW = (-1, 0, 1)
FINGERPRINT_LABEL = b"aslms-totp-key-id"


class AuthenticatorUnavailable(OtpError):
    """The key is missing, invalid or does not open the stored secret (503)."""

    http_status = 503
    code = "authenticator_unavailable"


class Secret(bytes):
    """A TOTP secret: plain bytes for the code computation, masked whenever printed."""

    def __repr__(self) -> str:
        return "Secret(***)"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return "Secret(***)"


def new_secret() -> Secret:
    return Secret(secrets.token_bytes(SECRET_BYTES))


def b32(secret: bytes) -> str:
    """The key as an authenticator app reads it: base32, upper case, no padding."""
    return base64.b32encode(bytes(secret)).decode("ascii").rstrip("=")


def key_text(secret: bytes) -> str:
    """The key in groups of four, for typing into the app."""
    raw = b32(secret)
    return " ".join(raw[i : i + 4] for i in range(0, len(raw), 4))


def uri(secret: bytes, account: str, issuer: str) -> str:
    """`otpauth://totp/<issuer>:<account>?secret=...&issuer=...&algorithm=SHA1&digits=6&period=30`."""
    label = quote(f"{issuer}:{account}", safe="@:")
    query = urlencode(
        {
            "secret": b32(secret),
            "issuer": issuer,
            "algorithm": ALGORITHM,
            "digits": DIGITS,
            "period": PERIOD,
        },
        quote_via=quote,
    )
    return f"otpauth://totp/{label}?{query}"


def step_at(now: datetime) -> int:
    return int(now.timestamp()) // PERIOD


def code_at(secret: bytes, step: int) -> str:
    """HOTP of the step: HMAC-SHA1, dynamic truncation (RFC 4226 §5.3), 6 digits."""
    digest = hmac.new(bytes(secret), struct.pack(">Q", int(step)), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{value % (10**DIGITS):0{DIGITS}d}"


def clean_code(code: str | None) -> str:
    """Digits only (spaces typed between groups are ignored)."""
    return "".join(ch for ch in str(code or "") if not ch.isspace())


def match(secret: bytes, code: str | None, now: datetime, last_step: int | None) -> int | None:
    """The accepted step among t-1, t, t+1 that is greater than `last_step`, or None. Every candidate is compared
    (constant time each, no early exit), so the time taken does not tell which step matched."""
    given = clean_code(code)
    if len(given) != DIGITS or not given.isdigit():
        return None
    t = step_at(now)
    found: int | None = None
    for d in WINDOW:
        step = t + d
        same = hmac.compare_digest(code_at(secret, step).encode(), given.encode())
        if same and (last_step is None or step > last_step) and found is None:
            found = step
    return found


def drift(step: int, now: datetime) -> int:
    """-1, 0 or +1: the matched step against the server's step (decision 9)."""
    return int(step) - step_at(now)


def qr_svg_data_uri(text: str) -> str:
    """The QR code of `text` as `data:image/svg+xml;base64,...` (made locally by segno)."""
    import segno

    svg = segno.make(text, error="m").svg_inline(scale=4, border=2, omitsize=True)
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


# ------------------------------------------------------------------------------------------------ the key


def _secret_value(value: Any) -> str:
    if value is None:
        return ""
    getter = getattr(value, "get_secret_value", None)
    return (getter() if getter else str(value)) or ""


def parse_key(value: Any) -> bytes | None:
    """32 bytes from URL-safe base64 (padding optional), else None."""
    text = _secret_value(value).strip()
    if not text:
        return None
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError):
        return None
    return raw if len(raw) == KEY_BYTES else None


def key_problem(settings: Any) -> str | None:
    """Why `ASLMS_TOTP_KEY` cannot be used (for preflight), never the value; None when it can."""
    text = _secret_value(getattr(settings, "aslms_totp_key", None)).strip()
    if not text:
        return "is not set"
    if parse_key(text) is None:
        return "is not 32 bytes of URL-safe base64"
    if text == _secret_value(getattr(settings, "aslms_jwt_secret", None)).strip():
        return "equals ASLMS_JWT_SECRET; the two keys must differ"
    return None


def previous_key_problem(settings: Any) -> str | None:
    """Why `ASLMS_TOTP_KEY_PREVIOUS` is wrong (a warning in preflight), never the value; None when unset or fine."""
    text = _secret_value(getattr(settings, "aslms_totp_key_previous", None)).strip()
    if not text:
        return None
    if parse_key(text) is None:
        return "is not 32 bytes of URL-safe base64; it cannot decrypt anything"
    if text == _secret_value(getattr(settings, "aslms_totp_key", None)).strip():
        return "equals ASLMS_TOTP_KEY; clear it once `aslms ops totp-rekey --apply` has run"
    return None


def fingerprint(key: bytes) -> str:
    """The first 8 hex characters of HMAC-SHA256(key, "aslms-totp-key-id"): which key encrypted a row."""
    return hmac.new(key, FINGERPRINT_LABEL, hashlib.sha256).hexdigest()[:8]


def current_key(settings: Any) -> bytes:
    key = parse_key(getattr(settings, "aslms_totp_key", None))
    if key is None or key_problem(settings) is not None:
        raise AuthenticatorUnavailable(
            "the authenticator app is not available on this server just now; try again later"
        )
    return key


def available(settings: Any) -> bool:
    return key_problem(settings) is None


def _aad(row_id: Any) -> bytes:
    return f"aslms-totp:{row_id}".encode()


def encrypt(secret: bytes, row_id: Any, settings: Any) -> tuple[bytes, bytes, str]:
    """(ciphertext, nonce, fingerprint) under the current key; 12 random bytes of nonce per encryption."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = current_key(settings)
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, bytes(secret), _aad(row_id))
    return ciphertext, nonce, fingerprint(key)


def decrypt(row: Any, settings: Any) -> Secret:
    """The secret of an authenticator row (`id`, `secret_ciphertext`, `secret_nonce`): the current key first, then
    `ASLMS_TOTP_KEY_PREVIOUS`; `AuthenticatorUnavailable` when neither opens it."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if row is None or row.secret_ciphertext is None or row.secret_nonce is None:
        raise AuthenticatorUnavailable("the authenticator app has no secret")
    keys = [current_key(settings)]
    previous = parse_key(getattr(settings, "aslms_totp_key_previous", None))
    if previous is not None and previous != keys[0]:
        keys.append(previous)
    for key in keys:
        try:
            return Secret(
                AESGCM(key).decrypt(bytes(row.secret_nonce), bytes(row.secret_ciphertext), _aad(row.id))
            )
        except InvalidTag:
            continue
    raise AuthenticatorUnavailable(
        "the authenticator app is not available on this server just now; try again later"
    )


def new_key_text() -> str:
    """A fresh key as `.env` takes it (the runbook's one-liner does the same)."""
    return base64.urlsafe_b64encode(secrets.token_bytes(KEY_BYTES)).decode("ascii")


__all__ = [
    "AuthenticatorUnavailable",
    "Secret",
    "available",
    "b32",
    "code_at",
    "current_key",
    "decrypt",
    "drift",
    "encrypt",
    "fingerprint",
    "key_problem",
    "key_text",
    "match",
    "new_secret",
    "parse_key",
    "qr_svg_data_uri",
    "step_at",
    "uri",
]
