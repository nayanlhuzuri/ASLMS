"""Design `totp-authenticator`, decisions 3 to 5 (unit): the method registry, `sms` planned and unavailable, `email`
never listed, the default when the settings table is empty. `method_for` against a database and the catalogue's counts
are in tests/db/test_sign_in_security.py and test_auth_methods.py."""

from __future__ import annotations

import pytest

from aslms.domain.reference import SecondFactor
from aslms.services import second_factor as sf


def test_registry_and_optional_codes():
    assert set(sf.METHODS) == set(SecondFactor)
    assert sf.METHODS[SecondFactor.EMAIL].optional is False and sf.METHODS[SecondFactor.EMAIL].sends_code
    assert sf.METHODS[SecondFactor.TOTP].optional is True and not sf.METHODS[SecondFactor.TOTP].sends_code
    assert sf.optional_codes() == {"totp"} or list(sf.optional_codes()) == ["totp"]
    assert sf.handler("totp") is sf.TotpMethod and sf.handler(SecondFactor.EMAIL) is sf.EmailMethod


def test_sms_is_planned_and_unavailable():
    assert "sms" in sf.PLANNED and "sms" not in {m.value for m in SecondFactor}
    assert sf.PLANNED["sms"].label == "Text Message (SMS)" and len(sf.PLANNED["sms"].needs) == 3
    with pytest.raises(sf.SignInSecurityError) as e:
        sf.validate(None, ["sms"], "a reason")
    assert e.value.code == "method_not_available" and e.value.http_status == 422


@pytest.mark.parametrize("methods", [["email"], ["EMAIL"], [" Email "]])
def test_email_cannot_be_listed(methods):
    with pytest.raises(sf.SignInSecurityError) as e:
        sf.validate(None, methods, "a reason")
    assert e.value.code == "bad_field"


@pytest.mark.parametrize("reason", [None, "", "ab", "x" * 501])
def test_reason_length(reason):
    with pytest.raises(sf.SignInSecurityError) as e:
        sf.validate(None, [], reason)
    assert e.value.code == "bad_field"


def test_defaults():
    assert sf.DEFAULT_METHODS == ("totp",)
    assert sf._summary(None)["version"] == 0 and sf._summary(None)["methods_enabled"] == ["totp"]
