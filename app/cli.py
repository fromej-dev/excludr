"""Command-line admin tasks.

Usage::

    python -m app.cli make-admin you@example.com
    python -m app.cli make-admin you@example.com --revoke
    python -m app.cli change-email old@example.com new@example.com
"""

import argparse
import sys
from typing import Optional

from sqlmodel import Session

from app.core.database import engine
from app.features.users.models import User
from app.features.users.services import UserService, normalize_email


def _find_user(session: Session, email: str) -> User:
    user = UserService(session).get_user_by_email(email.strip(), ignore_case=True)
    if user is None:
        raise LookupError(f"No account with e-mail {email!r}; register it first")
    return user


def make_admin(session: Session, email: str, revoke: bool = False) -> str:
    """Grant (or revoke) admin rights for an existing account.

    Raises:
        LookupError: no account with that e-mail address.
    """
    user = _find_user(session, email)
    user.is_superuser = not revoke
    session.add(user)
    session.commit()
    return f"{user.email} is {'no longer' if revoke else 'now'} an admin"


def change_email(session: Session, old_email: str, new_email: str) -> str:
    """Correct the address of someone who cannot receive sign-in codes.

    Raises:
        LookupError: no account with the old address, or the new one is taken.
    """
    user = _find_user(session, old_email)
    new_email = normalize_email(new_email)
    other = UserService(session).get_user_by_email(new_email, ignore_case=True)
    if other is not None and other.id != user.id:
        raise LookupError(f"{new_email} already has an account")
    old_email = user.email
    user.email = new_email
    user.is_verified = False  # until they sign in with a code
    session.add(user)
    session.commit()
    return f"{old_email} is now {new_email}"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("make-admin", help="give an account admin rights")
    admin.add_argument("email")
    admin.add_argument("--revoke", action="store_true", help="remove admin rights")
    change = commands.add_parser("change-email", help="correct an account's address")
    change.add_argument("old_email")
    change.add_argument("new_email")
    args = parser.parse_args(argv)

    with Session(engine) as session:
        try:
            if args.command == "change-email":
                print(change_email(session, args.old_email, args.new_email))
            else:
                print(make_admin(session, args.email, args.revoke))
        except LookupError as e:
            print(e, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
