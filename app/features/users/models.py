from datetime import datetime
from typing import Optional

from sqlalchemy import func
from sqlmodel import SQLModel, Field, Relationship


class UserBase(SQLModel):
    email: str = Field(index=True, unique=True)
    name: str = Field(index=True)


class UserRead(UserBase):
    is_active: bool = Field(default=True)
    is_superuser: bool = Field(default=False)
    is_verified: bool = Field(default=False)
    created_at: Optional[datetime] = Field(
        default=None, sa_column_kwargs={"server_default": func.now()}
    )
    updated_at: Optional[datetime] = Field(
        default=None, sa_column_kwargs={"server_default": func.now()}
    )


class UserPublic(UserRead):
    """Public representation of a user."""

    id: int


class User(UserRead, table=True):
    id: int = Field(primary_key=True)

    projects: list["Project"] = Relationship(back_populates="owner")  # noqa: F821
