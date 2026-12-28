"""`/admin/sign-in-security` (design `totp-authenticator`, decisions 3 and 4): which optional sign-in methods
people may switch on, kept as versions with a reason, behind the reserved `admin.sign_in_security` (the Super
Administrator only). The e-mailed code is always on; a planned method (Text Message) is listed as not available.
Turning a method off stops new set-ups only: people who already use it keep it."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import actor_of, get_session, require
from aslms.api.errors import detail
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.services import second_factor

router = APIRouter(prefix="/admin/sign-in-security", tags=["sign-in-security"])


def _out(session: Session) -> schemas.SignInSecurityOut:
    return schemas.SignInSecurityOut(
        current=schemas.SignInSecurityCurrentOut(**second_factor.current_settings(session)),
        methods=[schemas.SignInMethodOut(**m) for m in second_factor.catalogue(session)],
        history=[schemas.SignInSecurityVersionOut(**h) for h in second_factor.history(session)],
    )


@router.get("", response_model=schemas.SignInSecurityOut)
def get_sign_in_security(
    session: Session = Depends(get_session),
    user: User = Depends(require(Permission.ADMIN_SIGN_IN_SECURITY)),
) -> schemas.SignInSecurityOut:
    """The current version, every method with how many logins use it, and the history (newest first)."""
    return _out(session)


@router.put("", response_model=schemas.SignInSecurityOut)
def put_sign_in_security(
    body: schemas.SignInSecurityIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(require(Permission.ADMIN_SIGN_IN_SECURITY)),
) -> schemas.SignInSecurityOut:
    """A new version with a reason, audited `auth.settings_changed`; the same list writes nothing. 422
    `method_not_available` (Text Message), `bad_field` (`email`, an unknown code, a reason outside 3 to 500
    characters)."""
    try:
        second_factor.save_settings(
            session, actor_of(request, user, session), user, body.methods_enabled, body.reason
        )
    except second_factor.SignInSecurityError as exc:
        raise HTTPException(exc.http_status, detail(exc.code, str(exc))) from exc
    return _out(session)
