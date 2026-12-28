"""`/auth/*` and `/me` (design `otp-and-profile`, "API"): sign-in in two steps (password, then the e-mailed
code), code resend, password reset by e-mail, refresh with reuse detection, logout; the caller's own login,
password, profile and devices; `POST /me/activity`, the only request that counts as the person's activity (design
`session-timeout`, decisions 4 and 14). The authenticator app (design `totp-authenticator`): the recovery sign-in,
the person's own set-up, confirmation, new recovery code, switching off and reset request under `/me/authenticator`.

Decision 5: a refused sign-in step is *returned* as a response, never raised, so the request transaction
commits the attempt counter, the spent code, the audit row and any revocation with it. Every error carries
`{code, message}` under `detail`; 429 adds `retry_after` and a `Retry-After` header."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import actor_of, current_user, current_user_pending, get_mailer, get_session
from aslms.api.errors import HANDLED, http_error
from aslms.api.security import revoke_refresh_token
from aslms.domain.org import Office, SessionEndReason, User, UserSession
from aslms.domain.tickets import TicketStatus
from aslms.services import access, auth, authenticators, memberships, profile, sessions, tickets
from aslms.services.assistant import portal_mode
from aslms.services.audit import write_audit
from aslms.services.mailer import Mailer
from aslms.services.otp import OtpError
from aslms.services.passwords import WeakPassword

router = APIRouter(tags=["auth"])


def membership_list(session: Session, user: User, *, functions: bool = False) -> list[schemas.MembershipOut]:
    """The login's active memberships, the primary first (design `user-memberships`)."""
    return [
        schemas.MembershipOut(**memberships.membership_out(session, m, functions=functions))
        for m in access.active_memberships(session, user)
    ]


def user_out(session: Session, user: User, *, functions: bool = False) -> schemas.UserOut:
    """The login with its memberships. `role`, `office` and `designation` are the primary membership's (the
    mirror, kept at the last values when the login has no membership): display only. Both are null for a login
    with no office yet (design `office-head-picker`, decision 16)."""
    office = session.get(Office, user.office_id) if user.office_id is not None else None  # display
    return schemas.UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,  # display
        office=schemas.OfficeOut.from_office(office) if office is not None else None,
        designation=user.designation,
        mobile=user.mobile,
        is_active=user.is_active,
        must_confirm_profile=user.must_confirm_profile,
        must_change_password=user.must_change_password,
        profile_confirmed_at=user.profile_confirmed_at,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        memberships=membership_list(session, user, functions=functions),
    )


def error_response(status_code: int, code: str, message: str, **extra) -> JSONResponse:
    headers = {}
    if extra.get("retry_after") is not None:
        headers["Retry-After"] = str(extra["retry_after"])
    if status_code == status.HTTP_401_UNAUTHORIZED:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(
        status_code=status_code,
        content={"detail": {"code": code, "message": message, **extra}},
        headers=headers,
    )


def _refused(exc: Exception) -> JSONResponse:
    if isinstance(exc, WeakPassword):
        return error_response(status.HTTP_422_UNPROCESSABLE_ENTITY, "weak_password", str(exc))
    if isinstance(exc, profile.ProfileError):
        return error_response(exc.http_status, exc.code, str(exc))
    if isinstance(exc, OtpError):
        return error_response(exc.http_status, exc.code, str(exc), **exc.extra)
    raise exc


REFUSED = (OtpError, WeakPassword, profile.ProfileError)


def _client(
    request: Request, device_token: str | None = None, device_label: str | None = None
) -> auth.Client:
    return auth.Client(
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        device_token=device_token,
        device_label=device_label,
    )


def own_user_out(session: Session, user: User, *, functions: bool = False) -> schemas.UserOut:
    """The caller's own login, with `authenticator_enabled` (design `totp-authenticator`)."""
    out = user_out(session, user, functions=functions)
    out.authenticator_enabled = authenticators.active(session, user) is not None
    return out


NO_STORE = {"Cache-Control": "no-store"}


def _no_store(model, status_code: int = status.HTTP_200_OK) -> JSONResponse:
    """An answer carrying a secret or a recovery code: never cached (design `totp-authenticator`, "API")."""
    return JSONResponse(status_code=status_code, content=model.model_dump(mode="json"), headers=NO_STORE)


def _token_out(session: Session, signed: auth.Signed) -> schemas.TokenOut:
    return schemas.TokenOut(
        access_token=signed.access_token,
        refresh_token=signed.refresh_token,
        expires_in=signed.expires_in,
        session_expires_in=signed.session_expires_in,
        user=own_user_out(session, signed.user),
        next_step=signed.next_step,
        device_token=signed.device_token,
    )


def _step_out(step: auth.LoginStep | auth.ResetStep):
    if isinstance(step, auth.LoginStep):
        return schemas.LoginStepOut(
            challenge_id=step.challenge_id,
            purpose=step.purpose,
            method=step.method,
            recovery_allowed=step.recovery_allowed,
            sent_to=step.sent_to,
            expires_in=step.expires_in,
            resend_after=step.resend_after,
        )
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content=schemas.ResetStepOut(
            challenge_id=step.challenge_id, expires_in=step.expires_in, resend_after=step.resend_after
        ).model_dump(mode="json"),
    )


# ------------------------------------------------------------------------------------------------ sign-in


@router.post("/auth/login", response_model=schemas.LoginStepOut)
def login(
    body: schemas.LoginIn,
    request: Request,
    session: Session = Depends(get_session),
    mailer: Mailer = Depends(get_mailer),
):
    """Step one: e-mail and password; a 6-digit code is e-mailed (every sign-in), or, for a login with the
    authenticator app, the app's code is asked for (`method` `totp`, nothing sent; design `totp-authenticator`).
    401 `invalid_credentials` (one answer for a wrong e-mail, a wrong password and a disabled login), 429 `locked` /
    `too_many_codes`, 502 `mail_failed`, 503 `mail_not_configured`."""
    try:
        step = auth.start_login(
            session,
            body.email,
            body.password,
            _client(request, body.device_token, body.device_label),
            mailer,
            request.app.state.settings,
        )
    except REFUSED as exc:
        return _refused(exc)
    return _step_out(step)


@router.post("/auth/otp/verify", response_model=schemas.TokenOut)
def verify_code(
    body: schemas.OtpVerifyIn,
    request: Request,
    session: Session = Depends(get_session),
    mailer: Mailer = Depends(get_mailer),
):
    """Step two: the code (checked by the challenge's method); the tokens, `next_step`, and a `device_token` when
    the device is new. 401 `otp_invalid` with `attempts_left` (a replayed app code too), 401 `otp_expired` (expired
    or spent), 429 `locked`, 503 `authenticator_unavailable` (the server's key is missing)."""
    try:
        signed = auth.complete_login(
            session,
            body.challenge_id,
            body.code,
            _client(request, body.device_token, body.device_label),
            mailer,
            request.app.state.settings,
        )
    except REFUSED as exc:
        return _refused(exc)
    return _token_out(session, signed)


@router.post("/auth/otp/resend", response_model=schemas.LoginStepOut)
def resend_code(
    body: schemas.OtpResendIn,
    request: Request,
    session: Session = Depends(get_session),
    mailer: Mailer = Depends(get_mailer),
):
    """A new code for a challenge (the old one ends). Sign-in: 429 `too_many_codes` with `retry_after` inside
    the wait; 409 `nothing_to_resend` on an authenticator-app challenge. A reset challenge (or an unknown id): the
    neutral 202 answer of the reset request."""
    try:
        step = auth.resend(session, body.challenge_id, _client(request), mailer, request.app.state.settings)
    except REFUSED as exc:
        return _refused(exc)
    return _step_out(step)


@router.post("/auth/recovery/verify", response_model=schemas.RecoveryTokenOut)
def verify_recovery(
    body: schemas.RecoveryVerifyIn,
    request: Request,
    session: Session = Depends(get_session),
    mailer: Mailer = Depends(get_mailer),
):
    """Step two with the recovery code instead of the app's code (design `totp-authenticator`, decision 11): the
    tokens and a new recovery code, shown once. 401 `otp_invalid` with `attempts_left` (counted), 401
    `otp_expired`, 409 `no_recovery_code` (also for an e-mail challenge), 429 `locked`."""
    try:
        signed = auth.complete_with_recovery(
            session,
            body.challenge_id,
            body.recovery_code,
            _client(request, body.device_token, body.device_label),
            mailer,
            request.app.state.settings,
        )
    except REFUSED as exc:
        return _refused(exc)
    out = schemas.RecoveryTokenOut(
        **_token_out(session, signed).model_dump(), recovery_code=signed.recovery_code or ""
    )
    return _no_store(out)


@router.post(
    "/auth/password-reset/request", response_model=schemas.ResetStepOut, status_code=status.HTTP_202_ACCEPTED
)
def password_reset_request(
    body: schemas.ResetRequestIn,
    request: Request,
    session: Session = Depends(get_session),
    mailer: Mailer = Depends(get_mailer),
):
    """Always 202 with a challenge id and the same timings, whether or not the account exists."""
    try:
        step = auth.request_reset(session, body.email, _client(request), mailer, request.app.state.settings)
    except REFUSED as exc:
        return _refused(exc)
    return _step_out(step)


@router.post("/auth/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def password_reset_confirm(
    body: schemas.ResetConfirmIn, request: Request, session: Session = Depends(get_session)
):
    """The code and a new password; every session ends; the user signs in again. A login with the authenticator
    app also gives `authenticator_code` (design `totp-authenticator`, decision 16): 409
    `authenticator_code_required` after a right e-mailed code without it. 401 `otp_invalid`, 429 `locked`, 422
    `weak_password`."""
    try:
        auth.confirm_reset(
            session,
            body.challenge_id,
            body.code,
            body.new_password,
            _client(request),
            request.app.state.settings,
            authenticator_code=body.authenticator_code,
        )
    except REFUSED as exc:
        return _refused(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/refresh", response_model=schemas.TokenOut)
def refresh(body: schemas.RefreshIn, request: Request, session: Session = Depends(get_session)):
    """Rotation. 401 `refresh_invalid`; an already-rotated token ends every session of the login (401
    `session_ended`); 401 `session_idle` or `session_limit` once the token's session has lapsed (design
    `session-timeout`, decision 9). The new pair keeps the session; a refresh is not activity."""
    try:
        signed = auth.refresh(session, body.refresh_token, _client(request), request.app.state.settings)
    except REFUSED as exc:
        return _refused(exc)
    return _token_out(session, signed)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    body: schemas.RefreshIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user_pending),
) -> None:
    """Revokes the refresh token and ends the caller's session (`signed_out`, design `session-timeout`)."""
    revoke_refresh_token(session, body.refresh_token, user.id)
    sid = getattr(request.state, "auth_session_id", None)
    if sid is not None:
        sessions.end(session, SessionEndReason.SIGNED_OUT, sessions.now(), session_id=sid, user_id=user.id)
    write_audit(session, actor_of(request, user, session), "auth.logout", "user", user.id)


@router.post("/me/activity", response_model=schemas.ActivityOut)
def activity(
    request: Request, session: Session = Depends(get_session), user: User = Depends(current_user_pending)
):
    """The person acted (a click, typing, navigation): the caller's session's `last_activity_at` moves to now. Any
    signed-in login, also before the first-sign-in steps. No other request counts as activity. 401 `session_idle`
    or `session_limit` once lapsed: a ping cannot revive a session (design `session-timeout`, decision 14). Not
    audited; the session row is its record."""
    settings = request.app.state.settings
    now = sessions.now()
    try:
        row = sessions.touch(session, request.state.auth_session_id, user.id, now, settings)
    except sessions.SessionFailure as exc:
        if isinstance(exc, sessions.SessionInvalid):
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "token is not valid", headers={"WWW-Authenticate": "Bearer"}
            ) from None
        return _refused(exc)
    return schemas.ActivityOut(**sessions.state(row, now, settings))


# ------------------------------------------------------------------------------------------------ me


@router.get("/me", response_model=schemas.MeOut)
def me(
    request: Request, session: Session = Depends(get_session), user: User = Depends(current_user_pending)
) -> schemas.MeOut:
    """The caller's own login, each active membership with its functions, and the union (the gate). Empty
    `memberships` for a login after its last exit (design `user-memberships`, decision 22). `assistant_mode` says
    whether the portal shows the Case Assistant (design `assistant`, "API")."""
    return schemas.MeOut(
        user=own_user_out(session, user),
        memberships=membership_list(session, user, functions=True),
        functions=sorted(access.effective_permissions(session, user)),
        assistant_mode=portal_mode(request.app.state.settings),
    )


@router.post("/me/password", response_model=schemas.TokenOut)
def change_password(
    body: schemas.PasswordChangeIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user_pending),
):
    """The caller's own password (also the first-sign-in step): every other session ends and a fresh pair for
    this device is returned. 401 `wrong_password` (counted as a failure), 422 `weak_password`, 429 `locked`."""
    try:
        signed = auth.change_password(
            session,
            user,
            body.current_password,
            body.new_password,
            _client(request, body.device_token),
            request.app.state.settings,
            auth_session_id=getattr(request.state, "auth_session_id", None),
        )
    except REFUSED as exc:
        return _refused(exc)
    return _token_out(session, signed)


@router.get("/me/profile", response_model=schemas.ProfileOut)
def get_profile(session: Session = Depends(get_session), user: User = Depends(current_user_pending)):
    return schemas.ProfileOut(**profile.get_profile(session, user))


@router.post("/me/profile/confirm", response_model=schemas.ProfileOut)
def confirm_profile(
    body: schemas.ProfileConfirmIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user_pending),
):
    """409 `password_change_required` before the own password, 409 `already_confirmed`, 422 `invalid_mobile`
    (mandatory, an Indian 10-digit number)."""
    prefs = (
        body.notification_preferences.model_dump(exclude_unset=True)
        if body.notification_preferences
        else None
    )
    try:
        out = profile.confirm(
            session,
            actor_of(request, user, session),
            user,
            full_name=body.full_name,
            mobile=body.mobile,
            preferences=prefs,
        )
    except REFUSED as exc:
        return _refused(exc)
    return schemas.ProfileOut(**out)


@router.patch("/me/profile", response_model=schemas.ProfileOut)
def patch_profile(
    body: schemas.ProfilePatchIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    fields = body.model_dump(exclude_unset=True)
    try:
        out = profile.update(
            session,
            actor_of(request, user, session),
            user,
            full_name=fields.get("full_name"),
            mobile=fields.get("mobile"),
        )
    except REFUSED as exc:
        return _refused(exc)
    return schemas.ProfileOut(**out)


@router.get("/me/devices", response_model=list[schemas.DeviceOut])
def my_devices(
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
    x_device_token: str | None = Header(None, max_length=200),
) -> list[schemas.DeviceOut]:
    """The caller's own devices; `current` marks the one named by the `X-Device-Token` header."""
    return [schemas.DeviceOut(**d) for d in auth.devices(session, user, x_device_token)]


@router.post("/me/devices/{device_id}/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_my_device(
    device_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    """Signs the device out (the device and its refresh tokens); 404 for another login's device."""
    try:
        auth.revoke_device(session, actor_of(request, user, session), user, device_id)
    except REFUSED as exc:
        return _refused(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------------------------------------ authenticator app


def _session_row(session: Session, request: Request) -> UserSession | None:
    sid = getattr(request.state, "auth_session_id", None)
    return session.get(UserSession, sid) if sid is not None else None


def _app_state(session: Session, request: Request, user: User) -> schemas.AuthenticatorStateOut:
    return schemas.AuthenticatorStateOut(
        **authenticators.state(session, user, request.app.state.settings, _session_row(session, request))
    )


@router.get("/me/authenticator", response_model=schemas.AuthenticatorStateOut)
def authenticator_state(
    request: Request, session: Session = Depends(get_session), user: User = Depends(current_user)
) -> schemas.AuthenticatorStateOut:
    """The caller's authenticator app: whether it may be set up now, its state and dates, whether a recovery code
    is live. Never the secret (design `totp-authenticator`)."""
    return _app_state(session, request, user)


@router.post("/me/authenticator/setup", response_model=schemas.AuthenticatorSetupOut)
def authenticator_setup(
    request: Request,
    body: schemas.AuthenticatorSetupIn | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    """A new key, shown once as a QR code, an address and grouped text; confirm with a first code within
    `AUTH_TOTP_SETUP_MINUTES`. A replacement gives `current_code` unless this session was opened with a recovery
    code. 409 `method_disabled`, `already_enrolled`; 401 `otp_invalid` (a wrong `current_code`, counted); 429
    `too_many_setups`; 503 `authenticator_unavailable`."""
    try:
        start = authenticators.start_setup(
            session,
            actor_of(request, user, session),
            user,
            request.app.state.settings,
            current_code=body.current_code if body else None,
            session_row=_session_row(session, request),
        )
    except REFUSED as exc:
        return _refused(exc)
    return _no_store(
        schemas.AuthenticatorSetupOut(
            setup_id=start.setup_id,
            otpauth_uri=start.otpauth_uri,
            key_text=start.key_text,
            qr_data_uri=start.qr_data_uri,
            issuer=start.issuer,
            account=start.account,
            expires_in=start.expires_in,
            attempts=start.attempts,
        )
    )


@router.post("/me/authenticator/confirm", response_model=schemas.AuthenticatorConfirmOut)
def authenticator_confirm(
    body: schemas.AuthenticatorConfirmIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
    mailer: Mailer = Depends(get_mailer),
):
    """The first code from the app switches it on and returns the recovery code once. 401 `otp_invalid` with
    `attempts_left` (not counted toward the sign-in lock); 410 `setup_expired` (also after the last try)."""
    try:
        recovery, _row = authenticators.confirm_setup(
            session,
            actor_of(request, user, session),
            user,
            body.setup_id,
            body.code,
            request.app.state.settings,
            mailer,
            session_row=_session_row(session, request),
        )
    except REFUSED as exc:
        return _refused(exc)
    return _no_store(
        schemas.AuthenticatorConfirmOut(
            recovery_code=recovery, authenticator=_app_state(session, request, user)
        )
    )


@router.post("/me/authenticator/recovery-code", response_model=schemas.RecoveryCodeOut)
def authenticator_recovery_code(
    body: schemas.AuthenticatorCodeIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    """A new recovery code for a current app code; the old one ends. 401 `otp_invalid` (counted), 409
    `not_enrolled`."""
    try:
        code = authenticators.new_recovery_code_for(
            session, actor_of(request, user, session), user, body.code, request.app.state.settings
        )
    except REFUSED as exc:
        return _refused(exc)
    return _no_store(schemas.RecoveryCodeOut(recovery_code=code))


@router.post("/me/authenticator/remove", status_code=status.HTTP_204_NO_CONTENT)
def authenticator_remove(
    body: schemas.AuthenticatorCodeIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
    mailer: Mailer = Depends(get_mailer),
):
    """Switches the app off with a current app code; the next sign-in e-mails a code again; this session is kept.
    Any login, the Super Administrator included. 401 `otp_invalid` (counted), 409 `not_enrolled`."""
    try:
        authenticators.remove(
            session, actor_of(request, user, session), user, body.code, request.app.state.settings, mailer
        )
    except REFUSED as exc:
        return _refused(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/me/authenticator/reset-request",
    response_model=schemas.TicketDetailOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def authenticator_reset_request(
    body: schemas.AuthenticatorResetRequestIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
    mailer: Mailer = Depends(get_mailer),
):
    """Opens an Authenticator App Reset ticket for the caller's own login (a phone lost while still signed in).
    409 `ticket_open`, `not_enrolled`; 403 `super_admin_cli_only`, `no_office`."""
    try:
        t = tickets.request_authenticator_reset(
            session,
            actor_of(request, user, session),
            user,
            user,
            body.reason,
            mailer=mailer,
            settings=request.app.state.settings,
        )
    except HANDLED as exc:
        raise http_error(exc) from exc
    out = schemas.TicketDetailOut(**tickets.ticket_out(session, user, t))
    code = (
        status.HTTP_201_CREATED
        if TicketStatus(t.status) == TicketStatus.APPROVED
        else status.HTTP_202_ACCEPTED
    )
    return JSONResponse(status_code=code, content=out.model_dump(mode="json"))
