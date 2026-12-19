# ASLMS API reference

The reference of ASLMS's own API (design `api-reference`, backlog row 283), in three copies made from one
document:

| File | What it is |
| --- | --- |
| `docs/api/openapi.json` | The OpenAPI 3.1 document, the same as `frontend/openapi.json` (the portal's contract). Import it into Postman or any OpenAPI tool. |
| `docs/api/ASLMS_API_Reference.html` | One self-contained HTML file (ReDoc, script and styles inlined). It opens offline in a browser and makes no request to any server. |
| `docs/ASLMS_API_Reference.docx` | The Word copy for submission beside the software documentation: a cover, the conventions, then each group with its operations. Text only. |

The court's NAPIX APIs are not described here; their reference stays `docs/napix_integration_notes.md` and the
specifications in `docs/specs/`.

## Where the words come from

FastAPI builds the document from the routers. The summaries, descriptions, who may call each operation
(`x-aslms-access`), the court-call marks (`x-aslms-court-call`), the error answers with their codes
(`x-aslms-codes`), the conventions section and the examples are written in `backend/aslms/api/apidocs/`, one module
per group, keyed by `"METHOD /path"`, and laid over the generated document by `apidocs.install(app)`. Paths,
parameters, schemas and checks stay exactly as the routers define them.

A new or changed endpoint needs its entry there: `backend/tests/unit/test_openapi_docs.py` fails for a route with no
entry, a summary left at FastAPI's default, a missing access mark, a `require` / `require_any` route whose access
mark differs from its dependency, an operation whose `before_gate` differs from its sign-in dependency, a court-call
mark that does not match the routes whose calls reach a NAPIX client, or an error answer without codes. The court-call
check walks the package's calls statically (`backend/tests/call_graph.py`), and every function that reaches a NAPIX
client is listed in the test's `KNOWN_CLIENT_REACHERS`.

## Regenerating

From the repository root, once per checkout:

```
cd docs/api
npm ci
```

Then, after any change to the API or to `backend/aslms/api/apidocs/`:

```
backend/.venv/Scripts/python backend/tools/export_openapi.py
cd frontend && npm run gen:api
```

`export_openapi.py` writes `frontend/openapi.json` and `docs/api/openapi.json` and, when `docs/api/node_modules` is
installed, rebuilds the HTML and Word copies (`node build-html.js`, `node build-docx.js`). Without it the tool says
so; run `npm run build` in `docs/api` afterwards. `backend/tests/unit/test_api_reference_outputs.py` fails while the
HTML copy carries an older document.

The generators are pinned exactly in `docs/api/package.json` (`redoc` 2.5.4, `docx` 9.5.1, as the software
documentation) with `package-lock.json`.

## Serving

The running API serves `/docs`, `/redoc` and `/openapi.json` only when `APP_ENV=dev`. The files here are the copies
for everyone else.
