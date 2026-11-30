from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models.identity import User
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    TokenResponse,
    UserResponse,
    ProfileUpdateRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
    SessionResponse,
)
from app.services.auth_service import (
    AuthenticationError,
    authenticate,
    refresh_tokens,
    revoke_refresh_token,
)


from app.core.config import settings
from app.services.account_security_service import (
    change_password, consume_password_reset, edit_profile, list_sessions,
    request_password_reset, revoke_all_sessions, revoke_session,
)
from app.services.cloudflare_access_sso import AccessSSOError, authenticate_master_access


router = APIRouter(prefix="/auth", tags=["auth"])


def _auth_error(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "AUTHENTICATION_FAILED", "message": message},
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        return authenticate(db, payload.email, payload.password)
    except AuthenticationError as exc:
        raise _auth_error(str(exc)) from None


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        return refresh_tokens(db, payload.refresh_token)
    except AuthenticationError as exc:
        raise _auth_error(str(exc)) from None


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: LogoutRequest, db: Session = Depends(get_db)) -> None:
    try:
        revoke_refresh_token(db, payload.refresh_token)
    except AuthenticationError as exc:
        raise _auth_error(str(exc)) from None


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)) -> dict[str, object]:
    return {
        "id": user.id,
        "email": user.email,
        "is_active": user.is_active,
        "roles": [role.code for role in user.roles],
        "display_name": user.display_name,
    }

@router.patch("/profile", response_model=UserResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, object]:
    user = edit_profile(db, user, payload.display_name)
    return {"id": user.id, "email": user.email, "is_active": user.is_active,
            "roles": [role.code for role in user.roles],
            "display_name": user.display_name}


@router.post("/change-password", status_code=204)
def update_own_password(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    if not change_password(db, user, payload.current_password, payload.new_password):
        raise HTTPException(status_code=400, detail={"code": "PASSWORD_INVALID",
                                                     "message": "Current password incorrect or new password unchanged"})


@router.post("/password/forgot", status_code=202)
def forgot_password(
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    request_password_reset(db, str(payload.email))
    return {"message": "If an active account exists and email is configured, a reset link will be sent."}


@router.post("/password/reset", status_code=204)
def reset_password(
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
) -> None:
    if not consume_password_reset(db, payload.token, payload.new_password):
        raise HTTPException(status_code=400, detail={"code": "RESET_TOKEN_INVALID",
                                                     "message": "Reset link invalid or expired"})


@router.get("/sessions", response_model=list[SessionResponse])
def my_sessions(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[SessionResponse]:
    return [SessionResponse.model_validate(
        {"id": item.id, "created_at": item.created_at,
         "expires_at": item.expires_at, "revoked_at": item.revoked_at}
    ) for item in list_sessions(db, user)]


@router.delete("/sessions/{session_id}", status_code=204)
def end_session(
    session_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    if not revoke_session(db, user, session_id):
        raise HTTPException(status_code=404, detail="Session not found")


@router.post("/logout-all", status_code=204)
def end_all_sessions(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    revoke_all_sessions(db, user)
    db.commit()


@router.post("/access-sso", response_model=TokenResponse)
def login_with_cloudflare_access(
    assertion: str | None = Header(default=None, alias="Cf-Access-Jwt-Assertion"),
    db: Session = Depends(get_db),
) -> TokenResponse:
    if not settings.cloudflare_access_sso_enabled:
        raise HTTPException(status_code=404, detail="Access SSO not configured")
    try:
        return authenticate_master_access(db, assertion or "")
    except AccessSSOError:
        raise HTTPException(status_code=401, detail={"code": "ACCESS_SSO_FAILED",
                                                    "message": "Cloudflare Access identity could not be verified"}) from None
