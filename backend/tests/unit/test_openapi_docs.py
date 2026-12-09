"""Design `api-reference`: every operation of the OpenAPI document reads as documentation. Each has a tag listed in
`tags`, a written summary (not FastAPI's function-name default), a description of at least a sentence with no
design-decision or design-slug references, and `x-aslms-access`; routes guarded by `require` / `require_any` name
exactly the dependency's functions; the court-call marks are exactly the routes that open the NAPIX layer
(`napix_request`); every listed error answer carries the shared error schema and its codes. The wording follows the
portal's rules (no custody-sense "file", no "allot", no agency names)."""

from __future__ import annotations

import inspect
import json
import re
from functools import cache
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from aslms.api import apidocs
from aslms.api.apidocs import conventions, groups
from aslms.domain.reference import Permission
from aslms.services.access_seed import PERMISSION_LABELS

ROOT = Path(__file__).resolve().parents[3]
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


def test_court_call_marks_match_the_routes_that_reach_napix():
    reach = {key for key, route in routes().items() if "napix_request(" in inspect.getsource(route.endpoint)}
    marked = {key for key, op in operations() if op.get("x-aslms-court-call")}
    assert reach and marked == reach
    for key in marked:
        op = dict(operations())[key]
        assert "**Court call.**" in op["description"] and "napix_busy" in op["description"]
        if op.get("x-aslms-court-refusal") == "outcome":
            # a refusal is part of the answer (design manual-case-entry, decision 53): no 503 is ever given
            assert "503" not in op["responses"], key
            continue
        assert "napix_busy" in op["responses"]["503"]["x-aslms-codes"], key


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
