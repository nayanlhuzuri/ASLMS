"""Documents (`documents`)."""

from __future__ import annotations

from aslms.api.apidocs import Op, fn

DOC_RULE = (
    "Each document passes the document visibility rule: a private document only for its office, a department "
    "document for the department, court records for everyone who may open the case. An unknown document and one "
    "the caller may not see both answer 404 `not_found`."
)
REF = " `{ref}` is the case's ASLMS reference number, id or CNR; `{doc}` a document id or reference number."

OPS: dict[str, Op] = {
    "GET /cases/{ref}/documents": Op(
        "List a Case's Documents",
        "The case's uploads and the stored PDFs of its orders, newest document date first, each with its type, "
        "group, visibility, text state and the Case Assistant state. Archived documents only with "
        "`include_archived=true`. `sort` (`date`, the default, `name`, `type` or `uploaded`) with `dir` (`asc` or "
        "`desc`) orders the list. `q` (2 to 100 characters) keeps the documents whose description, file name, type "
        "or reference holds every word, or whose document or upload date is the day given; it applies after the "
        "visibility rule, and `total_all` is the count without it (null without `q`)." + REF,
        fn("documents.view"),
        rule="The caller must be able to open the case. " + DOC_RULE,
        errors={400: "bad_field bad_q bad_sort", 404: "not_found"},
    ),
    "POST /cases/{ref}/documents": Op(
        "Upload a Document",
        "Uploads a court filing or an internal document to a case the caller works on (owning department, "
        "assigned, with the case now, or appearing counsel), as `multipart/form-data` with `file`, `doc_type`, "
        "`doc_date`, `description`, `visibility` and, for type `other`, `doc_group`. The content decides the "
        "type: PDF, Word, JPEG or PNG only (415 `type_not_allowed`); the size limit is 20 MB (413 `too_large`); "
        "the file is scanned for viruses before anything is stored (422 `infected`, 503 `scanner_unavailable` "
        "when the scanner cannot answer; nothing is written). The same file on the same case answers 409 "
        "`duplicate`. Audited, also when refused; the upload joins the case timeline. A court filing may later "
        "be sent to SourceTrace; internal documents never are." + REF,
        fn("documents.upload"),
        rule="The caller must work on the case (403 `not_working_on_case`).",
        errors={
            400: "bad_field",
            403: "not_working_on_case",
            404: "not_found",
            409: "duplicate",
            413: "too_large",
            415: "type_not_allowed",
            422: "infected",
            503: "scanner_unavailable",
        },
        response_example={
            "id": "0190f7a2-0000-7000-8000-0000000000d1",
            "ref_no": "ASLMS/DOC/2026/XXXXXX",
            "kind": "upload",
            "doc_type": "counter_affidavit",
            "doc_type_label": "Counter Affidavit",
            "doc_group": "court_filing",
            "doc_date": "2026-11-20",
            "description": "Affidavit filed for the respondents",
            "original_filename": "affidavit.pdf",
            "mime": "application/pdf",
            "size_bytes": 482133,
            "visibility": "department",
            "office": {"code": "DEPT-X", "name": "Example Department"},
            "uploaded_at": "2026-11-20T15:10:00+05:30",
            "virus_scan_status": "clean",
            "text_status": "pending",
            "sourcetrace_status": "pending",
            "assistant_available": False,
        },
    ),
    "GET /cases/{ref}/orders/{order_id}/file": Op(
        "Download an Order's PDF",
        "The court order's PDF from ASLMS's store, shown (`disposition=inline`, needs See Documents (`documents.view`)) or "
        "downloaded (`attachment`, needs Download Documents). 404 `not_stored` (with `download_status`) when the "
        "court has not published it or the fetch is still waiting. Court records are not audited on download."
        + REF,
        fn("documents.view", "documents.download"),
        rule="The caller must be able to open the case.",
        errors={400: "bad_field inline_not_supported", 403: "forbidden", 404: "not_found not_stored"},
    ),
    "GET /documents/types": Op(
        "List the Document Types",
        "The document types a person may upload, each with its group (`other` lets the uploader choose the "
        "group), and `upload`: the size limit and the permitted file extensions, so a client can check before "
        "sending. The server still decides by content.",
        fn("documents.view"),
    ),
    "GET /documents/search": Op(
        "Search the Text of Documents",
        "Word search over the text read from orders and uploads the caller may see, each hit with a snippet. "
        "`q` needs at least a few characters. Scanned pages without a text layer are not searchable. `sort` "
        "(`relevance`, the default, or `date`) with `dir` (`asc` or `desc`) orders the hits; a key outside these "
        "answers 400 `bad_sort`.",
        fn("documents.view"),
        rule=DOC_RULE,
        errors={400: "bad_request bad_field bad_sort"},
    ),
    "GET /documents/{doc}": Op(
        "Read a Document's Details",
        "One document's details: type, group, date, description, file name, size, visibility, uploader, scan and "
        "text state, and the Case Assistant state." + REF,
        fn("documents.view"),
        rule=DOC_RULE,
        errors={404: "not_found"},
    ),
    "GET /documents/{doc}/file": Op(
        "Download a Document",
        "The document's file, shown in the browser (`disposition=inline`, PDF, JPEG and PNG only, needs View "
        "Documents) or downloaded (`attachment`, needs Download Documents). Downloads of uploaded documents are "
        "audited." + REF,
        fn("documents.view", "documents.download"),
        rule=DOC_RULE,
        errors={
            400: "bad_request inline_not_supported",
            403: "forbidden",
            404: "not_found",
            500: "file_missing",
        },
    ),
    "PATCH /documents/{doc}": Op(
        "Change a Document's Visibility",
        "Changes who may see a document. A court filing widened from private becomes due for SourceTrace; one "
        "already sent cannot be narrowed (409 `already_ingested`). An attachment's visibility follows its note "
        "(409 `attachment_follows_note`). Court records cannot be changed. Audited." + REF,
        fn("documents.upload"),
        rule="The uploader, the department's head or administrator, or the Super Administrator (403 `forbidden`). "
        + DOC_RULE,
        errors={
            400: "bad_request bad_field",
            403: "forbidden",
            404: "not_found",
            409: "already_ingested document_busy attachment_follows_note",
        },
    ),
    "POST /documents/{doc}/archive": Op(
        "Archive a Document",
        "Archives a document with a reason: it leaves the Documents tab but stays readable, is never deleted and "
        "is never unarchived. Audited." + REF,
        fn("documents.upload"),
        rule="The uploader, the department's head or administrator, or the Super Administrator (403 `forbidden`). "
        + DOC_RULE,
        errors={
            400: "bad_request bad_field",
            403: "forbidden",
            404: "not_found",
            409: "document_busy attachment_follows_note",
        },
    ),
}
