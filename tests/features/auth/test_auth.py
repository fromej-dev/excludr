"""Signing in and up with emailed codes, and tokens."""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlmodel import select

from app.core import email as email_module
from app.core.config import get_settings
from app.features.auth import emails
from app.features.auth.models import EmailCode
from app.features.users.models import User

settings = get_settings()
AUTH = f"{settings.api_prefix}/auth"


def _request(client, email, name=None):
    if name is None:
        return client.post(f"{AUTH}/code", json={"email": email})
    return client.post(f"{AUTH}/register", json={"email": email, "name": name})


def _submit(client, sent, code):
    return client.post(
        f"{AUTH}/token",
        json={"challenge_id": sent.json()["challenge_id"], "code": code},
    )


def _wrong(code: str) -> str:
    return "000000" if code != "000000" else "111111"


# --- Sign in -----------------------------------------------------------------------


def test_sign_in_with_code(client, a_user, mailbox, session):
    user = a_user()
    sent = _request(client, user.email)
    assert sent.status_code == 202
    assert sent.json()["expires_in"] == 600
    [message] = mailbox.to(user.email)
    code = mailbox.code_for(user.email)
    assert code in message.subject and code in message.html
    assert code not in sent.text

    body = _submit(client, sent, code).json()
    assert body["access_token"] and body["refresh_token"]
    assert body["access_token"] != body["refresh_token"]
    session.refresh(user)
    assert user.is_verified


def test_code_is_not_stored_in_plain_text(client, a_user, mailbox, session):
    user = a_user()
    _request(client, user.email)
    row = session.exec(select(EmailCode)).one()
    assert mailbox.code_for(user.email) not in row.model_dump_json(
        exclude={"challenge_id", "code_hash"}
    )
    assert len(row.code_hash) == 64


def test_code_works_once(client, a_user, mailbox):
    user = a_user()
    sent = _request(client, user.email)
    code = mailbox.code_for(user.email)
    assert _submit(client, sent, code).status_code == 200
    assert _submit(client, sent, code).status_code == 400


def test_code_expires(client, a_user, mailbox, session):
    user = a_user()
    sent = _request(client, user.email)
    row = session.exec(select(EmailCode)).one()
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    session.add(row)
    session.commit()
    assert _submit(client, sent, mailbox.code_for(user.email)).status_code == 400


def test_code_is_blocked_after_five_wrong_attempts(client, a_user, mailbox):
    user = a_user()
    sent = _request(client, user.email)
    code = mailbox.code_for(user.email)
    for _ in range(5):
        assert _submit(client, sent, _wrong(code)).status_code == 400
    assert _submit(client, sent, code).status_code == 400


def test_wrong_attempts_do_not_block_another_request(client, a_user, mailbox):
    """Someone guessing on their own request cannot lock the owner out."""
    user = a_user()
    attacker = _request(client, user.email)
    for _ in range(5):
        _submit(client, attacker, _wrong(mailbox.code_for(user.email)))
    owner = _request(client, user.email)
    assert _submit(client, owner, mailbox.code_for(user.email)).status_code == 200


def test_code_needs_the_request_it_was_sent_for(client, a_user, mailbox):
    a, b = a_user(), a_user()
    _request(client, a.email)
    other = _request(client, b.email)
    code_a, code_b = mailbox.code_for(a.email), mailbox.code_for(b.email)
    if code_a != code_b:
        assert _submit(client, other, code_a).status_code == 400


@pytest.mark.parametrize("code", ["12345", "1234567", "abcdef", ""])
def test_malformed_code_is_rejected(client, a_user, code):
    assert _submit(client, _request(client, a_user().email), code).status_code == 422


def test_email_case_and_spaces_do_not_matter(client, a_user, mailbox, session):
    user = a_user()
    user.email = "Old.Account@Example.org"  # from before addresses were lower-cased
    session.add(user)
    session.commit()
    sent = _request(client, " old.account@EXAMPLE.org ")
    # Sent to the stored address, never to a look-alike that was typed
    code = mailbox.code_for("Old.Account@Example.org")
    assert _submit(client, sent, code).status_code == 200


def test_code_for_an_old_address_stops_working(client, a_user, mailbox, session):
    user = a_user()
    old = user.email
    sent = _request(client, old)
    user.email = "moved@example.org"
    session.add(user)
    session.commit()
    assert _submit(client, sent, mailbox.code_for(old)).status_code == 400


# --- Nothing reveals whether an account exists -------------------------------------


def test_unknown_address_gets_the_same_response(client, a_user, mailbox, session):
    known = _request(client, a_user().email)
    unknown = _request(client, "nobody@example.org")
    assert unknown.status_code == known.status_code == 202
    assert unknown.json().keys() == known.json().keys()
    assert unknown.json()["expires_in"] == known.json()["expires_in"]
    [message] = mailbox.to("nobody@example.org")
    assert "/register" in message.text
    assert _submit(client, unknown, "123456").json() == {
        "detail": "This code is incorrect or has expired"
    }
    assert not session.exec(
        select(User).where(User.email == "nobody@example.org")
    ).first()


def test_inactive_user_gets_no_code(client, a_user, mailbox, session):
    user = a_user()
    user.is_active = False
    session.add(user)
    session.commit()
    assert _request(client, user.email).status_code == 202
    assert _request(client, user.email, name="X").status_code == 202
    assert mailbox.messages == []


def test_user_deactivated_after_the_code_was_sent(client, a_user, mailbox, session):
    user = a_user()
    sent = _request(client, user.email)
    user.is_active = False
    session.add(user)
    session.commit()
    assert _submit(client, sent, mailbox.code_for(user.email)).status_code == 400


@pytest.mark.parametrize("known", [True, False])
def test_requests_per_address_are_limited(client, a_user, known):
    email = a_user().email if known else "nobody@example.org"
    for _ in range(settings.email_codes_per_hour):
        assert _request(client, email).status_code == 202
    limited = _request(client, email.upper())
    assert limited.status_code == 429
    assert 0 < int(limited.headers["Retry-After"]) <= 3601
    assert _request(client, a_user().email).status_code == 202


# --- Sign up -----------------------------------------------------------------------


def test_register_creates_the_account_only_after_the_code(client, mailbox, session):
    sent = _request(client, "New.Person@Example.org", name=" New Person ")
    assert sent.status_code == 202
    by_email = select(User).where(User.email == "new.person@example.org")
    assert session.exec(by_email).first() is None

    code = mailbox.code_for("new.person@example.org")
    assert _submit(client, sent, code).status_code == 200
    user = session.exec(by_email).one()
    assert user.name == "New Person"
    assert user.is_verified and user.is_active and not user.is_superuser


def test_name_is_never_put_in_the_email(client, mailbox):
    _request(client, "victim@example.org", name="WIN at evil.example")
    assert "evil" not in mailbox.messages[0].model_dump_json()


def test_register_with_existing_address_signs_in(client, a_user, mailbox, session):
    user = a_user()
    name = user.name
    sent = _request(client, user.email, name="Someone Else")
    assert sent.status_code == 202
    res = _submit(client, sent, mailbox.code_for(user.email))
    assert res.status_code == 200
    session.refresh(user)
    assert user.name == name


def test_two_pending_sign_ups_make_one_account(client, mailbox, session):
    email = "twice@example.org"
    first = _request(client, email, name="First")
    first_code = mailbox.code_for(email)
    second = _request(client, email, name="Second")
    assert _submit(client, first, first_code).status_code == 200
    assert _submit(client, second, mailbox.code_for(email)).status_code == 200
    assert session.exec(select(User).where(User.email == email)).one().name == "First"


# --- Refresh tokens / token typing -------------------------------------------------


def test_refresh_returns_new_working_access_token(client, a_user, sign_in):
    user = a_user()
    refresh = sign_in(user.email)["refresh_token"]
    res = client.post(
        f"{settings.api_prefix}/auth/refresh", json={"refresh_token": refresh}
    )
    assert res.status_code == 200
    body = res.json()
    assert body["access_token"] and body["refresh_token"]
    me = client.get(
        f"{settings.api_prefix}/users/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == user.email


def test_refresh_token_rejected_as_access_token(client, a_user, sign_in):
    user = a_user()
    refresh = sign_in(user.email)["refresh_token"]
    res = client.get(
        f"{settings.api_prefix}/users/me",
        headers={"Authorization": f"Bearer {refresh}"},
    )
    assert res.status_code == 401


def test_access_token_rejected_by_refresh_endpoint(client, a_user, sign_in):
    user = a_user()
    access = sign_in(user.email)["access_token"]
    res = client.post(
        f"{settings.api_prefix}/auth/refresh", json={"refresh_token": access}
    )
    assert res.status_code == 401


def test_refresh_with_garbage_token(client):
    res = client.post(
        f"{settings.api_prefix}/auth/refresh", json={"refresh_token": "nope"}
    )
    assert res.status_code == 401


def test_refresh_rejected_for_inactive_user(client, a_user, session, sign_in):
    user = a_user()
    refresh = sign_in(user.email)["refresh_token"]
    user.is_active = False
    session.add(user)
    session.commit()
    res = client.post(
        f"{settings.api_prefix}/auth/refresh", json={"refresh_token": refresh}
    )
    assert res.status_code == 401


def test_expired_refresh_token_rejected(client, a_user):
    from datetime import timedelta

    from app.features.auth.services import create_refresh_token

    user = a_user()
    token = create_refresh_token(
        {"sub": user.email}, expires_delta=timedelta(seconds=-5)
    )
    res = client.post(
        f"{settings.api_prefix}/auth/refresh", json={"refresh_token": token}
    )
    assert res.status_code == 401


# --- Inactive users ------------------------------------------------------------------


def test_inactive_user_token_rejected(client, a_user, token_for, session):
    user = a_user()
    token = token_for(user)
    user.is_active = False
    session.add(user)
    session.commit()
    res = client.get(
        f"{settings.api_prefix}/users/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 401


# --- Rate limiting per client --------------------------------------------------------


def test_requests_per_client_are_limited(client, a_user, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_limit_attempts", 2)
    for _ in range(2):
        assert _request(client, a_user().email).status_code == 202
    res = _request(client, a_user().email)
    assert res.status_code == 429
    assert "Retry-After" in res.headers


def test_rate_limiter_window_expires():
    from app.core.rate_limit import SlidingWindowRateLimiter

    now = [1000.0]
    limiter = SlidingWindowRateLimiter(clock=lambda: now[0])
    limiter.record("k", window_seconds=10)
    limiter.record("k", window_seconds=10)
    assert limiter.is_limited("k", max_attempts=2, window_seconds=10)
    now[0] += 11
    assert not limiter.is_limited("k", max_attempts=2, window_seconds=10)


# --- Sending through Resend ----------------------------------------------------------


@pytest.fixture
def resend(monkeypatch):
    """Answer Resend calls with the queued responses; returns the requests made."""

    def _resend(*responses):
        queue, requests = list(responses), []

        def handler(request):
            requests.append(request)
            response = queue.pop(0)
            if isinstance(response, Exception):
                raise response
            return response

        monkeypatch.setattr(
            email_module,
            "get_http_client",
            lambda: httpx.Client(
                base_url=email_module.RESEND_API_URL,
                transport=httpx.MockTransport(handler),
            ),
        )
        monkeypatch.setattr(email_module, "RETRY_DELAY_SECONDS", 0)
        return requests

    return _resend


def test_send_email_calls_resend(resend):
    requests = resend(httpx.Response(200, json={"id": "1"}))
    assert email_module.send_email(emails.sign_in_code("a@example.org", "123456"))
    [request] = requests
    assert str(request.url) == "https://api.resend.com/emails"
    assert request.headers["Authorization"] == "Bearer re_test"
    body = json.loads(request.content)
    assert body["to"] == ["a@example.org"]
    assert body["from"] == settings.email_from
    assert "123456" in body["subject"]


def test_send_email_retries_without_sending_twice(resend):
    requests = resend(
        httpx.ConnectError("down"), httpx.Response(503), httpx.Response(200, json={})
    )
    assert email_module.send_email(emails.no_account("a@example.org"))
    assert len(requests) == 3
    assert len({r.headers["Idempotency-Key"] for r in requests}) == 1


def test_failed_email_is_logged_without_the_code(resend, caplog):
    requests = resend(httpx.Response(403, json={"name": "invalid_from_address"}))
    assert not email_module.send_email(emails.sign_in_code("a@example.org", "123456"))
    assert len(requests) == 1
    assert "invalid_from_address" in caplog.text
    assert "123456" not in caplog.text and "a@example.org" not in caplog.text


def test_dev_outbox_replaces_resend(resend, monkeypatch, tmp_path):
    requests = resend()
    outbox = tmp_path / "outbox.jsonl"
    monkeypatch.setattr(settings, "email_dev_outbox", str(outbox))
    assert email_module.send_email(emails.sign_in_code("a@example.org", "123456"))
    assert json.loads(outbox.read_text())["to"] == "a@example.org"
    assert requests == []


def test_no_codes_without_email_configuration(client, a_user, monkeypatch):
    monkeypatch.setattr(settings, "resend_api_key", None)
    assert _request(client, a_user().email).status_code == 503
    assert _request(client, "nobody@example.org").status_code == 503
