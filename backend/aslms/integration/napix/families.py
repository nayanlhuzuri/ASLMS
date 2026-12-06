"""The NAPIX court families, told apart by the API path (design `napix-window-per-family`, decision 1).

The High Court APIs (`hc-…`) and the District Court APIs (`dc-…`) have separate hourly allowances, so each family has
its own quota window. Any other path (today only `overview/overview`) belongs to neither window: since 3 Nov 2026 an
Overview reading has not been a reading of the High Court allowance, and which allowance it counts against is not
proven yet (decision 2). Rows with no family are logged and counted as calls as before; no window reads them.

This is the one definition: the client's rate state, the recorder's per-family remaining count and the SQL condition
of `services/napix_window.family_condition` all follow it."""

from __future__ import annotations

from typing import Literal

Family = Literal["hc", "dc"]

FAMILIES: tuple[Family, ...] = ("hc", "dc")
HC_PREFIX = "hc-"
DC_PREFIX = "dc-"
PREFIXES: dict[Family, str] = {"hc": HC_PREFIX, "dc": DC_PREFIX}


def napix_family(api_path: str | None) -> Family | None:
    """`hc` for a path starting `hc-`, `dc` for one starting `dc-` (a leading `/` is ignored), None for any other."""
    path = (api_path or "").lstrip("/")
    for family, prefix in PREFIXES.items():
        if path.startswith(prefix):
            return family
    return None


def check_family(family: str) -> Family:
    """`family` itself when it names a family; ValueError otherwise (every window reader names its family)."""
    if family not in FAMILIES:
        raise ValueError(f"unknown NAPIX family {family!r}; expected one of {FAMILIES}")
    return family  # type: ignore[return-value]
