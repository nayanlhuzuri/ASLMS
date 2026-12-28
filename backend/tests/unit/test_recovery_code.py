"""Design `totp-authenticator`, decision 11 (unit): the recovery code's format, its randomness source, normalisation
(case, spaces, dashes, I / L / O) and the argon2 check."""

from __future__ import annotations

import inspect
import re

from aslms.services import authenticators as a

SHAPE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{5}(-[0-9A-HJKMNP-TV-Z]{5}){3}$")


def test_format_is_twenty_crockford_characters_in_four_groups():
    codes = {a.new_recovery_code() for _ in range(50)}
    assert len(codes) == 50
    for c in codes:
        assert len(c) == 20 and SHAPE.match(a.format_recovery(c)), c


def test_randomness_comes_from_secrets():
    assert "secrets." in inspect.getsource(a.new_recovery_code)


def test_normalisation():
    code = a.format_recovery(a.new_recovery_code())
    raw = code.replace("-", "")
    assert a.normalise_recovery(code) == raw
    assert a.normalise_recovery(code.lower()) == raw
    assert a.normalise_recovery(" ".join(code.split("-"))) == raw
    assert a.normalise_recovery("ILO00-11111-22222-33333") == "11000111112222233333"
    assert a.normalise_recovery("il000-11111-22222-33333") == "11000111112222233333"
    assert a.normalise_recovery("") is None and a.normalise_recovery(None) is None
    assert a.normalise_recovery("ABCDE") is None


def test_argon2_hash_and_verify():
    code = a.format_recovery(a.new_recovery_code())
    h = a.hash_recovery(a.normalise_recovery(code))
    assert h.startswith("$argon2id$") and code not in h
    assert a.recovery_matches(h, code)
    assert a.recovery_matches(h, code.lower().replace("-", " "))
    assert not a.recovery_matches(h, a.new_recovery_code())
    assert not a.recovery_matches(h, None)
