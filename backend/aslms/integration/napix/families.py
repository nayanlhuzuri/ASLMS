"""The NAPIX court families, told apart by the API path (design `napix-window-per-family`, decision 1).

The High Court APIs (`hc-…`) and the District Court APIs (`dc-…`) have separate hourly allowances, so each family has
its own quota window. `overview/overview` belongs to the District Court family: row 293's live check (6 Dec 2026)
read Overview against the District Court allowance (998, 997, 996 between District Court calls), and the owner placed
the move in row 302 (6 Dec 2026, folded into round 2 of `manual-case-entry`). Any other path belongs to neither
window: such rows are logged and counted as calls; no window reads them.

This is the one definition: the client's rate state, the recorder's per-family remaining count and the SQL condition
of `services/napix_window.family_condition` all follow it."""

from __future__ import annotations

from typing import Literal

Family = Literal["hc", "dc"]

FAMILIES: tuple[Family, ...] = ("hc", "dc")
HC_PREFIX = "hc-"
DC_PREFIX = "dc-"
PREFIXES: dict[Family, str] = {"hc": HC_PREFIX, "dc": DC_PREFIX}
# whole paths outside the prefixes that belong to a family (row 302: Overview counts against the District Court)
EXTRA_PATHS: dict[str, Family] = {"overview/overview": "dc"}


def napix_family(api_path: str | None) -> Family | None:
    """`hc` for a path starting `hc-`, `dc` for one starting `dc-` or for Overview (a leading `/` is ignored), None for
    any other."""
    path = (api_path or "").lstrip("/")
    if path in EXTRA_PATHS:
        return EXTRA_PATHS[path]
    for family, prefix in PREFIXES.items():
        if path.startswith(prefix):
            return family
    return None


def extra_paths(family: str) -> tuple[str, ...]:
    """The whole paths outside the prefix that belong to `family` (Overview for `dc`)."""
    fam = check_family(family)
    return tuple(sorted(p for p, f in EXTRA_PATHS.items() if f == fam))


def check_family(family: str) -> Family:
    """`family` itself when it names a family; ValueError otherwise (every window reader names its family)."""
    if family not in FAMILIES:
        raise ValueError(f"unknown NAPIX family {family!r}; expected one of {FAMILIES}")
    return family  # type: ignore[return-value]
