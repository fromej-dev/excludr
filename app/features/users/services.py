from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, func, select

from .models import User
from ...core.database import SessionDep


def normalize_email(email: str) -> str:
    """The form new addresses are stored in and codes are requested for."""
    return email.strip().lower()


class UserService:
    """Service class for managing User-related operations."""

    def __init__(self, session: Session):
        """Initialize UserService with database session.

        Args:
            session (Session): SQLModel database session
        """
        self.session = session

    @staticmethod
    def get_users():
        """Get select statement for all users.

        Returns:
            Select statement for querying all users
        """
        return select(User)

    def get_user_by_id(self, user_id: int):
        """Get user by their ID.

        Args:
            user_id (int): ID of the user to retrieve

        Returns:
            User: User object if found, None otherwise
        """
        return self.session.exec(select(User).where(User.id == user_id)).first()

    def get_user_by_email(self, email: str, ignore_case: bool = False):
        """Get user by their email address.

        Args:
            email (str): Email address of the user to retrieve
            ignore_case (bool): Fall back to a match that differs only in case
                (accounts from before addresses were lower-cased)

        Returns:
            User: User object if found, None otherwise
        """
        user = self.session.exec(select(User).where(User.email == email)).first()
        if user is None and ignore_case:
            user = self.session.exec(
                select(User)
                .where(func.lower(User.email) == normalize_email(email))
                .order_by(User.id)
            ).first()
        return user

    def get_or_create_user(self, email: str, name: str) -> User:
        """The account for a confirmed address, created if there is none yet."""
        user = self.get_user_by_email(email, ignore_case=True)
        if user is None:
            user = User(email=normalize_email(email), name=name, is_verified=True)
            self.session.add(user)
            try:
                self.session.commit()
            except IntegrityError:  # a simultaneous sign-up got there first
                self.session.rollback()
                return self.get_user_by_email(normalize_email(email))
            self.session.refresh(user)
        return user

    def mark_verified(self, user: User) -> User:
        """Record that ``user`` proved to own their email address."""
        user.is_verified = True
        return self._save(user)

    def update_name(self, user: User, name: str) -> User:
        """Rename ``user``."""
        user.name = name.strip()
        return self._save(user)

    def update_email(self, user: User, email: str) -> User:
        """Change the email ``user`` signs in with (callers check it is free and
        that the user has confirmed it)."""
        user.email = normalize_email(email)
        user.is_verified = True
        return self._save(user)

    def _save(self, user: User) -> User:
        user.updated_at = datetime.now(timezone.utc)
        self.session.add(user)
        self.session.commit()
        self.session.refresh(user)
        return user


def get_user_service(session: SessionDep):
    """Dependency injection function to get UserService instance.

    Args:
        session (SessionDep): Database session dependency

    Returns:
        UserService: Instantiated UserService
    """
    return UserService(session=session)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]
