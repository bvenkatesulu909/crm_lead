"""Pure rules of campaign members, messages, delivery events and the consent ledger (ADR 0043)."""

import re
from pathlib import Path

import pytest

from app.modules.communications import consent_rules
from app.modules.marketing import message_rules as mr
from app.modules.marketing import rules, segment_rules

MIGRATION = next(
    (Path(__file__).parent.parent / "alembic" / "versions").glob("*_0091_marketing_foundation.py")
).read_text(encoding="utf-8")


def _quoted(values: tuple[str, ...]) -> bool:
    return all(f"'{v}'" in MIGRATION for v in values)


def test_the_migration_spells_out_exactly_the_lists_the_application_uses() -> None:
    # The database checks and the application must agree, or a value one accepts the other refuses.
    for values in (
        mr.MEMBER_STATUSES,
        mr.MEMBER_ADDED_VIA,
        mr.SKIP_REASONS,
        mr.MESSAGE_STATUSES,
        mr.SENT_STATUSES,
        mr.ERROR_STATUSES,
        mr.EVENT_TYPES,
        consent_rules.CONSENT_STATUSES,
        consent_rules.CONSENT_SOURCES,
    ):
        assert _quoted(values), values
    # ...and nothing extra in the lists the migration writes for these checks.
    for name, values in (
        ("ck_campaign_members_status_allowed", mr.MEMBER_STATUSES),
        ("ck_marketing_messages_status_allowed", mr.MESSAGE_STATUSES),
        ("ck_marketing_delivery_events_event_type_allowed", mr.EVENT_TYPES),
        ("ck_communication_consents_status_allowed", consent_rules.CONSENT_STATUSES),
    ):
        block = MIGRATION.split(name)[0].rsplit("sa.CheckConstraint(", 1)[1]
        assert set(re.findall(r"'([a-z_]+)'", block)) == set(values), name


def test_the_channel_and_address_patterns_match_the_migration() -> None:
    assert "'^[a-z_]{2,30}$'" in MIGRATION
    assert rules.CHANNEL_PATTERN == consent_rules.CHANNEL_PATTERN == "^[a-z_]{2,30}$"
    assert "^[^@\\\\s]+@[^@\\\\s]+$" in MIGRATION or "^[^@\\s]+@[^@\\s]+$" in MIGRATION


def test_every_known_channel_fits_the_database_shape_so_none_needs_a_migration() -> None:
    for channel in rules.KNOWN_CHANNELS:
        assert re.fullmatch(rules.CHANNEL_PATTERN, channel)
    assert mr.KNOWN_CHANNELS == rules.KNOWN_CHANNELS
    # Only e-mail may be used today; the others are planned.
    assert rules.IMPLEMENTED_CHANNELS == {"email"}


def test_the_reasons_a_member_is_skipped_include_those_a_segment_count_gives() -> None:
    assert set(segment_rules.UNREACHABLE_REASONS) <= set(mr.SKIP_REASONS)
    assert "bounced" in mr.SKIP_REASONS


def test_sent_messages_are_the_ones_with_a_send_time() -> None:
    assert set(mr.SENT_STATUSES) <= set(mr.MESSAGE_STATUSES)
    assert set(mr.ERROR_STATUSES) <= set(mr.MESSAGE_STATUSES)
    # A message still queued, being sent, failed before sending or held back has no send time.
    for status in ("queued", "sending", "failed", "suppressed"):
        assert status not in mr.SENT_STATUSES


def test_the_move_table_only_names_real_statuses_and_the_end_states_are_final() -> None:
    assert set(mr.MESSAGE_MOVES) == set(mr.MESSAGE_STATUSES)
    for current, targets in mr.MESSAGE_MOVES.items():
        assert targets <= set(mr.MESSAGE_STATUSES), current
        assert current not in targets
    for final in ("bounced", "failed", "suppressed"):
        assert mr.MESSAGE_MOVES[final] == frozenset()


@pytest.mark.parametrize(
    "current, target",
    [
        ("queued", "sending"),
        ("queued", "suppressed"),
        ("sending", "sent"),
        ("sent", "delivered"),
        ("sent", "bounced"),
        ("delivered", "bounced"),
    ],
)
def test_legal_message_moves(current: str, target: str) -> None:
    assert mr.can_move(current, target)


@pytest.mark.parametrize(
    "current, target",
    [
        ("delivered", "sent"),
        ("sent", "queued"),
        ("failed", "sent"),
        ("bounced", "delivered"),
        ("suppressed", "queued"),
        ("queued", "delivered"),
        ("sent", "sent"),
        ("queued", "nonsense"),
        ("nonsense", "sent"),
    ],
)
def test_illegal_message_moves(current: str, target: str) -> None:
    assert not mr.can_move(current, target)


def test_a_late_or_repeated_event_never_moves_a_message_backwards() -> None:
    assert mr.status_after_event("sent", "delivered") == "delivered"
    assert mr.status_after_event("delivered", "sent") == "delivered"  # arrived late
    assert mr.status_after_event("delivered", "delivered") == "delivered"  # sent twice
    assert mr.status_after_event("bounced", "delivered") == "bounced"
    assert mr.status_after_event("queued", "delivered") == "queued"  # skipped a step: wait


def test_events_that_do_not_change_a_message_leave_it_alone() -> None:
    for event in ("complained", "unsubscribed"):
        assert event in mr.EVENT_TYPES
        assert mr.status_after_event("delivered", event) == "delivered"
    assert mr.status_after_event("sent", "unknown_event") == "sent"


def test_every_event_that_maps_to_a_status_maps_to_a_real_one() -> None:
    assert set(mr.EVENT_TO_STATUS) <= set(mr.EVENT_TYPES)
    assert set(mr.EVENT_TO_STATUS.values()) <= set(mr.MESSAGE_STATUSES)


def test_opens_and_clicks_are_deliberately_not_tracked() -> None:
    assert not {"opened", "clicked", "open", "click"} & set(mr.EVENT_TYPES)


# --- the consent ledger ----------------------------------------------------------------------


def test_the_newest_answer_is_the_current_one_and_no_answer_is_unknown() -> None:
    assert consent_rules.current_status([]) == "unknown"
    assert consent_rules.current_status(["granted"]) == "granted"
    assert consent_rules.current_status(["granted", "withdrawn"]) == "withdrawn"
    assert consent_rules.current_status(["withdrawn", "granted"]) == "granted"


def test_only_a_granted_answer_allows_marketing() -> None:
    assert consent_rules.may_write_to("granted")
    for status in ("unknown", "withdrawn", "", "GRANTED", "yes"):
        assert not consent_rules.may_write_to(status)


def test_the_ledger_has_no_unknown_state_and_marks_its_starting_rows() -> None:
    assert consent_rules.CONSENT_STATUSES == ("granted", "withdrawn")
    assert "migration" in consent_rules.CONSENT_SOURCES
    assert "unsubscribe_link" in consent_rules.CONSENT_SOURCES
