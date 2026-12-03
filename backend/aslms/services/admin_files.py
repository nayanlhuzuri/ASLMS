"""The supporting documents of administrative records (kind `admin`, no case), shared by admin tickets (design
`user-memberships`, decision 20) and general requests (design `general-requests`, decision 16).

- `inspect_files`: every file is checked (type by content, size) and scanned before anything is written; one refusal
  refuses the whole step. The same file twice in one step is refused (`duplicate`).
- `store_file`: stores one inspected file as an `admin` document through the documents service (private to the office,
  group `internal`, so SourceTrace ingestion is `not_applicable`); the `DOC` number is allocated on the uploader's
  acting office, or on `office` when there is no acting membership (a login with No Office Yet: the State root).
The callers link the document to their record and write their own audit row. Errors are raised through the caller's
error class (`error(code, message, http_status)`), so each service keeps its own refusals."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from aslms.domain.documents import DocKind, Document
from aslms.domain.org import Office, User
from aslms.domain.reference import DocType
from aslms.services.access import Member
from aslms.services.audit import Actor

ErrorFactory = Callable[..., Exception]


@dataclass
class IncomingFile:
    data: bytes
    filename: str
    doc_type: str = DocType.GOVERNMENT_ORDER.value
    doc_date: date | None = None
    description: str | None = None


def inspect_files(
    session: Session,
    actor: Actor,
    files: list[IncomingFile],
    *,
    allowed_types: frozenset[DocType],
    scanner,
    max_bytes: int,
    max_files: int,
    error: ErrorFactory,
) -> list[Any]:
    """Checks every file before anything is written: the count, the type code against `allowed_types`, no file twice,
    then the documents service's size, type-by-content and virus scan (a refused type or an infected file writes its
    `document.upload_rejected` audit row). Returns the inspected types in the files' order."""
    from aslms.services import documents

    if len(files) > max_files:
        raise error("bad_field", f"at most {max_files} files per request")
    if files and not allowed_types:
        raise error("uploads_not_allowed", "this kind of request takes no documents", 409)
    shas: set[str] = set()
    out = []
    for f in files:
        try:
            dt = DocType(str(f.doc_type or "").strip().lower())
        except ValueError as exc:
            raise error("bad_field", f"unknown doc_type {f.doc_type!r}") from exc
        if dt not in allowed_types:
            raise error("bad_field", f"doc_type {dt.value} is not taken by this request")
        sha = hashlib.sha256(f.data).hexdigest()
        if sha in shas:
            raise error("duplicate", "the same file is attached twice", 409)
        shas.add(sha)
        out.append(
            documents.inspect_file(
                session, actor, None, data=f.data, filename=f.filename, scanner=scanner, max_bytes=max_bytes
            )
        )
    return out


def sha256_of(f: IncomingFile) -> str:
    return hashlib.sha256(f.data).hexdigest()


def store_file(
    session: Session,
    actor: Actor,
    user: User,
    member: Member | None,
    f: IncomingFile,
    *,
    allowed_types: frozenset[DocType],
    scanner,
    store,
    max_bytes: int,
    inspected: Any = None,
    office: Office | None = None,
) -> Document:
    """One inspected file as an `admin` document (private to the office, no case). `member` is the uploader's acting
    membership; without one, `office` carries the `DOC` number."""
    from aslms.services import documents

    return documents.upload(
        session,
        actor,
        user,
        None,
        data=f.data,
        filename=f.filename,
        doc_type=f.doc_type,
        doc_group=None,
        doc_date=f.doc_date,
        description=f.description,
        visibility="private_to_office",
        scanner=scanner,
        store=store,
        kind=DocKind.ADMIN,
        max_bytes=max_bytes,
        member=member,
        allowed_types=allowed_types,
        inspected=inspected,
        office=office,
    )
