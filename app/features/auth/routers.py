from fastapi import APIRouter, BackgroundTasks, HTTPException, Request

from app.core.email import EmailMessage, send_email
from app.features.users.services import UserServiceDep, normalize_email
from . import emails
from .codes import EmailCodeServiceDep
from .models import CodePurpose
from .schemas import CodeRequest, CodeSent, CodeSubmit, RefreshRequest, Token
from .schemas import RegisterRequest
from .services import (
    INVALID_CODE,
    REFRESH_TOKEN_TYPE,
    issue_code,
    issue_tokens,
    verify_token_and_get_user,
)
from ..users.models import User

router = APIRouter(tags=["Auth"], prefix="/auth")


def _send_sign_in_code(
    email: str,
    user: User | None,
    name: str | None,
    request: Request,
    background: BackgroundTasks,
    codes: EmailCodeServiceDep,
) -> CodeSent:
    """Email a code to ``user``'s address, or to ``email`` for a new account.

    The email is sent after the response, so timing does not reveal the outcome.
    """
    active = user is None or user.is_active
    known = user is not None or name is not None
    sent, code = issue_code(
        request,
        codes,
        email,
        CodePurpose.sign_in,
        user=user,
        name=name if user is None else None,
        usable=active and known,
    )
    message: EmailMessage | None = None
    if active and known:
        # The stored address, not what was typed: they may differ in case
        message = emails.sign_in_code(user.email if user else email, code)
    elif not known:
        message = emails.no_account(email)
    if message:
        background.add_task(send_email, message)
    return sent


@router.post("/code", response_model=CodeSent, status_code=202)
def request_code(
    data: CodeRequest,
    request: Request,
    background: BackgroundTasks,
    us: UserServiceDep,
    codes: EmailCodeServiceDep,
):
    """Email a one-time sign-in code. Unknown addresses get the same response."""
    email = normalize_email(data.email)
    user = us.get_user_by_email(email, ignore_case=True)
    return _send_sign_in_code(email, user, None, request, background, codes)


@router.post("/register", response_model=CodeSent, status_code=202)
def register(
    data: RegisterRequest,
    request: Request,
    background: BackgroundTasks,
    us: UserServiceDep,
    codes: EmailCodeServiceDep,
):
    """Email a one-time code; the account is created once the code is entered.
    An address that already has an account gets a sign-in code for it."""
    email = normalize_email(data.email)
    user = us.get_user_by_email(email, ignore_case=True)
    return _send_sign_in_code(
        email, user, data.name.strip(), request, background, codes
    )


@router.post("/token", response_model=Token)
def login(data: CodeSubmit, us: UserServiceDep, codes: EmailCodeServiceDep):
    """Exchange an emailed code for tokens (and create the account on sign-up)."""
    row = codes.redeem(data.challenge_id, data.code, CodePurpose.sign_in)
    if row is None:
        raise HTTPException(status_code=400, detail=INVALID_CODE)
    if row.user_id is not None:
        user = us.get_user_by_id(row.user_id)
        # The address may have changed since the code was sent
        if user is not None and normalize_email(user.email) != row.email:
            user = None
    else:
        user = us.get_or_create_user(row.email, row.name or row.email)
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail=INVALID_CODE)
    if not user.is_verified:
        us.mark_verified(user)
    return issue_tokens(user)


@router.post("/refresh", response_model=Token)
def refresh(body: RefreshRequest, us: UserServiceDep):
    """Exchange a valid refresh token for a new access/refresh token pair."""
    user = verify_token_and_get_user(
        body.refresh_token, us, token_type=REFRESH_TOKEN_TYPE
    )
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    return issue_tokens(user)
