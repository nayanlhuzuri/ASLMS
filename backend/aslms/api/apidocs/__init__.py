"""The written API reference (design `api-reference`): a summary, a description for an outside reader, who may call
the operation (`x-aslms-access`), whether it can call the court (`x-aslms-court-call`), its error answers with their
codes and, for the main operations, request and response examples. The words live here, one module per group,
keyed by `"METHOD /path"`; `install(app)` lays them over the document FastAPI builds, so paths, parameters, schemas,
status codes and checks stay exactly as the routers define them. The routers' docstrings stay as developers' notes:
every description is replaced here, so none of them reaches the reference. A route without an entry keeps FastAPI's
defaults and fails `tests/unit/test_openapi_docs.py`."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from aslms.domain.reference import Permission
from aslms.services.access_seed import PERMISSION_LABELS

PUBLIC = "public"
SIGNED_IN = "signed-in"
PLAIN = "~"  # in an `errors` entry: the answer may also be a plain sentence with no code

ERROR_ANSWER = "ErrorAnswer"
ERROR_OUT_SCHEMA: dict[str, Any] = {
    "title": "ErrorOut",
    "type": "object",
    "required": ["code", "message"],
    "properties": {
        "code": {"title": "Code", "type": "string"},
        "message": {"title": "Message", "type": "string"},
        "retry_after": {"anyOf": [{"type": "integer"}, {"type": "null"}], "title": "Retry After"},
    },
}
ERROR_ANSWER_SCHEMA: dict[str, Any] = {
    "title": ERROR_ANSWER,
    "type": "object",
    "required": ["detail"],
    "properties": {
        "detail": {
            "anyOf": [{"$ref": "#/components/schemas/ErrorOut"}, {"type": "string"}],
            "description": "The error: an object with a machine-readable `code` and a `message` (some codes add "
            "fields, such as `retry_after`, `candidates` or `allowed`), or a plain sentence.",
        }
    },
}

STATUS_WORDS: dict[int, str] = {
    400: "Refused: the request is not acceptable as sent.",
    401: "Not signed in, or the access token or its session is no longer valid.",
    403: "Refused: the caller may not do this.",
    404: "Not found, or not visible to the caller.",
    409: "Refused: the current state does not allow it.",
    413: "Refused: the file or answer is too large.",
    415: "Refused: the file type is not permitted.",
    422: "Refused: the content is not acceptable.",
    429: "Refused for now: too many attempts; try again later.",
    500: "ASLMS failed to complete the request.",
    502: "A service ASLMS depends on failed.",
    503: "Not available just now; try again shortly.",
    504: "The answer took too long.",
}

GATE_CODES = ("password_change_required", "profile_confirmation_required")
SESSION_CODES = ("session_idle", "session_limit")

COURT_WORDS = (
    "This operation can call the court's NAPIX APIs. Each call counts against the hourly allowance, and when "
    "every court request slot is busy the answer is 503 `napix_busy` with a `Retry-After` header."
)
# an operation whose refusals are answers, not errors (`Op.refusal_is_outcome`; design manual-case-entry, decision 53)
COURT_WORDS_OUTCOME = (
    "This operation can call the court's NAPIX APIs. Each call counts against the hourly allowance."
)


@dataclass(frozen=True)
class Op:
    """One operation's reference. `access`: the functions it needs (any one of them), or `SIGNED_IN` or `PUBLIC`.
    `rule`: membership, visibility or other checks made inside the operation, in words. `errors`: status to the
    codes it can answer, space-separated, `PLAIN` for an answer that is a plain sentence. `court`: the words about
    court calls beyond the standard line, or `""` for the standard line alone; `None` when it never calls the
    court. `refusal_is_outcome`: a court refusal (busy slots included) is part of the answer, never an error
    (`x-aslms-court-refusal: outcome`). `before_gate`: reachable before the first-sign-in steps are done. Examples are laid over a skeleton
    built from the schema, so they need only the fields worth showing."""

    summary: str
    description: str
    access: tuple[str, ...] | str
    errors: dict[int, str] = field(default_factory=dict)
    rule: str = ""
    court: str | None = None
    refusal_is_outcome: bool = False
    before_gate: bool = False
    request_example: Any = None
    response_example: Any = None


def fn(*permissions: str) -> tuple[str, ...]:
    """Functions by code, checked against the `Permission` enum."""
    for p in permissions:
        Permission(p)
    return tuple(permissions)


def function_name(code: str) -> str:
    label = PERMISSION_LABELS.get(Permission(code))
    return f"{label[0]} (`{code}`)" if label else f"`{code}`"


def access_words(op: Op) -> str:
    if op.access == PUBLIC:
        text = "Public: no sign-in is needed."
    elif op.access == SIGNED_IN:
        text = (
            "Any signed-in login, also before the first-sign-in steps are done."
            if op.before_gate
            else "Any signed-in login that has finished the first-sign-in steps."
        )
    else:
        names = [function_name(p) for p in op.access]
        if len(names) == 1:
            text = f"Requires the function {names[0]}."
        else:
            text = "Requires one of the functions " + ", ".join(names[:-1]) + f" or {names[-1]}."
    return f"{text} {op.rule}".strip()


def compose_description(op: Op) -> str:
    parts = [op.description.strip(), f"**Who may call it.** {access_words(op)}"]
    if op.court is not None:
        words = COURT_WORDS_OUTCOME if op.refusal_is_outcome else COURT_WORDS
        parts.append(f"**Court call.** {words} {op.court}".strip())
    return "\n\n".join(parts)


def _codes(spec: str) -> tuple[list[str], bool]:
    words = spec.split()
    return [w for w in words if w != PLAIN], PLAIN in words


def error_table(op: Op) -> dict[int, tuple[list[str], bool]]:
    """Status to (codes, plain) with the answers every signed-in operation can give added: 401 for a missing or
    lapsed sign-in, 403 for the first-sign-in steps and for a missing function (a plain sentence)."""
    table: dict[int, tuple[list[str], bool]] = {}
    for status, spec in op.errors.items():
        codes, plain = _codes(spec)
        table[status] = (sorted(set(codes)), plain)
    if op.access != PUBLIC:
        codes, _plain = table.get(401, ([], False))
        table[401] = (sorted(set(codes) | set(SESSION_CODES)), True)
        extra: set[str] = set() if op.before_gate else set(GATE_CODES)
        needs_function = op.access != SIGNED_IN
        if extra or needs_function or 403 in table:
            codes, plain = table.get(403, ([], False))
            table[403] = (sorted(set(codes) | extra), plain or needs_function)
    return dict(sorted(table.items()))


def _error_response(status: int, codes: list[str], plain: bool, existing: dict | None) -> dict:
    words = STATUS_WORDS.get(status, "Refused.")
    if codes:
        words += " Codes: " + ", ".join(f"`{c}`" for c in codes) + "."
    if plain:
        words += " " + ("It may also be a plain sentence." if codes else "The answer is a plain sentence.")
    schema: dict[str, Any] = {"$ref": f"#/components/schemas/{ERROR_ANSWER}"}
    old_schema = (((existing or {}).get("content") or {}).get("application/json") or {}).get("schema") or {}
    if status == 422 and old_schema.get("$ref", "").endswith("/HTTPValidationError"):
        # the schema check's own answer stays possible beside the operation's coded refusals
        schema = {"anyOf": [schema, old_schema]}
        words += " A body or parameter that does not fit the schema answers the validation error instead."
    out: dict[str, Any] = {
        "description": words,
        "content": {"application/json": {"schema": schema}},
        "x-aslms-codes": codes,
    }
    if existing and existing.get("headers"):
        out["headers"] = existing["headers"]
    if plain:
        out["x-aslms-plain-message"] = True
    return out


def _is_validation(response: dict) -> bool:
    schema = ((response.get("content") or {}).get("application/json") or {}).get("schema") or {}
    return schema.get("$ref", "").endswith("/HTTPValidationError")


def _resolve(schema: dict, components: dict) -> dict:
    while "$ref" in schema:
        schema = components.get(schema["$ref"].rsplit("/", 1)[-1], {})
    return schema


SAMPLE_BY_FORMAT = {
    "date": "2026-11-20",
    "date-time": "2026-11-20T10:00:00+05:30",
    "uuid": "0190f7a2-0000-7000-8000-000000000000",
    "email": "officer@example.org",
}


def skeleton(schema: dict, components: dict, depth: int = 0) -> Any:
    """A value of the schema's shape for an example: required fields only, `null` where allowed, empty lists,
    placeholder strings and zero numbers. The operation's own example is laid over it."""
    schema = _resolve(schema, components)
    if depth > 6:
        return None
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = schema[key]
            if any(o.get("type") == "null" for o in options):
                return None
            return skeleton(options[0], components, depth + 1)
    if "allOf" in schema:
        return skeleton(schema["allOf"][0], components, depth + 1)
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        props = schema.get("properties") or {}
        return {
            k: skeleton(props[k], components, depth + 1) for k in schema.get("required", []) if k in props
        }
    if kind == "array":
        return []
    if kind == "string":
        return SAMPLE_BY_FORMAT.get(schema.get("format", ""), "string")
    if kind == "integer":
        return 0
    if kind == "number":
        return 0.0
    if kind == "boolean":
        return False
    return None


def _object_schema(schema: dict, components: dict) -> dict:
    """The object form of a schema: a nullable or one-of schema gives its first object option."""
    schema = _resolve(schema, components)
    for key in ("anyOf", "oneOf", "allOf"):
        for option in schema.get(key, []):
            found = _object_schema(option, components)
            if found.get("type") == "object" or "properties" in found:
                return found
    return schema


def fill(schema: dict, example: Any, components: dict) -> Any:
    """`example` completed from the schema: an object gets the required fields it leaves out (as `skeleton`
    makes them), recursively, also inside lists; anything else is kept as given."""
    if isinstance(example, dict):
        obj = _object_schema(schema, components)
        props = obj.get("properties") or {}
        base = skeleton(obj, components) if props else {}
        out = dict(base) if isinstance(base, dict) else {}
        for k, v in example.items():
            out[k] = fill(props.get(k, {}), v, components)
        return out
    if isinstance(example, list):
        resolved = _resolve(schema, components)
        items = resolved.get("items") or {}
        if not items:
            for option in resolved.get("anyOf", []):
                items = _resolve(option, components).get("items") or items
        return [fill(items, v, components) for v in example]
    return copy.deepcopy(example)


def _set_example(content: dict | None, example: Any, components: dict) -> None:
    if not content or example is None:
        return
    media = next(iter(content.values()))
    media["example"] = fill(media.get("schema") or {}, example, components)


def decorate_operation(operation: dict, op: Op, components: dict | None = None) -> None:
    components = components or {}
    operation["summary"] = op.summary
    operation["description"] = compose_description(op)
    operation["x-aslms-access"] = list(op.access) if isinstance(op.access, tuple) else op.access
    if op.court is not None:
        operation["x-aslms-court-call"] = True
        if op.refusal_is_outcome:
            operation["x-aslms-court-refusal"] = "outcome"
    responses = operation.setdefault("responses", {})
    table = error_table(op)
    for status in [s for s in responses if s.isdigit() and int(s) >= 400 and int(s) not in table]:
        # a router-wide error list names statuses this operation never gives; the schema check's 422 stays
        if not (status == "422" and _is_validation(responses[status])):
            del responses[status]
    for status, (codes, plain) in table.items():
        responses[str(status)] = _error_response(status, codes, plain, responses.get(str(status)))
    if op.request_example is not None:
        _set_example((operation.get("requestBody") or {}).get("content"), op.request_example, components)
    if op.response_example is not None:
        ok = next((code for code in ("200", "201", "202") if code in responses), None)
        if ok:
            _set_example(responses[ok].get("content"), op.response_example, components)


def registry() -> dict[str, Op]:
    from aslms.api.apidocs import groups

    return groups.ALL


def decorate(doc: dict) -> dict:
    from aslms.api.apidocs.conventions import INTRODUCTION, TAG_GROUPS, TAGS

    schemas = doc.setdefault("components", {}).setdefault("schemas", {})
    schemas.setdefault("ErrorOut", copy.deepcopy(ERROR_OUT_SCHEMA))
    schemas[ERROR_ANSWER] = copy.deepcopy(ERROR_ANSWER_SCHEMA)
    ops = registry()
    for path, methods in (doc.get("paths") or {}).items():
        for method, operation in methods.items():
            op = ops.get(f"{method.upper()} {path}")
            if op is not None and isinstance(operation, dict):
                decorate_operation(operation, op, schemas)
    doc.setdefault("info", {})["description"] = INTRODUCTION
    doc["tags"] = copy.deepcopy(TAGS)
    doc["x-tagGroups"] = copy.deepcopy(TAG_GROUPS)
    return doc


def install(app) -> None:
    """Lays the reference over `app.openapi()`: FastAPI builds and caches the document, the words are added once
    to that document."""
    build = app.openapi
    decorated: list[int] = []

    def openapi() -> dict:
        doc = build()
        if id(doc) not in decorated:
            decorate(doc)
            decorated[:] = [id(doc)]
        return doc

    app.openapi = openapi
