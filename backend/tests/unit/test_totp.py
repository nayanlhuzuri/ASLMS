"""Design `totp-authenticator`, "Tests" (unit): RFC 6238 codes, the window and replay, the URI, the key text, the QR
code, the encryption of the secret under `ASLMS_TOTP_KEY` (with the row id as associated data and the previous key for
decryption) and the masked `Secret`."""

from __future__ import annotations

import base64
import inspect
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from aslms.services import totp

RFC_SECRET = b"12345678901234567890"  # RFC 6238 appendix B, SHA-1
KEY = base64.urlsafe_b64encode(b"k" * 32).decode()
OLD = base64.urlsafe_b64encode(b"o" * 32).decode()


def settings(key=KEY, previous=None, jwt="j" * 48):
    return SimpleNamespace(aslms_totp_key=key, aslms_totp_key_previous=previous, aslms_jwt_secret=jwt)


def at(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


@pytest.mark.parametrize(
    ("seconds", "code"),
    [
        (59, "287082"),
        (1111111109, "081804"),
        (1111111111, "050471"),
        (1234567890, "005924"),
        (2000000000, "279037"),
        (20000000000, "353130"),
    ],
)
def test_rfc_6238_sha1_vectors(seconds, code):
    assert totp.code_at(RFC_SECRET, totp.step_at(at(seconds))) == code


def test_window_accepts_one_step_either_side_and_refuses_two():
    now = at(1234567890)
    t = totp.step_at(now)
    for d in (-1, 0, 1):
        assert totp.match(RFC_SECRET, totp.code_at(RFC_SECRET, t + d), now, None) == t + d
    for d in (-2, 2):
        assert totp.match(RFC_SECRET, totp.code_at(RFC_SECRET, t + d), now, None) is None
    assert totp.drift(t + 1, now) == 1 and totp.drift(t - 1, now) == -1


def test_replay_refuses_a_step_not_above_the_last_one():
    now = at(1234567890)
    t = totp.step_at(now)
    code = totp.code_at(RFC_SECRET, t)
    assert totp.match(RFC_SECRET, code, now, t - 1) == t
    assert totp.match(RFC_SECRET, code, now, t) is None
    assert totp.match(RFC_SECRET, totp.code_at(RFC_SECRET, t - 1), now, t - 1) is None
    assert totp.match(RFC_SECRET, totp.code_at(RFC_SECRET, t + 1), now, t) == t + 1


def test_bad_shapes_never_match_and_spaces_are_ignored():
    now = at(1234567890)
    code = totp.code_at(RFC_SECRET, totp.step_at(now))
    assert totp.match(RFC_SECRET, f"{code[:3]} {code[3:]}", now, None) is not None
    for bad in (None, "", "12345", "1234567", "abcdef"):
        assert totp.match(RFC_SECRET, bad, now, None) is None


def test_every_candidate_is_compared_in_constant_time():
    source = inspect.getsource(totp.match)
    assert "compare_digest" in source and "return found" in source
    assert "break" not in source


def test_uri_shape_and_parameters():
    secret = totp.new_secret()
    u = totp.uri(secret, "officer@example.org", "ASLMS")
    parsed = urlparse(u)
    assert parsed.scheme == "otpauth" and parsed.netloc == "totp"
    assert parsed.path == "/ASLMS:officer@example.org"
    q = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    assert q == {
        "secret": totp.b32(secret),
        "issuer": "ASLMS",
        "algorithm": "SHA1",
        "digits": "6",
        "period": "30",
    }
    assert len(secret) == 20 and "=" not in totp.b32(secret)


def test_key_text_groups_of_four():
    secret = bytes(range(20))
    text = totp.key_text(secret)
    groups = text.split(" ")
    assert "".join(groups) == totp.b32(secret) and len(groups) == 8
    assert all(len(g) == 4 for g in groups)


def test_qr_code_is_an_svg_data_uri():
    data = totp.qr_svg_data_uri("otpauth://totp/ASLMS:a@example.org?secret=AAAA")
    assert data.startswith("data:image/svg+xml;base64,")
    svg = base64.b64decode(data.split(",", 1)[1]).decode()
    assert svg.startswith("<svg") and "</svg>" in svg


def test_encrypt_decrypt_round_trip_and_associated_data():
    secret = totp.new_secret()
    row_id = uuid.uuid4()
    ct, nonce, fp = totp.encrypt(secret, row_id, settings())
    assert len(nonce) == 12 and bytes(secret) not in ct
    row = SimpleNamespace(id=row_id, secret_ciphertext=ct, secret_nonce=nonce)
    assert bytes(totp.decrypt(row, settings())) == bytes(secret)
    moved = SimpleNamespace(id=uuid.uuid4(), secret_ciphertext=ct, secret_nonce=nonce)
    with pytest.raises(totp.AuthenticatorUnavailable):
        totp.decrypt(moved, settings())
    _, nonce2, _ = totp.encrypt(secret, row_id, settings())
    assert nonce2 != nonce


def test_previous_key_decrypts_and_fingerprints_differ():
    secret = totp.new_secret()
    row_id = uuid.uuid4()
    ct, nonce, fp_old = totp.encrypt(secret, row_id, settings(key=OLD))
    row = SimpleNamespace(id=row_id, secret_ciphertext=ct, secret_nonce=nonce)
    with pytest.raises(totp.AuthenticatorUnavailable):
        totp.decrypt(row, settings())
    assert bytes(totp.decrypt(row, settings(previous=OLD))) == bytes(secret)
    fp_new = totp.fingerprint(totp.parse_key(KEY))
    assert fp_old != fp_new and len(fp_new) == 8
    assert fp_old == totp.fingerprint(totp.parse_key(OLD))


def test_missing_or_bad_key_is_unavailable():
    for key in (None, "", "short", "j" * 48):
        assert not totp.available(settings(key=key))
        with pytest.raises(totp.AuthenticatorUnavailable) as e:
            totp.encrypt(totp.new_secret(), uuid.uuid4(), settings(key=key))
        assert e.value.http_status == 503 and e.value.code == "authenticator_unavailable"
    assert totp.key_problem(settings(key=KEY, jwt=KEY)).startswith("equals ASLMS_JWT_SECRET")
    assert totp.key_problem(settings()) is None
    assert totp.parse_key(totp.new_key_text()) is not None


def test_secret_is_masked_when_printed():
    secret = totp.new_secret()
    b = totp.b32(secret)
    for text in (repr(secret), str(secret), f"{secret}", f"{secret!r}", repr([secret])):
        assert "***" in text and b not in text and bytes(secret).hex() not in text
