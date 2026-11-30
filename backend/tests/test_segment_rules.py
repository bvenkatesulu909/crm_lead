"""Pure rules of audience segments (Marketing Sprint 2): which conditions are accepted, how they are
stored and how they read in plain words. No database."""

import uuid
from typing import Any

import pytest

from app.modules.marketing import segment_rules
from app.modules.marketing.segment_rules import Conditions, InvalidSegmentError, parse_conditions

OWNER = uuid.UUID("11111111-1111-4111-8111-111111111111")


def test_empty_conditions_are_allowed_and_store_as_an_empty_object() -> None:
    assert parse_conditions(None) == Conditions()
    assert parse_conditions({}).as_json() == {}


def test_every_condition_round_trips() -> None:
    raw = {
        "preferred_languages": ["te", "hi", "hi"],
        "owner_id": str(OWNER),
        "primary_only": True,
        "has_account": False,
    }
    parsed = parse_conditions(raw)
    # Languages are de-duplicated and sorted so two equal segments store the same document.
    assert parsed.preferred_languages == ("hi", "te")
    assert parsed.owner_id == OWNER and parsed.primary_only is True and parsed.has_account is False
    assert parse_conditions(parsed.as_json()) == parsed


def test_only_what_is_set_is_stored() -> None:
    assert parse_conditions({"primary_only": False, "has_account": None}).as_json() == {}
    assert parse_conditions({"has_account": False}).as_json() == {"has_account": False}


@pytest.mark.parametrize(
    "raw",
    [
        {"email_consent": "unknown"},  # consent is not a condition: it is a fixed rule
        {"tenant_id": str(OWNER)},
        {"q": "anything"},
        {"preferred_languages": ["english"]},
        {"preferred_languages": ["EN"]},
        {"preferred_languages": [1]},
        {"preferred_languages": ["en", "hi", "te", "ta", "kn", "ml"]},
        {"owner_id": "not-an-id"},
        {"primary_only": "yes"},
        {"has_account": 1},
    ],
)
def test_bad_conditions_are_refused(raw: dict[str, Any]) -> None:
    with pytest.raises(InvalidSegmentError):
        parse_conditions(raw)


def test_the_description_always_states_the_consent_rule() -> None:
    lines = segment_rules.describe(Conditions())
    assert lines == ["Has an e-mail address and has agreed to receive e-mail"]


def test_the_description_names_each_condition_without_the_owner_id() -> None:
    lines = segment_rules.describe(
        Conditions(
            preferred_languages=("hi", "te"), owner_id=OWNER, primary_only=True, has_account=True
        )
    )
    assert lines[1:] == [
        "Prefers: hi, te",
        "Owned by one chosen person",
        "Primary contacts only",
        "Works at a customer account",
    ]
    assert str(OWNER) not in " ".join(lines)
    assert segment_rules.describe(Conditions(has_account=False))[-1] == "Not linked to an account"
