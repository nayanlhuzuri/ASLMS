"""Design `api-reference`: every operation of the OpenAPI document reads as documentation. Each has a tag listed in
`tags`, a written summary (not FastAPI's function-name default), a description of at least a sentence with no
design-decision or design-slug references, and `x-aslms-access`; routes guarded by `require` / `require_any` name
exactly the dependency's functions; `before_gate` follows the route's sign-in dependency; the court-call marks are
exactly the routes whose calls reach a NAPIX client (a static walk of the package, `tests/call_graph.py`); every
listed error answer carries the shared error schema and its codes. The wording follows the portal's rules (no
custody-sense "file", no "allot", no agency names)."""

from __future__ import annotations

import inspect
import json
import re
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from aslms.api import apidocs, deps
from aslms.api.apidocs import conventions, groups
from aslms.domain.reference import Permission
from aslms.services.access_seed import PERMISSION_LABELS
from tests.call_graph import CallGraph

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = Path(__file__).resolve().parents[2] / "aslms"
NAPIX_CLIENT = "aslms.integration.napix.client.NapixClient"
NAPIX_LAYER = "aslms.integration.napix"
METHODS = {"get", "post", "put", "patch", "delete"}
DECISION = re.compile(r"\bdecisions? \d+|\bdesign\b|\brow \d+|\(owner, \d+", re.IGNORECASE)
SLUG = re.compile(r"`[a-z]+(?:-[a-z]+){1,}`")  # a backticked design slug such as `portal-shell`
CUSTODY_FILE = re.compile(
    r"file (is )?with|hold(s|ing)? (this |the )?file|send (the )?file|recall(ing)? (the )?files?|"
    r"files? (received|recalled|holder|remark|moved|movement|due|overdue)|files with|department files|case files?",
    re.IGNORECASE,
)
ALLOT = re.compile(r"\ballot(s|ted|ting|ment|ments)?\b", re.IGNORECASE)
DOTTED_OR_CODE = re.compile(r"`[^`]*`|\b[a-z][a-z_]*\.[a-z][a-z_.]*\b")
AGENCIES = re.compile(r"\b(SeMT|AMTRON)\b", re.IGNORECASE)


@cache
def app():
    from aslms.api.main import create_app
    from aslms.core.config import Settings

    return create_app(Settings(_env_file=None), session_factory=lambda: None)


@cache
def document() -> dict:
    return app().openapi()


def operations():
    for path, methods in document()["paths"].items():
        for method, op in methods.items():
            if method in METHODS:
                yield f"{method.upper()} {path}", op


def _walk(routes, prefix=""):
    for r in routes:
        if isinstance(r, APIRoute):
            yield prefix + r.path, r
        elif hasattr(r, "original_router"):
            yield from _walk(r.original_router.routes, prefix + r.include_context.prefix)
        elif hasattr(r, "routes"):
            yield from _walk(r.routes, prefix)


@cache
def routes() -> dict[str, APIRoute]:
    out = {}
    for path, route in _walk(app().routes):
        for method in route.methods:
            out[f"{method} {path}"] = route
    return out


def _required_functions(dependant) -> set[str] | None:
    """The functions of a `require` / `require_any` dependency of the route, None without one."""
    for sub in dependant.dependencies:
        call = sub.call
        qual = getattr(call, "__qualname__", "")
        if qual in ("require.<locals>.check", "require_any.<locals>.check"):
            free = inspect.getclosurevars(call).nonlocals
            if "permission" in free:
                return {free["permission"].value}
            return {p.value for p in free["permissions"]}
        found = _required_functions(sub)
        if found is not None:
            return found
    return None


def test_every_operation_has_an_entry_and_no_entry_is_stale():
    keys = {key for key, _ in operations()}
    assert keys == set(groups.ALL), (sorted(keys - set(groups.ALL)), sorted(set(groups.ALL) - keys))


def test_every_tag_is_listed_in_reading_order_with_a_name_and_description():
    tags = document()["tags"]
    names = [t["name"] for t in tags]
    assert len(names) == len(set(names))
    for t in tags:
        assert t["x-displayName"] and t["description"].endswith(".")
    used = {tag for _, op in operations() for tag in op["tags"]}
    assert used == set(names)
    grouped = [tag for g in document()["x-tagGroups"] for tag in g["tags"]]
    assert sorted(grouped) == sorted(names) and len(grouped) == len(set(grouped))
    assert names[0] == "auth"


@pytest.mark.parametrize("key", sorted(groups.ALL))
def test_operation_reads_as_documentation(key):
    op = dict(operations())[key]
    entry = groups.ALL[key]
    route = routes()[key]
    default = route.endpoint.__name__.replace("_", " ").title()
    assert op["summary"] and op["summary"] != default, key
    assert op["summary"][0].isupper() and not op["summary"].endswith(".")
    words = entry.description.strip()
    assert len(words) >= 30 and words.endswith((".", ")", "`")), key
    text = op["description"]
    assert not DECISION.search(text), (key, DECISION.search(text).group(0))
    assert not SLUG.search(text), (key, SLUG.search(text).group(0))
    assert not CUSTODY_FILE.search(text), (key, CUSTODY_FILE.search(text).group(0))
    assert not ALLOT.search(DOTTED_OR_CODE.sub("", text)), key
    assert not AGENCIES.search(text), key
    assert "**Who may call it.**" in text
    access = op["x-aslms-access"]
    assert access in (apidocs.PUBLIC, apidocs.SIGNED_IN) or (isinstance(access, list) and access)


@pytest.mark.parametrize("key", sorted(groups.ALL))
def test_guarded_routes_name_their_functions(key):
    needed = _required_functions(routes()[key].dependant)
    access = dict(operations())[key]["x-aslms-access"]
    if needed is not None:
        assert isinstance(access, list) and set(access) == needed, (key, access, needed)
    if isinstance(access, list):
        for code in access:
            Permission(code)


def _dependency_calls(dependant) -> Iterator:
    for sub in dependant.dependencies:
        yield sub.call
        yield from _dependency_calls(sub)


@pytest.mark.parametrize("key", sorted(groups.ALL))
def test_before_gate_matches_the_sign_in_dependency(key):
    """`current_user` anywhere in the dependency tree (also under every `require` / `require_any`): the gate applies;
    `current_user_pending` alone: reachable before the first-sign-in steps; neither: public."""
    calls = list(_dependency_calls(routes()[key].dependant))
    gated = any(c is deps.current_user for c in calls)
    pending = any(c is deps.current_user_pending for c in calls)
    entry = groups.ALL[key]
    if gated:
        assert entry.before_gate is False, key
    elif pending:
        assert entry.before_gate is True and entry.access == apidocs.SIGNED_IN, key
    else:
        assert entry.access == apidocs.PUBLIC and entry.before_gate is False, key


def test_notification_preferences_are_documented_before_the_gate():
    for key in ("GET /me/notification-preferences", "PUT /me/notification-preferences"):
        op = dict(operations())[key]
        assert op["x-aslms-access"] == apidocs.SIGNED_IN, key
        assert "also before the first-sign-in steps are done" in op["description"], key
        assert "403" not in op["responses"], key
        for response in op["responses"].values():
            assert not set(response.get("x-aslms-codes") or ()) & set(apidocs.GATE_CODES), key


@cache
def call_graph() -> CallGraph:
    return CallGraph(PACKAGE, "aslms", sinks=[NAPIX_CLIENT], stop=[NAPIX_LAYER])


def _starts(route: APIRoute) -> tuple[list[str], list[object]]:
    """The walk's starting points of a route: its endpoint and every dependency callable of the package; and the
    callables of the package the walker has not indexed."""
    graph = call_graph()
    starts: list[str] = []
    missing: list[object] = []
    for call in [route.endpoint, *_dependency_calls(route.dependant)]:
        key = graph.key_of(call)
        if key is None:
            assert call is not route.endpoint, route.path  # every endpoint is of the package
            continue
        if key in graph.funcs or key in graph.classes:
            starts.append(key)
        else:
            missing.append(call)
    return starts, missing


# Operations whose walk reaches a NAPIX client but which make no court call in the request, each with its reason.
# Empty on 18 Dec 2026.
NOT_A_COURT_CALL: dict[str, str] = {}


def test_court_call_marks_match_the_routes_that_reach_napix():
    """The court-call marks are the operations whose endpoint or dependencies reach the making of a NAPIX client
    (`NapixClient` or `NapixClient.from_settings`) through the package's calls, helpers and services, stopping at Celery
    tasks (they run in the worker) and the integration layer. The walk's limits are in `tests/call_graph.py`; a
    client made elsewhere and reached dynamically is caught by `test_every_function_reaching_a_napix_client_is_known`.
    What remains to review: a listed function newly called by a route through a dynamic path (a method of a
    parameter, `getattr`, a dispatch table)."""
    graph = call_graph()
    reach: set[str] = set()
    for key, route in routes().items():
        starts, missing = _starts(route)
        assert not missing, (key, missing)  # no route escapes the walk silently
        if graph.reaches(*starts):
            reach.add(key)
    marked = {key for key, op in operations() if op.get("x-aslms-court-call")}
    expected = reach - set(NOT_A_COURT_CALL)
    chains = {key: graph.chain(*_starts(routes()[key])[0]) for key in expected ^ marked if key in routes()}
    assert reach and marked == expected, chains
    text_rule = {
        key for key, route in routes().items() if "napix_request(" in inspect.getsource(route.endpoint)
    }
    assert text_rule <= reach, sorted(text_rule - reach)
    for key, reason in NOT_A_COURT_CALL.items():
        assert key in reach and reason.strip(), key
    for key in marked:
        op = dict(operations())[key]
        assert "**Court call.**" in op["description"] and "napix_busy" in op["description"]
        if op.get("x-aslms-court-refusal") == "outcome":
            # a refusal is part of the answer (design manual-case-entry, decision 53): no 503 is ever given
            assert "503" not in op["responses"], key
            continue
        assert "napix_busy" in op["responses"]["503"]["x-aslms-codes"], key


# Every function of the package (outside the integration layer) whose calls reach the making of a NAPIX client, by
# kind. A new one fails the test until it is listed here; its reviewer asks who calls it.
KNOWN_CLIENT_REACHERS: dict[str, tuple[str, ...]] = {
    "dependency helper": (
        "aslms.api.deps.napix_client",
        "aslms.api.deps.napix_request",
    ),
    "route": (
        "aslms.api.routers.case_entries.lookup",
        "aslms.api.routers.cases.fetch_court",
        "aslms.api.routers.cases.search_court",
        "aslms.api.routers.data_load.fetch",
        "aslms.api.routers.napix_admin.health_check",
        "aslms.api.routers.system_health.check_token",
        "aslms.api.routers.system_health.test_api",
    ),
    "CLI command": (
        "aslms.cli.courts.masters_sync",
        "aslms.cli.napix_check._client_from_settings",
        "aslms.cli.napix_check.napix_check",
        "aslms.cli.napix_check.run",
        "aslms.cli.napix_probe._client_from_settings",
        "aslms.cli.napix_probe.napix_probe_rate",
        "aslms.cli.napix_probe.run",
        "aslms.cli.pipeline.queue_run",
        "aslms.cli.pipeline.queue_worker",
        "aslms.cli.pipeline.sync_masters_cmd",
    ),
    "worker": (
        "aslms.services.runner.open_hc",
        "aslms.services.runner.run_queue",
        "aslms.services.runner.run_queue_once",
    ),
}


def test_every_function_reaching_a_napix_client_is_known():
    """The cover of the walk's limits: every function and method of the package outside the integration layer, Celery
    tasks included as starting points, whose calls reach the making of a NAPIX client is in `KNOWN_CLIENT_REACHERS`.
    A client made somewhere new (for example at start-up and kept on `app.state`) fails here until it is listed."""
    graph = call_graph()
    found = {
        key
        for key in graph.functions()
        if not (key == NAPIX_LAYER or key.startswith(NAPIX_LAYER + ".")) and graph.reaches(key)
    }
    known = {key for keys in KNOWN_CLIENT_REACHERS.values() for key in keys}
    assert found == known, {"new": sorted(found - known), "gone": sorted(known - found)}
    assert not found & graph.tasks  # the tasks only enqueue


@pytest.mark.parametrize("key", sorted(groups.ALL))
def test_every_listed_error_has_the_shared_schema_and_its_codes(key):
    op = dict(operations())[key]
    errors = {int(s): r for s, r in op["responses"].items() if s.isdigit() and int(s) >= 400}
    for status, response in errors.items():
        schema_text = json.dumps(response.get("content") or {})
        if status == 422 and "ErrorAnswer" not in schema_text:
            assert "HTTPValidationError" in schema_text, key  # the schema check's own answer, see Conventions
            continue
        assert "x-aslms-codes" in response, (key, status)
        codes = response["x-aslms-codes"]
        assert codes or response.get("x-aslms-plain-message"), (key, status)
        assert all(re.fullmatch(r"[a-z][a-z_]*", c) for c in codes), (key, status, codes)
        schema = response["content"]["application/json"]["schema"]
        refs = json.dumps(schema)
        assert "#/components/schemas/ErrorAnswer" in refs, (key, status)
    if op["x-aslms-access"] != apidocs.PUBLIC:
        assert {"session_idle", "session_limit"} <= set(errors[401]["x-aslms-codes"])


def test_function_names_in_the_text_are_the_labels():
    """A function named in words with its code in brackets uses the label the portal shows."""
    labels = {p.value: v[0] for p, v in PERMISSION_LABELS.items()}
    named = re.compile(r"([A-Z][A-Za-z'-]*(?: [A-Za-z][A-Za-z'-]*){0,6}) \(`([a-z_]+\.[a-z_]+)`\)")
    texts = [op["description"] for _, op in operations()] + [document()["info"]["description"]]
    for text in texts:
        for m in named.finditer(text):
            assert m.group(1).endswith(labels[m.group(2)]), (m.group(0), labels[m.group(2)])


def test_conventions_section():
    info = document()["info"]["description"]
    assert info == conventions.INTRODUCTION
    for words in (
        "Signing in",
        "httpOnly",
        "404 exactly as an unknown one",
        "`bad_sort`",
        "IST",
        "CNR",
        "deleted",
    ):
        assert words in info, words


def test_examples_use_sample_data_only():
    """No CNR-shaped value and no unmasked case number in any example (design decision 7, as row 281)."""
    cnr = re.compile(r"\b[A-Z]{4}\d{12}\b")
    for key, op in operations():
        blobs = []
        for media in ((op.get("requestBody") or {}).get("content") or {}).values():
            blobs.append(media.get("example"))
        for response in op["responses"].values():
            for media in (response.get("content") or {}).values():
                blobs.append(media.get("example"))
        text = json.dumps([b for b in blobs if b is not None])
        assert not cnr.search(text), key
        unmasked = re.findall(r"\b[A-Z]+(?:\([A-Z]+\))?[/ ]\d+/\d{4}\b", text)
        assert not unmasked, (key, unmasked)


def test_main_operations_carry_examples():
    for key in (
        "POST /auth/login",
        "POST /auth/otp/verify",
        "GET /cases/search",
        "GET /cases/{ref}",
        "POST /cases/{ref}/claim",
        "POST /cases/{ref}/custody/send",
        "POST /cases/{ref}/notes",
        "POST /cases/{ref}/documents",
        "POST /assistant/ask",
    ):
        op = dict(operations())[key]
        examples = [
            media.get("example")
            for response in op["responses"].values()
            for media in (response.get("content") or {}).values()
        ] + [media.get("example") for media in ((op.get("requestBody") or {}).get("content") or {}).values()]
        assert any(e is not None for e in examples), key


def test_published_copy_equals_the_snapshot():
    """`docs/api/openapi.json` is the same document as `frontend/openapi.json`."""
    published = ROOT / "docs" / "api" / "openapi.json"
    assert published.read_text("utf-8") == (ROOT / "frontend" / "openapi.json").read_text("utf-8"), (
        "docs/api/openapi.json is stale: run backend/tools/export_openapi.py"
    )
