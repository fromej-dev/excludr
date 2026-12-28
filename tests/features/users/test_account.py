"""Tests for a user managing their own account (``/users/me``)."""

ME = "api/v1/users/me"


def test_update_name(auth_as):
    client, user = auth_as()
    res = client.patch(ME, json={"name": "  Ada Lovelace "})
    assert res.status_code == 200
    assert res.json()["name"] == "Ada Lovelace"
    assert client.get(ME).json()["name"] == "Ada Lovelace"


def test_update_name_rejects_blank(auth_as):
    client, _ = auth_as()
    assert client.patch(ME, json={"name": "   "}).status_code == 422
    assert client.patch(ME, json={"name": ""}).status_code == 422


def test_account_changes_need_login(client):
    assert client.patch(ME, json={"name": "x"}).status_code == 401
    assert client.post(f"{ME}/email", json={"email": "a@b.org"}).status_code == 401
    body = {"challenge_id": "x", "code": "123456"}
    assert client.post(f"{ME}/email/confirm", json=body).status_code == 401


def _confirm(client, sent, code):
    return client.post(
        f"{ME}/email/confirm",
        json={"challenge_id": sent.json()["challenge_id"], "code": code},
    )


def test_change_email_after_confirming_the_new_address(auth_as, session, mailbox):
    client, user = auth_as()
    old, new = user.email, "new.address@example.org"
    sent = client.post(f"{ME}/email", json={"email": "New.Address@example.org"})
    assert sent.status_code == 202
    assert client.get(ME).json()["email"] == old
    assert mailbox.to(old) == []

    res = _confirm(client, sent, mailbox.code_for(new))
    assert res.status_code == 200
    # The old address is told
    assert new in mailbox.to(old)[0].text
    # The old token names the old email, so it no longer works...
    assert client.get(ME).status_code == 401
    # ...but the new one does
    client.headers["Authorization"] = f"Bearer {res.json()['access_token']}"
    me = client.get(ME).json()
    assert me["email"] == new
    assert me["is_verified"] is True


def test_change_email_to_taken_address(auth_as, a_user, mailbox):
    """The caller is not told; the owner of the address is."""
    other = a_user()
    client, user = auth_as()
    sent = client.post(f"{ME}/email", json={"email": other.email})
    assert sent.status_code == 202
    [message] = mailbox.to(other.email)
    assert "already has an account" in message.text
    assert _confirm(client, sent, "123456").status_code == 400


def test_change_email_when_taken_in_the_meantime(auth_as, a_user, mailbox, session):
    client, _ = auth_as()
    sent = client.post(f"{ME}/email", json={"email": "popular@example.org"})
    other = a_user()
    other.email = "popular@example.org"
    session.add(other)
    session.commit()
    res = _confirm(client, sent, mailbox.code_for("popular@example.org"))
    assert res.status_code == 409


def test_change_email_code_is_bound_to_user_and_purpose(auth_as, mailbox):
    client, user = auth_as()
    new = "new.address@example.org"
    sent = client.post(f"{ME}/email", json={"email": new})
    code = mailbox.code_for(new)
    # Not a sign-in code
    body = {"challenge_id": sent.json()["challenge_id"], "code": code}
    assert client.post("/api/v1/auth/token", json=body).status_code == 400
    # Not for another user
    auth_as()
    assert _confirm(client, sent, code).status_code == 400
    # A sign-in code does not confirm an address
    auth_as(user)
    login = client.post("/api/v1/auth/code", json={"email": user.email})
    assert _confirm(client, login, mailbox.code_for(user.email)).status_code == 400
    assert _confirm(client, sent, code).status_code == 200


def test_change_email_rejects_current_and_malformed(auth_as):
    client, user = auth_as()
    for email, status in ((user.email.upper(), 400), ("not-an-email", 422)):
        assert client.post(f"{ME}/email", json={"email": email}).status_code == status
