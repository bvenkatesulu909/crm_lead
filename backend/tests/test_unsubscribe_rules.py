"""Pure rules of unsubscribe links and the suppression list (ADR 0043, MK1). No database."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.modules.communications import unsubscribe_rules as rules

KEY = "k" * 40
TENANT = uuid.UUID(int=1)
CONTACT = uuid.UUID(int=2)
LEAD = uuid.UUID(int=3)
NOW = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)


def token(**changes: object) -> str:
    values: dict[str, object] = {"tenant_id": TENANT, "contact_id": CONTACT, "now": NOW}
    values.update(changes)
    return rules.make_token(KEY, **values)  # type: ignore[arg-type]


def verify(text: str, key: str = KEY, days: int = 730, now: datetime = NOW):
    return rules.verify_token(key, text, max_age_days=days, now=now)


def test_a_contact_link_round_trips() -> None:
    link = verify(token())
    assert (link.tenant_id, link.contact_id, link.lead_id, link.channel) == (
        TENANT,
        CONTACT,
        None,
        "email",
    )
    assert link.issued_at == NOW


def test_a_lead_link_round_trips() -> None:
    link = verify(token(contact_id=None, lead_id=LEAD))
    assert (link.contact_id, link.lead_id) == (None, LEAD)


def test_a_link_is_for_exactly_one_person() -> None:
    with pytest.raises(ValueError):
        token(contact_id=CONTACT, lead_id=LEAD)
    with pytest.raises(ValueError):
        token(contact_id=None, lead_id=None)


def test_another_key_is_refused() -> None:
    with pytest.raises(rules.InvalidLinkError):
        verify(token(), key="x" * 40)


def test_an_edited_body_is_refused() -> None:
    body, signature = token().split(".")
    other = rules.make_token(KEY, tenant_id=uuid.UUID(int=9), contact_id=CONTACT, now=NOW)
    forged = other.split(".")[0] + "." + signature  # someone else's body, this signature
    assert forged.split(".")[0] != body
    with pytest.raises(rules.InvalidLinkError):
        verify(forged)


def test_a_damaged_signature_is_refused() -> None:
    body, signature = token().split(".")
    flipped = ("A" if signature[0] != "A" else "B") + signature[1:]
    with pytest.raises(rules.InvalidLinkError):
        verify(f"{body}.{flipped}")


@pytest.mark.parametrize("text", ["", "abc", "a.b.c", ".", "x" * 700, "....", "!!!.???"])
def test_rubbish_is_refused(text: str) -> None:
    with pytest.raises(rules.InvalidLinkError):
        verify(text)


def test_an_old_link_is_refused_and_the_age_limit_is_inclusive() -> None:
    issued = NOW - timedelta(days=730)
    verify(token(now=issued), now=NOW)  # exactly at the limit: still valid
    with pytest.raises(rules.InvalidLinkError):
        verify(token(now=issued - timedelta(seconds=1)), now=NOW)


def test_a_link_from_the_future_is_refused() -> None:
    with pytest.raises(rules.InvalidLinkError):
        verify(token(now=NOW + timedelta(hours=1)))


def test_a_small_clock_difference_is_tolerated() -> None:
    verify(token(now=NOW + timedelta(minutes=2)))


def test_a_correctly_signed_body_with_wrong_content_is_refused() -> None:
    # Signed by the real key, but a body no CRM code would make: both a contact and a lead.
    body = rules._b64(
        b'{"c":"%s","ch":"email","iat":%d,"l":"%s","t":"%s","v":"1"}'
        % (str(CONTACT).encode(), int(NOW.timestamp()), str(LEAD).encode(), str(TENANT).encode())
    )
    with pytest.raises(rules.InvalidLinkError):
        verify(f"{body}.{rules._sign(KEY, body)}")


def test_an_unknown_version_is_refused() -> None:
    body = rules._b64(
        b'{"c":"%s","ch":"email","iat":%d,"l":null,"t":"%s","v":"2"}'
        % (str(CONTACT).encode(), int(NOW.timestamp()), str(TENANT).encode())
    )
    with pytest.raises(rules.InvalidLinkError):
        verify(f"{body}.{rules._sign(KEY, body)}")


def test_the_same_inputs_make_the_same_link() -> None:
    assert token() == token()


# --- addresses ----------------------------------------------------------------------------------


def test_addresses_are_compared_in_one_spelling() -> None:
    assert rules.address_hash(" Ada@Example.TEST ") == rules.address_hash("ada@example.test")
    assert len(rules.address_hash("ada@example.test")) == 64


@pytest.mark.parametrize("text", ["", "no-at-sign", "a b@c.d", "@x.y", "a@", "a@b@c"])
def test_not_an_address_has_no_hash(text: str) -> None:
    assert rules.normalise_address(text) == ""
    with pytest.raises(ValueError):
        rules.address_hash(text)


def test_the_reasons_are_the_four_the_database_allows() -> None:
    assert rules.SUPPRESSION_REASONS == ("unsubscribed", "bounced", "complained", "manual")
