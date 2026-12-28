"""One-time codes sent by email: sign-in, sign-up and changing the address."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional

from fastapi import Depends
from sqlmodel import Session, delete, func, select, update

from app.core.config import get_settings
from app.core.database import SessionDep
from app.features.users.models import User
from app.features.users.services import normalize_email
from .models import CodePurpose, EmailCode

CODE_DIGITS = 6
_HOUR = timedelta(hours=1)
_DAY = timedelta(days=1)
# Leave the conditions to the database: SQLAlchemy would otherwise also evaluate them on
# loaded rows, which fails on SQLite's timezone-less dates. Every commit expires those rows.
_IN_DATABASE = {"synchronize_session": False}


class TooManyCodesError(Exception):
    """This address has been asked for too many codes; try again later."""

    def __init__(self, retry_after: int):
        super().__init__("Too many codes requested")
        self.retry_after = retry_after


def _hash_code(challenge_id: str, code: str) -> str:
    """Keyed hash: a plain hash of six digits is reversed in no time."""
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"{challenge_id}:{code}".encode(), hashlib.sha256).hexdigest()


class EmailCodeService:
    def __init__(self, session: Session):
        self.session = session

    def issue(
        self,
        email: str,
        purpose: CodePurpose,
        *,
        user: Optional[User] = None,
        name: Optional[str] = None,
        usable: bool = True,
    ) -> tuple[EmailCode, str]:
        """Store a request for ``email`` and return it with its code.

        With ``usable=False`` the request is only recorded (see :class:`EmailCode`)
        and the returned code never verifies.

        Raises:
            TooManyCodesError: the hourly or daily limit for the address is reached.
        """
        settings = get_settings()
        now = datetime.now(timezone.utc)
        email = normalize_email(email)
        self._check_limit(email, now, _HOUR, settings.email_codes_per_hour)
        self._check_limit(email, now, _DAY, settings.email_codes_per_day)

        # Older rows no longer count for any limit
        self.session.exec(
            delete(EmailCode).where(EmailCode.created_at < now - _DAY),
            execution_options=_IN_DATABASE,
        )
        challenge_id = secrets.token_urlsafe(32)
        code = f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"
        row = EmailCode(
            challenge_id=challenge_id,
            purpose=purpose.value,
            email=email,
            user_id=user.id if user else None,
            name=name,
            code_hash=_hash_code(challenge_id, code) if usable else None,
            created_at=now,
            expires_at=now + timedelta(minutes=settings.email_code_expire_minutes),
        )
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return row, code

    def redeem(
        self,
        challenge_id: str,
        code: str,
        purpose: CodePurpose,
        user: Optional[User] = None,
    ) -> Optional[EmailCode]:
        """Use up a code. Returns its request, or None if it is wrong, expired,
        already used, out of attempts or (with ``user``) someone else's."""
        now = datetime.now(timezone.utc)
        conditions = [
            EmailCode.challenge_id == challenge_id,
            EmailCode.purpose == purpose.value,
            EmailCode.used_at.is_(None),
            EmailCode.expires_at > now,
        ]
        if user is not None:
            conditions.append(EmailCode.user_id == user.id)

        # Count the attempt in one statement before looking at the code, so parallel
        # guesses cannot get past the limit
        counted = self.session.exec(
            update(EmailCode)
            .where(
                *conditions,
                EmailCode.attempts < get_settings().email_code_max_attempts,
            )
            .values(attempts=EmailCode.attempts + 1),
            execution_options=_IN_DATABASE,
        )
        self.session.commit()
        if counted.rowcount != 1:
            return None
        row = self.session.exec(
            select(EmailCode).where(EmailCode.challenge_id == challenge_id)
        ).one()
        if row.code_hash is None or not hmac.compare_digest(
            row.code_hash, _hash_code(challenge_id, code)
        ):
            return None

        # Only one of two simultaneous correct attempts wins
        used = self.session.exec(
            update(EmailCode).where(*conditions).values(used_at=now),
            execution_options=_IN_DATABASE,
        )
        self.session.commit()
        if used.rowcount != 1:
            return None
        self.session.refresh(row)
        return row

    def _check_limit(
        self, email: str, now: datetime, window: timedelta, limit: int
    ) -> None:
        count, oldest = self.session.exec(
            select(func.count(), func.min(EmailCode.created_at)).where(
                EmailCode.email == email, EmailCode.created_at > now - window
            )
        ).one()
        if count >= limit:
            if oldest is None:
                raise TooManyCodesError(1)
            if oldest.tzinfo is None:  # SQLite drops the timezone
                oldest = oldest.replace(tzinfo=timezone.utc)
            wait = int((oldest + window - now).total_seconds()) + 1
            raise TooManyCodesError(max(1, wait))


def get_email_code_service(session: SessionDep) -> EmailCodeService:
    return EmailCodeService(session=session)


EmailCodeServiceDep = Annotated[EmailCodeService, Depends(get_email_code_service)]
