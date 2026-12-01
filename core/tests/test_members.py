"""
Member endpoints: add by email, list, change role, remove.
Covers who may do what (owner / admin / member), 400 / 403 / 404 / 409.
"""

import pytest
from rest_framework.test import APIClient

from core.modules.organisations.models import Member
from core.modules.organisations.serializers import MemberSerializer
from core.tests.factories import MemberFactory, UserFactory

pytestmark = pytest.mark.django_db

R = Member.Role


def members_url(org):
    return f"/api/v1/organisations/{org.id}/members/"


def member_url(member):
    return f"{members_url(member.organisation)}{member.id}/"


def role_url(member):
    return f"{member_url(member)}role/"


def client_for(member):
    client = APIClient()
    client.force_authenticate(user=member.user)
    return client


# ---------- add by email ----------


@pytest.mark.parametrize("actor_role", [R.OWNER, R.ADMIN])
def test_owner_or_admin_adds_member_by_email(actor_role):
    actor = MemberFactory(role=actor_role)
    new_user = UserFactory(email="new@example.com")

    response = client_for(actor).post(
        members_url(actor.organisation), {"email": "new@example.com"}, format="json"
    )

    assert response.status_code == 201
    member = Member.objects.get(pk=response.data["id"])
    assert member.user == new_user
    assert member.organisation == actor.organisation
    assert member.role == R.MEMBER
    assert "email" not in response.data  # write_only


def test_add_is_case_insensitive_and_ignores_read_only_fields(owner):
    new_user = UserFactory(email="new@example.com")
    other_user = UserFactory()

    response = client_for(owner).post(
        members_url(owner.organisation),
        {"email": " NEW@Example.com ", "role": "owner", "user": other_user.id, "organisation": 9},
        format="json",
    )

    assert response.status_code == 201
    member = Member.objects.get(pk=response.data["id"])
    assert member.user == new_user
    assert member.role == R.MEMBER
    assert member.organisation == owner.organisation


@pytest.mark.parametrize(
    "body",
    [{}, {"email": "not-an-email"}, {"email": "nobody@example.com"}, {"email": 123}],
    ids=["missing", "bad-format", "unknown-user", "number"],
)
def test_add_with_bad_email_returns_400(owner, body):
    response = client_for(owner).post(members_url(owner.organisation), body, format="json")

    assert response.status_code == 400
    assert "email" in response.data["errors"]


def test_add_existing_member_returns_400(owner):
    existing = MemberFactory(organisation=owner.organisation)

    response = client_for(owner).post(
        members_url(owner.organisation), {"email": existing.user.email}, format="json"
    )

    assert response.status_code == 400
    assert Member.objects.filter(organisation=owner.organisation, user=existing.user).count() == 1


def test_add_existing_member_in_a_race_returns_409(owner, monkeypatch):
    existing = MemberFactory(organisation=owner.organisation)
    # pretend the other request added this user after our validation ran
    monkeypatch.setattr(MemberSerializer, "validate_email", lambda self, value: existing.user)

    response = client_for(owner).post(
        members_url(owner.organisation), {"email": existing.user.email}, format="json"
    )

    assert response.status_code == 409


def test_plain_member_cannot_add(owner):
    member = MemberFactory(organisation=owner.organisation, role=R.MEMBER)
    UserFactory(email="new@example.com")

    response = client_for(member).post(
        members_url(owner.organisation), {"email": "new@example.com"}, format="json"
    )

    assert response.status_code == 403


def test_add_to_other_org_returns_404(owner):
    other = MemberFactory(role=R.OWNER)  # different org
    UserFactory(email="new@example.com")

    response = client_for(owner).post(
        members_url(other.organisation), {"email": "new@example.com"}, format="json"
    )

    assert response.status_code == 404


def test_anonymous_cannot_add(api_client, owner):
    response = api_client.post(
        members_url(owner.organisation), {"email": "x@example.com"}, format="json"
    )

    assert response.status_code in (401, 403)


# ---------- list ----------


def test_list_members_of_my_org_only(owner):
    MemberFactory(organisation=owner.organisation, role=R.ADMIN)
    MemberFactory()  # another org

    response = client_for(owner).get(members_url(owner.organisation))

    assert response.status_code == 200
    assert set(response.data) == {"next", "previous", "results"}  # paginated
    assert len(response.data["results"]) == 2
    assert {m["organisation"] for m in response.data["results"]} == {owner.organisation.id}


def test_plain_member_can_list(owner):
    member = MemberFactory(organisation=owner.organisation)

    response = client_for(member).get(members_url(owner.organisation))

    assert response.status_code == 200
    assert len(response.data["results"]) == 2


def test_list_other_org_is_empty(owner):
    other = MemberFactory()

    response = client_for(owner).get(members_url(other.organisation))

    assert response.status_code == 200
    assert response.data["results"] == []


def test_list_is_paginated(owner):
    MemberFactory.create_batch(25, organisation=owner.organisation)

    response = client_for(owner).get(members_url(owner.organisation))

    assert len(response.data["results"]) == 20
    assert response.data["next"] is not None


# ---------- change role ----------


@pytest.mark.parametrize(
    "actor_role, target_role, new_role, expected",
    [
        (R.OWNER, R.MEMBER, R.ADMIN, 200),
        (R.OWNER, R.ADMIN, R.OWNER, 200),
        (R.OWNER, R.OWNER, R.MEMBER, 200),  # actor stays owner, so one owner is left
        (R.ADMIN, R.MEMBER, R.ADMIN, 200),
        (R.ADMIN, R.MEMBER, R.MEMBER, 200),
        (R.ADMIN, R.MEMBER, R.OWNER, 403),  # admins can't grant owner
        (R.ADMIN, R.ADMIN, R.MEMBER, 403),  # admins change members only
        (R.ADMIN, R.OWNER, R.MEMBER, 403),
        (R.MEMBER, R.MEMBER, R.ADMIN, 403),
    ],
)
def test_change_role_rules(actor_role, target_role, new_role, expected):
    actor = MemberFactory(role=actor_role)
    target = MemberFactory(organisation=actor.organisation, role=target_role)

    response = client_for(actor).patch(role_url(target), {"role": new_role}, format="json")

    assert response.status_code == expected
    target.refresh_from_db()
    assert target.role == (new_role if expected == 200 else target_role)


def test_cannot_change_own_role(owner):
    response = client_for(owner).patch(role_url(owner), {"role": R.MEMBER}, format="json")

    assert response.status_code == 403
    owner.refresh_from_db()
    assert owner.role == R.OWNER


@pytest.mark.parametrize("body", [{}, {"role": "superadmin"}], ids=["missing", "unknown"])
def test_change_role_with_bad_role_returns_400(owner, body):
    target = MemberFactory(organisation=owner.organisation)

    response = client_for(owner).patch(role_url(target), body, format="json")

    assert response.status_code == 400
    assert "role" in response.data["errors"]


def test_change_role_in_other_org_returns_404(owner):
    other = MemberFactory()

    response = client_for(owner).patch(role_url(other), {"role": R.ADMIN}, format="json")

    assert response.status_code == 404


# ---------- remove ----------


@pytest.mark.parametrize(
    "actor_role, target_role, expected",
    [
        (R.OWNER, R.MEMBER, 204),
        (R.OWNER, R.ADMIN, 204),
        (R.OWNER, R.OWNER, 204),  # actor stays owner
        (R.ADMIN, R.MEMBER, 204),
        (R.ADMIN, R.ADMIN, 403),
        (R.ADMIN, R.OWNER, 403),  # admins can't remove owners
        (R.MEMBER, R.MEMBER, 403),
    ],
)
def test_remove_rules(actor_role, target_role, expected):
    actor = MemberFactory(role=actor_role)
    target = MemberFactory(organisation=actor.organisation, role=target_role)

    response = client_for(actor).delete(member_url(target))

    assert response.status_code == expected
    assert Member.objects.filter(pk=target.pk).exists() == (expected != 204)


def test_cannot_remove_yourself(owner):
    response = client_for(owner).delete(member_url(owner))

    assert response.status_code == 403
    assert Member.objects.filter(pk=owner.pk).exists()


def test_remove_in_other_org_returns_404(owner):
    other = MemberFactory()

    response = client_for(owner).delete(member_url(other))

    assert response.status_code == 404
    assert Member.objects.filter(pk=other.pk).exists()
