from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi_fsp import FSPManager
from fastapi_fsp.models import PaginatedResponse

from app.core.database import SessionDep
from app.core.email import send_email
from .schemas import ProfileUpdate
from .services import UserService, UserServiceDep, normalize_email
from .models import User, UserPublic
from ..auth import emails
from ..auth.codes import EmailCodeServiceDep
from ..auth.models import CodePurpose
from ..auth.schemas import CodeRequest, CodeSent, CodeSubmit, Token
from ..auth.services import (
    INVALID_CODE,
    get_current_user,
    get_current_admin_user,
    issue_code,
    issue_tokens,
)

router = APIRouter(tags=["Users"], prefix="/users")

CurrentUser = Annotated[User, Depends(get_current_user)]


@router.get("", response_model=PaginatedResponse[UserPublic])
async def get_users(
    current_user: Annotated[User, Depends(get_current_admin_user)],
    session: SessionDep,
    fsp: Annotated[FSPManager, Depends()],
):
    users = UserService.get_users()
    return fsp.generate_response(users, session)


@router.get("/me", response_model=UserPublic)
def read_users_me(current_user: CurrentUser):
    return current_user


@router.patch("/me", response_model=UserPublic)
def update_users_me(data: ProfileUpdate, current_user: CurrentUser, us: UserServiceDep):
    """Update the signed-in user's profile."""
    if not data.name.strip():
        raise HTTPException(status_code=422, detail="Name cannot be empty")
    return us.update_name(current_user, data.name)


@router.post("/me/email", response_model=CodeSent, status_code=202)
def request_email_change(
    data: CodeRequest,
    request: Request,
    background: BackgroundTasks,
    current_user: CurrentUser,
    us: UserServiceDep,
    codes: EmailCodeServiceDep,
):
    """Email a code to the new address; nothing changes until it is confirmed."""
    email = normalize_email(data.email)
    if email == normalize_email(current_user.email):
        raise HTTPException(status_code=400, detail="This is already your email")
    # Not reported to the caller: the owner of the address reads it in the email
    free = us.get_user_by_email(email, ignore_case=True) is None
    sent, code = issue_code(
        request,
        codes,
        email,
        CodePurpose.change_email,
        user=current_user,
        usable=free,
    )
    message = (
        emails.change_email_code(email, code) if free else emails.address_taken(email)
    )
    background.add_task(send_email, message)
    return sent


@router.post("/me/email/confirm", response_model=Token)
def confirm_email_change(
    data: CodeSubmit,
    background: BackgroundTasks,
    current_user: CurrentUser,
    us: UserServiceDep,
    codes: EmailCodeServiceDep,
):
    """Switch to the new address. Tokens name the email, so a new pair is returned
    and tokens issued for the old address stop working."""
    row = codes.redeem(
        data.challenge_id, data.code, CodePurpose.change_email, user=current_user
    )
    if row is None:
        raise HTTPException(status_code=400, detail=INVALID_CODE)
    if us.get_user_by_email(row.email, ignore_case=True):
        raise HTTPException(status_code=409, detail="Email already registered")
    old_email = current_user.email
    us.update_email(current_user, row.email)
    background.add_task(send_email, emails.email_changed(old_email, row.email))
    return issue_tokens(current_user)


@router.get("/{user_id}", response_model=UserPublic)
async def get_user(
    current_user: Annotated[User, Depends(get_current_admin_user)],
    user_id: int,
    us: UserServiceDep,
):
    user = us.get_user_by_id(user_id=user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user
