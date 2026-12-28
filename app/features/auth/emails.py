"""Texts of the account emails.

Never put anything a visitor typed (such as a name) in these: anyone can have them
sent to any address, so that would let them send their own text in our name.
"""

from html import escape

from app.core.config import get_settings
from app.core.email import EmailMessage


def _message(
    to: str, subject: str, paragraphs: list[str], code: str | None = None
) -> EmailMessage:
    text = list(paragraphs)
    html = [f'<p style="margin:0 0 16px">{escape(p)}</p>' for p in paragraphs]
    if code:
        text.insert(1, code)
        html.insert(
            1,
            '<p style="margin:0 0 16px;font-size:32px;font-weight:700;'
            f'letter-spacing:6px">{code}</p>',
        )
    body = "".join(html)
    return EmailMessage(
        to=to,
        subject=subject,
        text="\n\n".join(text) + "\n",
        html=(
            '<div style="font-family:Arial,sans-serif;font-size:16px;line-height:1.5;'
            f'color:#1a1a1a;max-width:480px">{body}</div>'
        ),
    )


def _expiry() -> str:
    return f"It works once and expires in {get_settings().email_code_expire_minutes} minutes."


def sign_in_code(to: str, code: str) -> EmailMessage:
    return _message(
        to,
        f"{code} is your Excludr sign-in code",
        [
            "Enter this code to sign in to Excludr:",
            _expiry(),
            "Never share this code. If you didn't ask for it, you can ignore this email.",
        ],
        code,
    )


def no_account(to: str) -> EmailMessage:
    return _message(
        to,
        "No Excludr account for this address",
        [
            "Someone tried to sign in to Excludr with this email address, but it has "
            "no account.",
            "If that was you, sign up or use the address you registered with: "
            f"{get_settings().public_app_url.rstrip('/')}/register",
            "Otherwise you can ignore this email.",
        ],
    )


def change_email_code(to: str, code: str) -> EmailMessage:
    return _message(
        to,
        f"{code} confirms your new Excludr email",
        [
            "Enter this code in Excludr to use this address for your account:",
            _expiry(),
            "Never share this code. If you didn't ask for it, you can ignore this email.",
        ],
        code,
    )


def address_taken(to: str) -> EmailMessage:
    return _message(
        to,
        "This address already has an Excludr account",
        [
            "Someone tried to move their Excludr account to this email address, but it "
            "already has an account. Nothing has changed.",
            "If that was you, sign in with this address instead or choose another one.",
        ],
    )


def email_changed(to: str, new_email: str) -> EmailMessage:
    return _message(
        to,
        "Your Excludr email address was changed",
        [
            f"Your Excludr account now uses {new_email}. This address can no longer be "
            "used to sign in to it.",
            "If you didn't do this, contact the Excludr team right away.",
        ],
    )
