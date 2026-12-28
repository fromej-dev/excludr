from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlalchemy import DateTime
from sqlmodel import Field, SQLModel


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CodePurpose(str, Enum):
    """What an emailed code may be used for."""

    sign_in = "sign_in"  # also creates the account when signing up
    change_email = "change_email"


class EmailCode(SQLModel, table=True):
    """One request for an emailed code.

    A row is stored for every request, also when no code was sent (unknown or
    deactivated account, address already taken): it then has no ``code_hash`` and
    never verifies. That keeps responses and rate limits the same either way, so
    they do not reveal which addresses have an account.
    """

    id: Optional[int] = Field(default=None, primary_key=True)
    challenge_id: str = Field(
        max_length=64,
        unique=True,
        index=True,
        description="Secret handed to the browser that asked; needed with the code",
    )
    purpose: str = Field(max_length=20, description="CodePurpose")
    email: str = Field(max_length=255, index=True, description="Lower-cased")
    user_id: Optional[int] = Field(
        default=None, foreign_key="user.id", index=True, ondelete="CASCADE"
    )
    name: Optional[str] = Field(
        default=None, max_length=255, description="Name for the account to create"
    )
    code_hash: Optional[str] = Field(default=None, max_length=64)
    attempts: int = Field(default=0)
    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_type=DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    expires_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False)
    used_at: Optional[datetime] = Field(default=None, sa_type=DateTime(timezone=True))
