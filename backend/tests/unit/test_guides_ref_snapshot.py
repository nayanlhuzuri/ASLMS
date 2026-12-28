"""The guides' reference snapshot (docs/software-documentation/ref.json) matches the seeded reference codes."""

import json
from pathlib import Path

from aslms.domain.reference import RETIRED_PERMISSIONS, Permission, Role

REF = Path(__file__).resolve().parents[3] / "docs" / "software-documentation" / "ref.json"


def test_guides_ref_json_matches_seed_codes() -> None:
    data = json.loads(REF.read_text(encoding="utf-8"))
    live_functions = {p.value for p in Permission} - {p.value for p in RETIRED_PERMISSIONS}
    assert {f["code"] for f in data["functions"]} == live_functions
    assert {r["code"] for r in data["roles"]} == {r.value for r in Role}
    # + cases.update_from_court (data-collection-redesign, round 4); + admin.sign_in_security (totp-authenticator)
    assert len(data["functions"]) == 65
    assert len(data["roles"]) == 10
