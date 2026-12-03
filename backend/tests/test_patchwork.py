from pathlib import Path
from dataclasses import replace
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from fastapi.testclient import TestClient

import auth_database
import backup_service
import database
from routers import patchwork
from security import AccountContext


@pytest.fixture
def patchwork_families(tmp_path, monkeypatch):
    family_a = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(family_a))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    monkeypatch.setattr(patchwork.auth, "_smtp_configured", lambda: True)
    monkeypatch.setattr(patchwork.auth, "_send_email", lambda recipient, subject, body: None)
    database.init_db()
    auth_database.init_auth_db()
    conn = auth_database.get_auth_connection()
    conn.executemany(
        "INSERT INTO families (id, name, db_key, created_at) VALUES (?, ?, ?, '2026')",
        [("a", "Familie A", "default"), ("b", "Familie B", "b" * 32)],
    )
    conn.executemany(
        """INSERT INTO accounts
           (id, family_id, email, display_name, password_hash, role, email_verified, created_at)
           VALUES (?, ?, ?, 'Person', 'hash', 'adult', 1, '2026')""",
        [(1, "a", "one@example.invalid"), (2, "a", "two@example.invalid"),
         (3, "b", "three@example.invalid")],
    )
    conn.commit()
    conn.close()
    family_b = auth_database.get_family_db_path("b" * 32)
    family_b.parent.mkdir(parents=True, exist_ok=True)
    database.init_db(family_b)
    conn = database.get_db_connection(family_a)
    conn.executemany(
        "INSERT INTO users (id, name, role) VALUES (?, ?, 'child_10')",
        [(101, "Kind A"), (102, "Privat")],
    )
    conn.execute(
        """INSERT INTO time_blocks (user_id, title, day_of_week, start_time, end_time, type)
           VALUES (101, 'Schule', 'Montag', '08:00', '09:00', 'school')"""
    )
    conn.commit()
    conn.close()

    def actor(account_id, family, path):
        return AccountContext(account_id, family, f"{account_id}@example.invalid", "Person",
                              "adult", None, False, Path(path))

    return family_a, actor(1, "a", family_a), actor(2, "a", family_a), actor(3, "b", family_b)


def test_reverse_member_request_email_preferences_and_revocation(patchwork_families, monkeypatch):
    _, owner, other_parent, recipient = patchwork_families
    conn = database.get_db_connection(recipient.db_file)
    conn.execute("INSERT INTO users (id, name, role, color_code) VALUES (201, 'Caro', 'adult', '#112233')")
    conn.commit()
    conn.close()
    conn = auth_database.get_auth_connection()
    conn.execute("UPDATE accounts SET profile_id = 201 WHERE id = ?", (recipient.id,))
    conn.commit()
    conn.close()
    recipient = replace(recipient, profile_id=201)
    emails = []
    monkeypatch.setattr(patchwork.auth, "_send_email", lambda *args: emails.append(args))
    share_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read",
                              individual=True, mutual_names=True, all_member_names=True), owner,
    )["id"]
    patchwork.accept_share(share_id, recipient, patchwork.ShareAcceptance(mutual_names=True, all_member_names=True))
    assert patchwork.request_invited_member_calendar(share_id, 201, owner) == {"status": "pending"}
    assert [email[0] for email in emails] == ["three@example.invalid"]
    assert "family-calendar-requests=1" in emails[0][2]
    reverse_id = patchwork.list_invited_family(share_id, owner)["reverse_share_id"]
    assert patchwork.list_requestable_members(reverse_id, owner) == [
        {"id": 201, "name": "Caro", "status": "pending"}
    ]
    with pytest.raises(HTTPException):
        patchwork.update_shared_profile_preferences(
            reverse_id, 201, patchwork.ProfileVisibility(visible=False, color_code="#abcdef"), owner,
        )
    assert patchwork.list_profile_requests(recipient)[0]["status"] == "pending"
    patchwork.decide_profile_request(reverse_id, 201, patchwork.ProfileRequestDecision(allow=True), recipient)
    patchwork.update_shared_profile_preferences(
        reverse_id, 201, patchwork.ProfileVisibility(visible=False, color_code="#abcdef"), owner,
    )
    profile = patchwork.get_shared_calendar(reverse_id, owner)["profiles"][0]
    assert profile["visible"] is False
    assert profile["color_code"] == "#abcdef"
    conn = auth_database.get_auth_connection()
    conn.execute("UPDATE accounts SET is_active = 0 WHERE id = ?", (recipient.id,))
    conn.commit()
    conn.close()
    with pytest.raises(HTTPException):
        patchwork.get_shared_calendar(reverse_id, owner)
    conn = auth_database.get_auth_connection()
    conn.execute("UPDATE accounts SET is_active = 1 WHERE id = ?", (recipient.id,))
    conn.commit()
    conn.close()
    with pytest.raises(HTTPException):
        patchwork.update_shared_profile_preferences(
            reverse_id, 201, patchwork.ProfileVisibility(visible=True), other_parent,
        )
    conn = database.get_db_connection(recipient.db_file)
    assert conn.execute("SELECT color_code FROM users WHERE id = 201").fetchone()[0] == "#112233"
    conn.close()
    patchwork.revoke_share(share_id, owner)
    with pytest.raises(HTTPException):
        patchwork.get_shared_calendar(reverse_id, owner)


def test_request_email_failure_reports_saved_request_and_allows_retry(patchwork_families, monkeypatch):
    _, owner, _, recipient = patchwork_families
    share_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read", individual=True),
        owner,
    )["id"]
    patchwork.accept_share(share_id, recipient)
    monkeypatch.setattr(patchwork.auth, "_smtp_configured", lambda: False)
    with pytest.raises(HTTPException) as unavailable:
        patchwork.request_member_calendar(share_id, 101, recipient)
    assert unavailable.value.status_code == 503
    assert patchwork.list_requestable_members(share_id, recipient)[0]["status"] == "none"
    monkeypatch.setattr(patchwork.auth, "_smtp_configured", lambda: True)
    def fail_email(*args):
        raise HTTPException(status_code=503, detail="SMTP ausgefallen.")
    monkeypatch.setattr(patchwork.auth, "_send_email", fail_email)
    with pytest.raises(HTTPException) as error:
        patchwork.request_member_calendar(share_id, 101, recipient)
    assert error.value.status_code == 503
    assert "Anfrage wurde gespeichert" in error.value.detail
    assert patchwork.list_requestable_members(share_id, recipient)[0]["status"] == "pending"
    sent = []
    monkeypatch.setattr(patchwork.auth, "_send_email", lambda *args: sent.append(args))
    patchwork.request_member_calendar(share_id, 101, recipient)
    assert {item[0] for item in sent} == {"one@example.invalid", "two@example.invalid"}


def test_share_requires_all_source_adults_and_recipient_and_can_be_revoked(patchwork_families):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        share_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="read"), owner
        )["id"]
    with pytest.raises(HTTPException) as error:
        patchwork.get_shared_calendar(share_id, recipient)
    assert error.value.status_code == 404
    with pytest.raises(HTTPException):
        patchwork.accept_share(share_id, recipient)
    patchwork.approve_share(share_id, other_parent)
    patchwork.accept_share(share_id, recipient)
    shared = patchwork.get_shared_calendar(share_id, recipient)
    assert [profile["name"] for profile in shared["profiles"]] == ["Kind A"]
    assert [block["title"] for block in shared["blocks"]] == ["Schule"]
    with pytest.raises(HTTPException):
        patchwork.create_shared_block(
            share_id,
            patchwork.SharedBlock(profile_id=101, title="Termin", day_of_week="Montag",
                                  start_time="10:00", end_time="11:00", type="school"),
            recipient,
        )
    patchwork.revoke_share(share_id, other_parent)
    with pytest.raises(HTTPException):
        patchwork.get_shared_calendar(share_id, recipient)


def test_individual_requests_require_the_member_or_an_adult_for_unregistered_profiles(patchwork_families):
    family_a, owner, other_parent, recipient = patchwork_families
    conn = auth_database.get_auth_connection()
    conn.execute("UPDATE accounts SET profile_id = 102 WHERE id = 1")
    conn.commit()
    conn.close()
    owner = replace(owner, profile_id=102)

    share_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read", individual=True),
        owner,
    )["id"]
    with pytest.raises(HTTPException):
        patchwork.list_requestable_members(share_id, recipient)
    patchwork.accept_share(share_id, recipient)
    assert [member["name"] for member in patchwork.list_requestable_members(share_id, recipient)] == [
        "Kind A", "Privat"
    ]
    assert patchwork.get_shared_calendar(share_id, recipient)["blocks"] == []

    patchwork.request_member_calendar(share_id, 101, recipient)
    patchwork.request_member_calendar(share_id, 102, recipient)
    assert [request["profile_id"] for request in patchwork.list_profile_requests(other_parent)] == [101]
    with pytest.raises(HTTPException):
        patchwork.decide_profile_request(
            share_id, 102, patchwork.ProfileRequestDecision(allow=True), other_parent,
        )
    patchwork.decide_profile_request(share_id, 102, patchwork.ProfileRequestDecision(allow=True), owner)
    patchwork.decide_profile_request(share_id, 101, patchwork.ProfileRequestDecision(allow=True), other_parent)
    shared = patchwork.get_shared_calendar(share_id, recipient)
    assert {profile["id"] for profile in shared["profiles"]} == {101, 102}
    assert [block["title"] for block in shared["blocks"]] == ["Schule"]

    # A newly registered owner must approve again; the earlier adult decision is not inherited.
    conn = auth_database.get_auth_connection()
    conn.execute("UPDATE accounts SET profile_id = 101 WHERE id = 2")
    conn.commit()
    conn.close()
    shared = patchwork.get_shared_calendar(share_id, recipient)
    assert [profile["id"] for profile in shared["profiles"]] == [102]
    assert shared["blocks"] == []
    assert next(item for item in patchwork.list_requestable_members(share_id, recipient) if item["id"] == 101)["status"] == "pending"

    other_parent = replace(other_parent, profile_id=101)
    patchwork.decide_profile_request(share_id, 101, patchwork.ProfileRequestDecision(allow=True), other_parent)
    patchwork.decide_profile_request(share_id, 101, patchwork.ProfileRequestDecision(allow=False), other_parent)
    assert patchwork.get_shared_calendar(share_id, recipient)["blocks"] == []


def test_mutual_family_names_require_acceptance_and_remain_separate(patchwork_families):
    family_a, owner, other_parent, recipient = patchwork_families
    conn = database.get_db_connection(family_a)
    conn.execute("INSERT INTO users (name, role, is_active) VALUES ('Inaktiv A', 'adult', 0)")
    conn.commit()
    conn.close()
    conn = database.get_db_connection(recipient.db_file)
    conn.executemany(
        "INSERT INTO users (id, name, role, is_active) VALUES (?, ?, 'adult', ?)",
        [(1, "Caro", 1), (2, "Inaktiv", 0)],
    )
    conn.commit()
    conn.close()
    share_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read",
                              individual=True, mutual_names=True),
        owner,
    )["id"]
    assert next(item for item in patchwork.list_shares(recipient) if item["id"] == share_id)["mutual_names"]
    with pytest.raises(HTTPException):
        patchwork.list_invited_family(share_id, owner)
    with pytest.raises(HTTPException) as error:
        patchwork.accept_share(share_id, recipient)
    assert error.value.status_code == 422
    patchwork.accept_share(share_id, recipient, patchwork.ShareAcceptance(mutual_names=True))
    assert patchwork.list_invited_family(share_id, owner) == {
        "family_name": "Familie B", "members": [{"id": 1, "name": "Caro"}],
    }
    assert [member["name"] for member in patchwork.list_requestable_members(share_id, recipient)] == [
        "Kind A", "Privat"
    ]
    assert [member["name"] for member in patchwork.list_family_member_names(share_id, recipient)] == [
        "Kind A", "Privat"
    ]
    conn = database.get_db_connection(family_a)
    legacy_id = conn.execute("SELECT id FROM users WHERE name = 'Inaktiv A'").fetchone()[0]
    conn.close()
    with pytest.raises(HTTPException):
        patchwork.request_member_calendar(share_id, legacy_id, recipient)
    assert patchwork.get_shared_calendar(share_id, recipient)["blocks"] == []
    with pytest.raises(HTTPException):
        patchwork.list_invited_family(share_id, other_parent)
    with pytest.raises(HTTPException):
        patchwork.list_invited_family(share_id, recipient)
    conn = auth_database.get_auth_connection()
    conn.execute("UPDATE accounts SET is_active = 0 WHERE id = ?", (recipient.id,))
    conn.commit()
    conn.close()
    with pytest.raises(HTTPException):
        patchwork.list_invited_family(share_id, owner)
    conn = auth_database.get_auth_connection()
    conn.execute("UPDATE accounts SET is_active = 1 WHERE id = ?", (recipient.id,))
    conn.commit()
    conn.close()
    patchwork.revoke_share(share_id, recipient)
    with pytest.raises(HTTPException):
        patchwork.list_invited_family(share_id, owner)
    with pytest.raises(HTTPException):
        patchwork.list_requestable_members(share_id, recipient)


def test_inactive_member_names_require_explicit_consent_from_both_accounts(patchwork_families):
    family_a, owner, _, recipient = patchwork_families
    for path in (family_a, recipient.db_file):
        conn = database.get_db_connection(path)
        conn.execute("INSERT INTO users (name, role, is_active) VALUES ('Inaktiv', 'adult', 0)")
        conn.commit()
        conn.close()
    share_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read",
                              individual=True, mutual_names=True, all_member_names=True),
        owner,
    )["id"]
    with pytest.raises(HTTPException):
        patchwork.accept_share(share_id, recipient, patchwork.ShareAcceptance(mutual_names=True))
    patchwork.accept_share(share_id, recipient, patchwork.ShareAcceptance(mutual_names=True, all_member_names=True))
    assert [member["name"] for member in patchwork.list_family_member_names(share_id, recipient)] == [
        "Inaktiv", "Kind A", "Privat"
    ]
    assert [member["name"] for member in patchwork.list_invited_family(share_id, owner)["members"]] == ["Inaktiv"]
    assert [member["name"] for member in patchwork.list_requestable_members(share_id, recipient)] == [
        "Inaktiv", "Kind A", "Privat"
    ]
    assert patchwork.get_shared_calendar(share_id, recipient)["blocks"] == []
    conn = database.get_db_connection(family_a)
    legacy_id = conn.execute("SELECT id FROM users WHERE name = 'Inaktiv'").fetchone()[0]
    conn.execute(
        """INSERT INTO time_blocks (user_id, title, day_of_week, start_time, end_time, type)
           VALUES (?, 'Privater Termin', 'Montag', '10:00', '11:00', 'school')""",
        (legacy_id,),
    )
    conn.commit()
    conn.close()
    conn = auth_database.get_auth_connection()
    conn.execute(
        """INSERT INTO patchwork_profile_requests (share_id, profile_id, status, approved_by)
           VALUES (?, ?, 'approved', ?)""", (share_id, legacy_id, owner.id)
    )
    conn.execute("INSERT INTO patchwork_share_profiles (share_id, profile_id) VALUES (?, ?)", (share_id, legacy_id))
    conn.commit()
    conn.close()
    assert patchwork.get_shared_calendar(share_id, recipient)["blocks"] == []
    member = next(item for item in patchwork.list_requestable_members(share_id, recipient) if item["id"] == legacy_id)
    assert member["status"] == "pending"
    patchwork.request_member_calendar(share_id, legacy_id, recipient)
    assert patchwork.get_shared_calendar(share_id, recipient)["blocks"] == []
    patchwork.decide_profile_request(share_id, legacy_id, patchwork.ProfileRequestDecision(allow=True), owner)
    assert [block["title"] for block in patchwork.get_shared_calendar(share_id, recipient)["blocks"]] == ["Privater Termin"]
    patchwork.revoke_share(share_id, owner)
    with pytest.raises(HTTPException):
        patchwork.list_family_member_names(share_id, recipient)


def test_legacy_profile_requires_new_explicit_calendar_share(patchwork_families):
    family_a, owner, other_parent, recipient = patchwork_families
    old_share = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="read"), owner
    )["id"]
    patchwork.approve_share(old_share, other_parent)
    patchwork.accept_share(old_share, recipient)
    conn = auth_database.get_auth_connection()
    conn.execute("ALTER TABLE patchwork_share_profiles DROP COLUMN allow_legacy")
    conn.execute("ALTER TABLE patchwork_invitation_profiles DROP COLUMN allow_legacy")
    conn.commit()
    conn.close()
    auth_database.init_auth_db()
    auth_database.init_auth_db()
    conn = database.get_db_connection(family_a)
    conn.execute("UPDATE users SET is_active = 0 WHERE id = 101")
    conn.commit()
    conn.close()
    assert patchwork.get_shared_calendar(old_share, recipient)["blocks"] == []
    new_share = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="read"), owner
    )["id"]
    patchwork.approve_share(new_share, other_parent)
    patchwork.accept_share(new_share, recipient)
    assert [block["title"] for block in patchwork.get_shared_calendar(new_share, recipient)["blocks"]] == ["Schule"]
    share = next(item for item in patchwork.list_shares(recipient) if item["id"] == new_share)
    assert share["profile_names"] == ["Kind A"]
    assert patchwork.get_shared_calendar(old_share, recipient)["blocks"] == []


def test_existing_individual_invitation_does_not_grant_reverse_names(patchwork_families):
    _, owner, _, recipient = patchwork_families
    share_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read", individual=True),
        owner,
    )["id"]
    patchwork.accept_share(share_id, recipient)
    with pytest.raises(HTTPException):
        patchwork.list_invited_family(share_id, owner)


def test_mutual_names_migration_keeps_existing_shares_one_way(patchwork_families):
    _, owner, _, recipient = patchwork_families
    share_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read", individual=True),
        owner,
    )["id"]
    conn = auth_database.get_auth_connection()
    conn.execute("ALTER TABLE patchwork_shares DROP COLUMN mutual_names")
    conn.execute("ALTER TABLE patchwork_invitations DROP COLUMN mutual_names")
    conn.execute("ALTER TABLE patchwork_shares DROP COLUMN all_member_names")
    conn.execute("ALTER TABLE patchwork_invitations DROP COLUMN all_member_names")
    conn.commit()
    conn.close()
    auth_database.init_auth_db()
    auth_database.init_auth_db()
    patchwork.accept_share(share_id, recipient)
    with pytest.raises(HTTPException):
        patchwork.list_invited_family(share_id, owner)


def test_mutual_invitation_http_requires_explicit_consent(patchwork_families, monkeypatch):
    _, owner, _, recipient = patchwork_families
    conn = database.get_db_connection(recipient.db_file)
    conn.execute("INSERT INTO users (name, role) VALUES ('Caro', 'adult')")
    conn.commit()
    conn.close()
    share_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read",
                              individual=True, mutual_names=True, all_member_names=True),
        owner,
    )["id"]
    import main
    current = [owner]
    monkeypatch.setattr(main, "load_session", lambda token: (current[0], "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    assert client.get(f"/api/patchwork/shares/{share_id}/invited-family").status_code == 404
    current[0] = recipient
    assert client.post(f"/api/patchwork/shares/{share_id}/accept", json={}).status_code == 422
    assert client.post(f"/api/patchwork/shares/{share_id}/accept", json={"mutual_names": True}).status_code == 422
    assert client.post(f"/api/patchwork/shares/{share_id}/accept",
                       json={"mutual_names": True, "all_member_names": True}).status_code == 200
    current[0] = owner
    assert client.get(f"/api/patchwork/shares/{share_id}/invited-family").json() == {
        "family_name": "Familie B", "members": [{"id": 1, "name": "Caro"}],
    }
    current[0] = recipient
    assert [row["name"] for row in client.get(f"/api/patchwork/shares/{share_id}/family-members").json()] == [
        "Kind A", "Privat"
    ]
    assert client.delete(f"/api/patchwork/shares/{share_id}").status_code == 204
    current[0] = owner
    assert client.get(f"/api/patchwork/shares/{share_id}/invited-family").status_code == 404


@pytest.mark.parametrize("mutual", [False, True])
def test_individual_invitation_activates_after_registration(patchwork_families, monkeypatch, mutual):
    family_a, owner, _, recipient = patchwork_families
    sent = []
    monkeypatch.setattr(patchwork.auth, "_smtp_configured", lambda: True)
    monkeypatch.setattr(patchwork.auth, "_send_email", lambda *args: sent.append(args))
    result = patchwork.create_share(
        patchwork.ShareCreate(email="new@example.invalid", profile_ids=[], permission="read",
                              individual=True, mutual_names=mutual, all_member_names=mutual),
        owner,
    )
    assert result["pending_registration"] is True
    assert "einzelne Familienmitglieder" in sent[0][2]
    assert patchwork.list_invitations(owner)[0]["individual"] is True
    conn = auth_database.get_auth_connection()
    conn.execute(
        """INSERT INTO accounts
           (id, family_id, email, display_name, password_hash, role, email_verified, created_at)
           VALUES (4, 'b', 'new@example.invalid', 'Neu', 'hash', 'adult', 1, '2026')"""
    )
    conn.commit()
    conn.close()
    new_recipient = replace(recipient, id=4, email="new@example.invalid")
    shares = patchwork.list_shares(new_recipient)
    assert len(shares) == 1 and shares[0]["individual"] is True
    assert shares[0].get("mutual_names", False) is mutual
    assert shares[0].get("all_member_names", False) is mutual
    patchwork.accept_share(shares[0]["id"], new_recipient,
                           patchwork.ShareAcceptance(mutual_names=mutual, all_member_names=mutual))
    assert len(patchwork.list_requestable_members(shares[0]["id"], new_recipient)) == 2
    assert patchwork.get_shared_calendar(shares[0]["id"], new_recipient)["blocks"] == []


def test_individual_http_requests_enforce_ownership_and_revocation(patchwork_families, monkeypatch):
    family_a, owner, other_parent, recipient = patchwork_families
    conn = auth_database.get_auth_connection()
    conn.execute("UPDATE accounts SET role = 'teen', profile_id = 102 WHERE id = 1")
    conn.commit()
    conn.close()
    teenager = replace(owner, role="teen", profile_id=102)
    share_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read", individual=True),
        other_parent,
    )["id"]
    import main
    current = [recipient]
    monkeypatch.setattr(main, "load_session", lambda token: (current[0], "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    headers = {"X-CSRF-Token": "test"}

    assert client.post(f"/api/patchwork/shares/{share_id}/accept", headers=headers).status_code == 200
    assert client.post(f"/api/patchwork/shares/{share_id}/members/102/request", headers=headers).status_code == 200
    assert client.get(f"/api/patchwork/shares/{share_id}/calendar").json()["profiles"] == []
    assert client.put(
        f"/api/patchwork/profile-requests/{share_id}/102", headers=headers, json={"allow": True}
    ).status_code == 404
    current[0] = other_parent
    denied = client.put(
        f"/api/patchwork/profile-requests/{share_id}/102", headers=headers, json={"allow": True}
    )
    assert denied.status_code == 404
    current[0] = teenager
    assert client.get("/api/patchwork/profile-requests").json()[0]["profile_id"] == 102
    assert client.put(
        f"/api/patchwork/profile-requests/{share_id}/102", headers=headers, json={"allow": True}
    ).status_code == 200
    current[0] = recipient
    assert [profile["id"] for profile in client.get(f"/api/patchwork/shares/{share_id}/calendar").json()["profiles"]] == [102]
    current[0] = teenager
    assert client.put(
        f"/api/patchwork/profile-requests/{share_id}/102", headers=headers, json={"allow": False}
    ).status_code == 200
    current[0] = recipient
    assert client.get(f"/api/patchwork/shares/{share_id}/calendar").json()["profiles"] == []
    client.close()


def test_revocation_between_initial_check_and_lock_denies_calendar(patchwork_families, monkeypatch):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        share_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="read"), owner
        )["id"]
    patchwork.approve_share(share_id, other_parent)
    patchwork.accept_share(share_id, recipient)

    checked = Event()
    resume = Event()
    original_authorized_share = patchwork.authorized_share
    calls = 0

    def pause_after_first_check(*args, **kwargs):
        nonlocal calls
        share = original_authorized_share(*args, **kwargs)
        calls += 1
        if calls == 1:
            checked.set()
            if not resume.wait(5):
                raise TimeoutError("calendar request was not resumed")
        return share

    monkeypatch.setattr(patchwork, "authorized_share", pause_after_first_check)
    with ThreadPoolExecutor(max_workers=1) as executor:
        request = executor.submit(patchwork.get_shared_calendar, share_id, recipient)
        try:
            assert checked.wait(5)
            patchwork.revoke_share(share_id, owner)
        finally:
            resume.set()
        with pytest.raises(HTTPException) as error:
            request.result(timeout=5)
    assert error.value.status_code == 404


def test_concurrent_http_calendar_reads(patchwork_families, monkeypatch):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        share_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="read"), owner
        )["id"]
    patchwork.approve_share(share_id, other_parent)
    patchwork.accept_share(share_id, recipient)

    import main
    monkeypatch.setattr(main, "load_session", lambda token: (recipient, "csrf"))

    def read_calendars():
        client = TestClient(main.app, cookies={"kalendar_session": "test"})
        try:
            return [client.get(f"/api/patchwork/shares/{share_id}/calendar") for _ in range(3)]
        finally:
            client.close()

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _: read_calendars(), range(4)))
    for batch in results:
        for response in batch:
            assert response.status_code == 200
            assert [profile["id"] for profile in response.json()["profiles"]] == [101]


def test_write_grant_cannot_modify_unshared_profiles_or_locked_blocks(patchwork_families):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        share_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="write"), owner
        )["id"]
    patchwork.approve_share(share_id, other_parent)
    patchwork.accept_share(share_id, recipient)
    category = patchwork.get_shared_calendar(share_id, recipient)["categories"][0]["value"]
    payload = patchwork.SharedBlock(profile_id=101, title="Treffen", day_of_week="Montag",
                                    start_time="10:00", end_time="11:00", type=category)
    block_id = patchwork.create_shared_block(share_id, payload, recipient)["id"]
    payload.title = "Anderes Treffen"
    patchwork.update_shared_block(share_id, block_id, payload, recipient)
    assert any(block["title"] == "Anderes Treffen" for block in patchwork.get_shared_calendar(share_id, recipient)["blocks"])
    with pytest.raises(HTTPException):
        patchwork.create_shared_block(share_id, payload.model_copy(update={"profile_id": 102}), recipient)
    patchwork.delete_shared_block(share_id, block_id, recipient)
    with pytest.raises(HTTPException):
        patchwork.update_shared_block(share_id, block_id, payload, recipient)
    conn = database.get_db_connection(family_a)
    conn.execute(
        """INSERT INTO time_blocks (user_id, title, day_of_week, start_time, end_time, type, is_locked)
           VALUES (101, 'Fixiert', 'Montag', '12:00', '13:00', ?, 1)""",
        (category,),
    )
    locked_id = conn.execute("SELECT id FROM time_blocks WHERE title = 'Fixiert'").fetchone()[0]
    conn.execute(
        """INSERT INTO time_blocks (user_id, title, day_of_week, start_time, end_time, type, is_visible)
           VALUES (101, 'Versteckt', 'Montag', '12:00', '13:00', ?, 0)""",
        (category,),
    )
    hidden_id = conn.execute("SELECT id FROM time_blocks WHERE title = 'Versteckt'").fetchone()[0]
    conn.commit()
    conn.close()
    with pytest.raises(HTTPException):
        patchwork.update_shared_block(share_id, locked_id, payload, recipient)
    with pytest.raises(HTTPException):
        patchwork.delete_shared_block(share_id, locked_id, recipient)
    with pytest.raises(HTTPException):
        patchwork.update_shared_block(share_id, hidden_id, payload, recipient)
    with pytest.raises(HTTPException):
        patchwork.delete_shared_block(share_id, hidden_id, recipient)


def test_new_source_adult_requires_consent_before_shared_calendar_can_be_read(patchwork_families):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        share_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="read"), owner
        )["id"]
    patchwork.approve_share(share_id, other_parent)
    patchwork.accept_share(share_id, recipient)
    assert patchwork.get_shared_calendar(share_id, recipient)["profiles"]
    conn = auth_database.get_auth_connection()
    conn.execute(
        """INSERT INTO accounts
           (id, family_id, email, display_name, password_hash, role, email_verified, created_at)
           VALUES (4, 'a', 'four@example.invalid', 'Person', 'hash', 'adult', 1, '2026')"""
    )
    conn.commit()
    conn.close()
    with pytest.raises(HTTPException):
        patchwork.get_shared_calendar(share_id, recipient)
    new_adult = AccountContext(4, "a", "four@example.invalid", "Person", "adult",
                               None, False, family_a)
    patchwork.approve_share(share_id, new_adult)
    assert patchwork.get_shared_calendar(share_id, recipient)["profiles"]


def test_other_accounts_cannot_accept_or_read_an_invitation(patchwork_families):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        share_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="read"), owner
        )["id"]
    with pytest.raises(HTTPException):
        patchwork.accept_share(share_id, other_parent)
    with pytest.raises(HTTPException):
        patchwork.get_shared_calendar(share_id, other_parent)
    patchwork.approve_share(share_id, other_parent)
    patchwork.accept_share(share_id, recipient)
    with pytest.raises(HTTPException):
        patchwork.get_shared_calendar(share_id, other_parent)


def test_http_share_requires_approval_and_never_uses_recipient_database(patchwork_families, monkeypatch):
    family_a, owner, other_parent, recipient = patchwork_families
    import main
    active = [owner]
    monkeypatch.setattr(main, "load_session", lambda token: (active[0], "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    headers = {"X-CSRF-Token": "test"}
    response = client.post(
        "/api/patchwork/shares", headers=headers,
        json={"email": "three@example.invalid", "profile_ids": [101], "permission": "read"},
    )
    assert response.status_code == 201
    share_id = response.json()["id"]
    active[0] = recipient
    invitation = client.get("/api/patchwork/shares").json()[0]
    assert invitation["profile_names"] == []
    assert client.post(f"/api/patchwork/shares/{share_id}/accept", headers=headers).status_code == 404
    assert client.get(f"/api/patchwork/shares/{share_id}/calendar").status_code == 404
    active[0] = other_parent
    assert client.post(f"/api/patchwork/shares/{share_id}/approve", headers=headers).status_code == 200
    active[0] = recipient
    assert client.get("/api/patchwork/shares").json()[0]["profile_names"] == ["Kind A"]
    assert client.get("/api/patchwork/shares").json()[0]["active_profile_ids"] == [101]
    assert client.post(f"/api/patchwork/shares/{share_id}/accept", headers=headers).status_code == 200
    assert client.get(f"/api/patchwork/shares/{share_id}/calendar").json()["profiles"][0]["id"] == 101
    auth_conn = auth_database.get_auth_connection()
    auth_conn.execute("UPDATE patchwork_share_profiles SET allow_legacy = 0 WHERE share_id = ?", (share_id,))
    auth_conn.commit()
    auth_conn.close()
    conn = database.get_db_connection(family_a)
    conn.execute("UPDATE users SET is_active = 0 WHERE id = 101")
    conn.commit()
    assert client.get("/api/patchwork/shares").json()[0]["active_profile_ids"] == []
    assert client.get(f"/api/patchwork/shares/{share_id}/calendar").json()["profiles"] == []
    conn.execute("UPDATE users SET is_active = 1 WHERE id = 101")
    conn.commit()
    conn.close()
    assert client.put(f"/api/patchwork/shares/{share_id}/visibility", headers=headers,
                      json={"visible": False}).status_code == 200
    assert client.get("/api/patchwork/shares").json()[0]["visible"] is False
    assert client.get(f"/api/patchwork/shares/{share_id}/calendar").status_code == 200
    active[0] = owner
    assert client.put(f"/api/patchwork/shares/{share_id}/visibility", headers=headers,
                      json={"visible": True}).status_code == 404
    active[0] = recipient
    assert client.delete(f"/api/patchwork/shares/{share_id}", headers=headers).status_code == 204
    assert client.get(f"/api/patchwork/shares/{share_id}/calendar").status_code == 404


def test_unavailable_family_does_not_hide_other_shares(patchwork_families):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        broken_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="read"), owner
        )["id"]
    patchwork.approve_share(broken_id, other_parent)
    patchwork.accept_share(broken_id, recipient)

    family_c = auth_database.get_family_db_path("c" * 32)
    database.init_db(family_c)
    conn = database.get_db_connection(family_c)
    conn.execute("INSERT INTO users (id, name, role) VALUES (201, 'Kind C', 'child_10')")
    conn.commit()
    conn.close()
    conn = auth_database.get_auth_connection()
    conn.execute("INSERT INTO families (id, name, db_key, created_at) VALUES ('c', 'Familie C', ?, '2026')", ("c" * 32,))
    conn.execute(
        """INSERT INTO accounts (id, family_id, email, display_name, password_hash, role, email_verified, created_at)
           VALUES (4, 'c', 'four@example.invalid', 'Person', 'hash', 'adult', 1, '2026')"""
    )
    conn.commit()
    conn.close()
    source = AccountContext(4, "c", "four@example.invalid", "Person", "adult", None, False, family_c)
    with database.use_database_file(family_c):
        working_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[201], permission="read"), source
        )["id"]
    patchwork.accept_share(working_id, recipient)
    family_a.rename(family_a.with_suffix(".offline"))

    shares = {share["id"]: share for share in patchwork.list_shares(recipient)}
    assert shares[broken_id]["profile_names_available"] is False
    assert shares[working_id]["profile_names"] == ["Kind C"]
    assert shares[working_id]["profile_names_available"] is True
    assert patchwork.get_shared_calendar(working_id, recipient)["profiles"][0]["id"] == 201
    with pytest.raises(HTTPException) as error:
        patchwork.get_shared_calendar(broken_id, recipient)
    assert error.value.status_code == 503


def test_share_list_reads_each_source_family_once_per_request(patchwork_families, monkeypatch):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        first = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="read"), owner
        )["id"]
        second = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[102], permission="read"), owner
        )["id"]
    for share_id in (first, second):
        patchwork.approve_share(share_id, other_parent)
        patchwork.accept_share(share_id, recipient)

    original = database.get_db_connection
    calls = []

    def counted(path=None):
        calls.append(path)
        return original(path)

    monkeypatch.setattr(database, "get_db_connection", counted)
    shares = {share["id"]: share for share in patchwork.list_shares(recipient)}
    assert len(calls) == 1
    assert shares[first]["profile_names"] == ["Kind A"]
    assert shares[second]["profile_names"] == ["Privat"]

    auth_conn = auth_database.get_auth_connection()
    auth_conn.execute("UPDATE patchwork_share_profiles SET allow_legacy = 0 WHERE share_id = ?", (second,))
    auth_conn.commit()
    auth_conn.close()
    conn = original(family_a)
    conn.execute("UPDATE users SET is_active = 0 WHERE id = 102")
    conn.commit()
    conn.close()
    shares = {share["id"]: share for share in patchwork.list_shares(recipient)}
    assert len(calls) == 2
    assert shares[first]["active_profile_ids"] == [101]
    assert shares[second]["active_profile_ids"] == []


def test_share_list_retries_after_a_transient_family_read_failure(patchwork_families, monkeypatch):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        share_ids = [
            patchwork.create_share(
                patchwork.ShareCreate(email="three@example.invalid", profile_ids=[profile_id], permission="read"),
                owner,
            )["id"]
            for profile_id in (101, 102)
        ]
    for share_id in share_ids:
        patchwork.approve_share(share_id, other_parent)
        patchwork.accept_share(share_id, recipient)

    original = database.get_db_connection
    calls = 0

    def fail_once(path=None):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("simulated temporary failure")
        return original(path)

    monkeypatch.setattr(database, "get_db_connection", fail_once)
    shares = patchwork.list_shares(recipient)
    assert calls == 2
    assert sorted(share["profile_names_available"] for share in shares) == [False, True]


def test_unshared_categories_and_blocks_are_not_disclosed_or_writable(patchwork_families):
    family_a, owner, other_parent, recipient = patchwork_families
    conn = database.get_db_connection(family_a)
    conn.execute(
        "INSERT INTO categories (value, label, color, default_short) VALUES ('private', 'Privat', '#123456', 'Privat')"
    )
    conn.execute(
        """INSERT INTO time_blocks (user_id, title, day_of_week, start_time, end_time, type)
           VALUES (102, 'Privater Termin', 'Montag', '10:00', '11:00', 'private')"""
    )
    private_id = conn.execute("SELECT id FROM time_blocks WHERE user_id = 102").fetchone()[0]
    conn.commit()
    conn.close()
    with database.use_database_file(family_a):
        share_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="write"), owner
        )["id"]
    patchwork.approve_share(share_id, other_parent)
    patchwork.accept_share(share_id, recipient)
    calendar = patchwork.get_shared_calendar(share_id, recipient)
    assert [category["value"] for category in calendar["categories"]] == ["school"]
    payload = patchwork.SharedBlock(profile_id=101, title="Termin", day_of_week="Montag",
                                    start_time="10:00", end_time="11:00", type="private")
    with pytest.raises(HTTPException) as error:
        patchwork.create_shared_block(share_id, payload, recipient)
    assert error.value.status_code == 422
    with pytest.raises(HTTPException):
        patchwork.delete_shared_block(share_id, private_id, recipient)


def test_restoring_family_database_revokes_outgoing_shares(patchwork_families, tmp_path, monkeypatch):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        share_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="read"), owner
        )["id"]
    patchwork.approve_share(share_id, other_parent)
    patchwork.accept_share(share_id, recipient)
    monkeypatch.setattr(patchwork.auth, "_smtp_configured", lambda: True)
    monkeypatch.setattr(patchwork.auth, "_send_email", lambda *args: None)
    patchwork.create_share(
        patchwork.ShareCreate(email="future@example.invalid", profile_ids=[101], permission="read"), owner
    )
    staged = tmp_path / "restored.sqlite3"
    database.init_db(staged)
    backup_service._replace_database_and_profile_links(family_a, staged, ("a", []))
    with pytest.raises(HTTPException):
        patchwork.get_shared_calendar(share_id, recipient)
    assert patchwork.list_invitations(owner) == []


def test_restoring_recipient_revokes_mutual_names_but_not_legacy_incoming_share(patchwork_families, tmp_path):
    _, owner, _, recipient = patchwork_families
    mutual_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read",
                              individual=True, mutual_names=True),
        owner,
    )["id"]
    legacy_id = patchwork.create_share(
        patchwork.ShareCreate(email="three@example.invalid", profile_ids=[], permission="read", individual=True),
        owner,
    )["id"]
    patchwork.accept_share(mutual_id, recipient, patchwork.ShareAcceptance(mutual_names=True))
    patchwork.accept_share(legacy_id, recipient)
    staged = tmp_path / "restored-recipient.sqlite3"
    database.init_db(staged)
    backup_service._replace_database_and_profile_links(recipient.db_file, staged, ("b", []))
    with pytest.raises(HTTPException):
        patchwork.list_invited_family(mutual_id, owner)
    assert [member["name"] for member in patchwork.list_requestable_members(legacy_id, recipient)] == [
        "Kind A", "Privat"
    ]


@pytest.mark.parametrize("change", ["is_active = 0", "email_verified = 0", "role = 'child'"])
def test_recipient_account_changes_end_shared_access(patchwork_families, change):
    family_a, owner, other_parent, recipient = patchwork_families
    with database.use_database_file(family_a):
        share_id = patchwork.create_share(
            patchwork.ShareCreate(email="three@example.invalid", profile_ids=[101], permission="write"), owner
        )["id"]
    patchwork.approve_share(share_id, other_parent)
    patchwork.accept_share(share_id, recipient)
    conn = auth_database.get_auth_connection()
    conn.execute(f"UPDATE accounts SET {change} WHERE id = 3")
    conn.commit()
    conn.close()
    with pytest.raises(HTTPException):
        patchwork.get_shared_calendar(share_id, recipient)


def test_invited_adult_registers_with_own_database_and_approves_share(patchwork_families, monkeypatch):
    family_a, owner, other_parent, _ = patchwork_families
    import main
    sent = []
    monkeypatch.setattr(patchwork.auth, "_smtp_configured", lambda: True)
    monkeypatch.setattr(patchwork.auth, "_send_email", lambda recipient, subject, body: sent.append((recipient, body)))
    monkeypatch.setenv("KALENDAR_COOKIE_SECURE", "false")
    result = patchwork.create_share(
        patchwork.ShareCreate(email="new@example.invalid", profile_ids=[101], permission="read"), owner
    )
    assert result["pending_registration"] is True
    assert "flow=register" in sent[-1][1]
    assert patchwork.list_invitations(owner)[0]["profile_ids"] == [101]
    with TestClient(main.app) as client:
        registration = client.post("/api/auth/register", json={
            "family_name": "Neue Familie", "display_name": "Neue Person",
            "email": "new@example.invalid", "password": "A-strong-password-123",
        })
        assert registration.status_code == 202
        token = re.search(r"token=([A-Za-z0-9_-]+)", sent[-1][1]).group(1)
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
        login = client.post("/api/auth/login", json={"email": "new@example.invalid", "password": "A-strong-password-123"})
        assert login.status_code == 200
        assert login.json()["family_id"] != owner.family_id
        shares = client.get("/api/patchwork/shares").json()
        assert len(shares) == 1
        assert not shares[0]["approved"]
        assert shares[0]["profile_names"] == []
        share_id = shares[0]["id"]
        assert patchwork.list_invitations(owner) == []
        patchwork.approve_share(share_id, other_parent)
        assert client.get("/api/patchwork/shares").json()[0]["profile_names"] == ["Kind A"]
        csrf = client.cookies.get("kalendar_csrf")
        assert client.post(f"/api/patchwork/shares/{share_id}/accept", headers={"X-CSRF-Token": csrf}).status_code == 200
        assert client.get(f"/api/patchwork/shares/{share_id}/calendar").json()["profiles"][0]["name"] == "Kind A"
        assert client.get("/api/users").json()[0]["name"] == "Neue Person"
        conn = auth_database.get_auth_connection()
        conn.execute("DELETE FROM patchwork_shares WHERE id = ?", (share_id,))
        conn.commit()
        conn.close()
        assert client.get("/api/patchwork/shares").json() == []
    conn = auth_database.get_auth_connection()
    family = conn.execute("SELECT db_key FROM families WHERE id = ?", (login.json()["family_id"],)).fetchone()
    conn.close()
    assert auth_database.get_family_db_path(family["db_key"]) != family_a


def test_revoking_pending_invitation_prevents_activation(patchwork_families, monkeypatch):
    _, owner, _, recipient = patchwork_families
    monkeypatch.setattr(patchwork.auth, "_smtp_configured", lambda: True)
    monkeypatch.setattr(patchwork.auth, "_send_email", lambda *args: None)
    invitation = patchwork.create_share(
        patchwork.ShareCreate(email="future@example.invalid", profile_ids=[101], permission="read"), owner
    )
    patchwork.revoke_invitation(invitation["id"], owner)
    conn = auth_database.get_auth_connection()
    conn.execute("UPDATE accounts SET email = 'future@example.invalid' WHERE id = ?", (recipient.id,))
    conn.commit()
    conn.close()
    assert patchwork.list_shares(recipient) == []


def test_failed_invitation_email_does_not_leave_an_active_invitation(patchwork_families, monkeypatch):
    _, owner, _, recipient = patchwork_families
    monkeypatch.setattr(patchwork.auth, "_smtp_configured", lambda: True)
    def fail_send(*args):
        raise HTTPException(status_code=503, detail="E-Mail konnte nicht versendet werden.")
    monkeypatch.setattr(patchwork.auth, "_send_email", fail_send)
    with pytest.raises(HTTPException):
        patchwork.create_share(
            patchwork.ShareCreate(email="future@example.invalid", profile_ids=[101], permission="read"), owner
        )
    assert patchwork.list_invitations(owner) == []
    conn = auth_database.get_auth_connection()
    conn.execute("UPDATE accounts SET email = 'future@example.invalid' WHERE id = ?", (recipient.id,))
    conn.commit()
    conn.close()
    assert patchwork.list_shares(recipient) == []


@pytest.mark.parametrize(("profile_role", "account_role"), [("adult", "adult"), ("patchwork_guest", "guest")])
def test_legacy_external_invitation_cannot_create_account_in_source_family(
    patchwork_families, monkeypatch, profile_role, account_role
):
    family_a, owner, _, _ = patchwork_families
    conn = database.get_db_connection(family_a)
    conn.execute("INSERT INTO users (id, name, role) VALUES (103, 'Person', ?)", (profile_role,))
    conn.commit()
    conn.close()
    monkeypatch.setattr(patchwork.auth, "_smtp_configured", lambda: True)
    request = Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": ("test", 123)})
    with pytest.raises(HTTPException) as error:
        patchwork.auth.invite_account(
            patchwork.auth.InvitePayload(email="new@example.invalid", profile_id=103), request, owner
        )
    assert error.value.status_code == 409
    token = "existing-invitation-token-123456"
    conn = auth_database.get_auth_connection()
    conn.execute(
        """INSERT INTO invitations (invitation_id, token_hash, family_id, email, role, profile_id,
                                    created_by, created_at, expires_at)
           VALUES ('old', ?, 'a', 'new@example.invalid', ?, 103, 1, '2026', '9999')""",
        (patchwork.auth.hash_token(token), account_role),
    )
    conn.commit()
    conn.close()
    with pytest.raises(HTTPException) as error:
        patchwork.auth.accept_invitation(
            patchwork.auth.AcceptInvitationPayload(token=token, display_name="Person", password="long-password-123")
        )
    assert error.value.status_code == 409
