"""District Court APIs (`dc-*`; docs/napix_integration_notes.md §10, design `manual-case-entry`, round 1).

One method per API on the same `NapixClient` as the High Court (one token, one encryption, one recorder), input
strings in the order of the eCourts Open API Specification v1.3 and paths exactly as the gateway stubs in
`docs/specs/napix/dc/` give them (`basePath` + path, case-sensitive: `dc-cnr-api/cnr` is lower case and the order API
really is spelt `dc-oreder-api`). Answers are returned decrypted, numbered lists converted; wrapper keys are read as
observed live (`state`, `district`, `court`, `cases1`, `casenos`). Typed records come with the DC coverage addendum
(round 2); nothing is mapped here, so nothing is dropped.

No application path calls this client yet (round 1): only the operator's probe `backend/tools/dc_probe.py` does."""

from __future__ import annotations

from datetime import date
from typing import Any

from aslms.integration.napix.client import NapixClient, NapixResult, nested_list
from aslms.integration.napix.hc import rows_of, search_rows

# key -> (path after the base URL, method)
API: dict[str, tuple[str, str]] = {
    "state": ("dc-state-api/state", "GET"),
    "district": ("dc-district-api/district", "GET"),
    "court_complex": ("dc-court-complex-api/courtComplex", "GET"),
    "court_list": ("dc-court-list-api/courtList", "GET"),
    "case_type": ("dc-casetype-master-api/casetypeMaster", "GET"),
    "cnr": ("dc-cnr-api/cnr", "GET"),
    "current_status": ("dc-current-status-api/currentStatus", "POST"),
    "show_business": ("dc-show-business-api/showBusiness", "GET"),
    "order": ("dc-oreder-api/order", "GET"),
    "case_number": ("dc-case-number-api/caseSearch", "GET"),
    "filing_number": ("dc-filing-number-api/filingNumber", "GET"),
}

# spec §5.5.4: at most 500 CNRs per Current Status call; the High Court gateway answered HTTP 414 above about 300
# (notes §7), and the District Court gateway is the same, so the lower bound holds until a larger batch is seen
MAX_STATUS_CNRS = 300


def _fmt(d: date) -> str:
    return d.strftime("%Y-%m-%d")


def _cnr(cnr: str) -> str:
    return cnr.strip().upper()


def status_rows(data: Any) -> list[dict[str, Any]]:
    """Current Status answers `{"cases1": {…}, "cases2": {…}}` (wrapper `cases{n}`, the spec says `case{n}`; notes
    §10.3); a lone record without the numbered wrapper is returned as one row."""
    rows = nested_list(data)
    if rows:
        return rows
    return [data] if isinstance(data, dict) and data else []


class NapixDistrictCourt:
    """The District Court APIs for one state (Assam = 18 in the District Court state master, notes §10.3). Every
    method takes the establishment code it needs: an Assam establishment's `est_code` comes from the court-complex
    master and is never invented."""

    name = "napix_dc"

    def __init__(self, client: NapixClient, state_code: str):
        self.client, self.state_code = client, str(state_code)
        self.last: NapixResult | None = None

    async def _get(self, key: str, params: dict[str, Any] | None = None) -> NapixResult:
        path, method = API[key]
        self.last = await self.client.call(path, params, method)
        return self.last

    # ------------------------------------------------------------------ masters
    async def state_master(self) -> list[dict[str, Any]]:
        return rows_of((await self._get("state")).data)

    async def district_master(self) -> list[dict[str, Any]]:
        return rows_of((await self._get("district", {"state_code": self.state_code})).data)

    async def court_complexes(self, dist_code: str | int) -> dict[str, Any]:
        """The raw answer: `complex{n}.court_complex_name` with `complex{n}.establishment{n}.est_code` and
        `court_est_name`, flat (no wrapper key). Returned as given so the nesting is kept."""
        res = await self._get("court_complex", {"state_code": self.state_code, "dist_code": dist_code})
        return res.data or {}

    async def court_list(self, est_code: str) -> list[dict[str, Any]]:
        return rows_of((await self._get("court_list", {"est_code": est_code})).data)

    async def case_type_master(self, est_code: str) -> list[dict[str, Any]]:
        """Spec §10.2: `casetype{n}.case_type`, `type_name`."""
        return rows_of((await self._get("case_type", {"est_code": est_code})).data)

    # ------------------------------------------------------------------ case record
    async def case_by_cnr(self, cnr: str) -> dict[str, Any]:
        return (await self._get("cnr", {"cino": _cnr(cnr)})).data or {}

    async def current_status(self, cnrs: list[str]) -> list[dict[str, Any]]:
        """Spec §5.5: one or more CNRs, comma-separated, in one POST (the parameters in the query string)."""
        if not cnrs:
            raise ValueError("Current Status needs at least one CNR")
        if len(cnrs) > MAX_STATUS_CNRS:
            raise ValueError(
                f"Current Status takes at most {MAX_STATUS_CNRS} CNRs per call through the gateway"
            )
        res = await self._get("current_status", {"cino": ",".join(_cnr(c) for c in cnrs)})
        return status_rows(res.data)

    async def show_business(self, cnr: str, business_date: date) -> dict[str, Any]:
        res = await self._get("show_business", {"cino": _cnr(cnr), "business_date": _fmt(business_date)})
        return res.data or {}

    async def show_order(self, cnr: str, order_no: str | int, order_date: date) -> bytes | dict[str, Any]:
        res = await self._get(
            "order", {"cino": _cnr(cnr), "order_no": order_no, "order_date": _fmt(order_date)}
        )
        return res.pdf if res.pdf is not None else (res.data or {})

    # ------------------------------------------------------------------ searches (Annexure B answers)
    async def search_case_number(
        self, est_code: str, case_type: int | str, reg_no: int | str, reg_year: int | str
    ) -> list[dict[str, Any]]:
        """Spec §5.6: `est_code|case_type|reg_no|reg_year`."""
        res = await self._get(
            "case_number",
            {"est_code": est_code, "case_type": case_type, "reg_no": reg_no, "reg_year": reg_year},
        )
        return search_rows(res.data)

    async def search_filing(
        self, est_code: str, case_type: int | str, fil_no: int | str, fil_year: int | str
    ) -> list[dict[str, Any]]:
        """Spec §5.7: `est_code|case_type|fil_no|fil_year`."""
        res = await self._get(
            "filing_number",
            {"est_code": est_code, "case_type": case_type, "fil_no": fil_no, "fil_year": fil_year},
        )
        return search_rows(res.data)
