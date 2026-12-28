"""Every group's operations in one registry, keyed by `"METHOD /path"`. A key named twice is refused at import."""

from __future__ import annotations

from aslms.api.apidocs import (
    ops_access,
    ops_alerts,
    ops_assistant,
    ops_auth,
    ops_case_entries,
    ops_cases,
    ops_causelists,
    ops_courts,
    ops_data_health,
    ops_data_load,
    ops_dates_insights,
    ops_documents,
    ops_inbox,
    ops_matching,
    ops_offices,
    ops_oversight,
    ops_ownership,
    ops_reference,
    ops_requests,
    ops_sign_in_security,
    ops_system,
    ops_tickets,
    ops_users,
    ops_workflow,
)

MODULES = (
    ops_auth,
    ops_cases,
    ops_case_entries,
    ops_inbox,
    ops_ownership,
    ops_workflow,
    ops_documents,
    ops_alerts,
    ops_causelists,
    ops_assistant,
    ops_oversight,
    ops_dates_insights,
    ops_users,
    ops_access,
    ops_offices,
    ops_courts,
    ops_tickets,
    ops_requests,
    ops_sign_in_security,
    ops_matching,
    ops_reference,
    ops_data_load,
    ops_data_health,
    ops_system,
)


def _merge() -> dict:
    out: dict = {}
    for module in MODULES:
        for key, op in module.OPS.items():
            if key in out:
                raise ValueError(f"the API reference names {key} twice")
            out[key] = op
    return out


ALL = _merge()
