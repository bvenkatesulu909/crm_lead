"""Pure rules of marketing campaigns (Sprint 1): no database."""

from datetime import date

import pytest

from app.modules.marketing import rules

ALL_STATUSES = rules.STATUSES


def test_a_name_is_tidied_and_limited() -> None:
    assert rules.clean_name("  Diwali   Offer \n 2026 ") == "Diwali Offer 2026"
    with pytest.raises(rules.InvalidCampaignError):
        rules.clean_name("   ")
    with pytest.raises(rules.InvalidCampaignError):
        rules.clean_name("x" * (rules.NAME_MAX + 1))
    assert rules.clean_name("x" * rules.NAME_MAX) == "x" * rules.NAME_MAX


@pytest.mark.parametrize("bad", ["hid​den", "bell\x07", "rtl‮text", "nul\x00"])
def test_hidden_and_control_characters_are_refused(bad: str) -> None:
    with pytest.raises(rules.InvalidCampaignError):
        rules.clean_name(bad)
    with pytest.raises(rules.InvalidCampaignError):
        rules.clean_description(bad)


def test_description_is_optional_trimmed_and_limited() -> None:
    assert rules.clean_description(None) is None
    assert rules.clean_description("   ") is None
    assert rules.clean_description("  Spring launch  ") == "Spring launch"
    assert rules.clean_description("Line one\nLine two") == "Line one\nLine two"
    with pytest.raises(rules.InvalidCampaignError):
        rules.clean_description("x" * (rules.DESCRIPTION_MAX + 1))


def test_email_is_the_only_implemented_channel_today() -> None:
    assert rules.check_channel(" Email ") == "email"
    assert rules.IMPLEMENTED_CHANNELS == {"email"}


@pytest.mark.parametrize("channel", ["sms", "whatsapp", "social_media"])
def test_planned_channels_are_known_but_not_available(channel: str) -> None:
    assert channel in rules.KNOWN_CHANNELS
    with pytest.raises(rules.UnsupportedChannelError):
        rules.check_channel(channel)


@pytest.mark.parametrize("channel", ["", "e", "E-mail!", "x" * 31, "tiktok", "mail1", "sms; drop"])
def test_malformed_or_unknown_channels_are_refused(channel: str) -> None:
    with pytest.raises(rules.InvalidCampaignError) as caught:
        rules.check_channel(channel)
    # "unsupported" is reserved for channels that are planned; these are simply wrong.
    assert not isinstance(caught.value, rules.UnsupportedChannelError)


def test_every_known_channel_fits_the_database_shape() -> None:
    import re

    assert all(re.fullmatch(rules.CHANNEL_PATTERN, c) for c in rules.KNOWN_CHANNELS)


def test_dates_must_be_in_order_when_both_are_set() -> None:
    rules.check_dates(None, None)
    rules.check_dates(date(2026, 12, 1), None)
    rules.check_dates(None, date(2026, 12, 1))
    rules.check_dates(date(2026, 12, 1), date(2026, 12, 1))
    with pytest.raises(rules.InvalidCampaignError):
        rules.check_dates(date(2026, 12, 2), date(2026, 12, 1))


def test_unknown_status_is_refused() -> None:
    assert rules.check_status("draft") == "draft"
    with pytest.raises(rules.InvalidCampaignError):
        rules.check_status("deleted")


@pytest.mark.parametrize(
    "current, target",
    [
        ("draft", "pending_approval"),
        ("draft", "archived"),
        ("pending_approval", "draft"),  # withdrawn
        ("scheduled", "active"),
        ("scheduled", "draft"),
        ("scheduled", "archived"),
        ("active", "paused"),
        ("active", "completed"),
        ("paused", "active"),
        ("paused", "completed"),
        ("completed", "archived"),
        ("archived", "draft"),
    ],
)
def test_allowed_status_moves(current: str, target: str) -> None:
    assert rules.can_move(current, target)


@pytest.mark.parametrize(
    "current, target",
    [
        # Approval is the only way to "scheduled" and "active": no plain move reaches them.
        ("draft", "scheduled"),
        ("draft", "active"),
        ("pending_approval", "scheduled"),
        ("pending_approval", "active"),
        ("pending_approval", "archived"),
        ("archived", "pending_approval"),
        ("draft", "paused"),
        ("draft", "completed"),
        ("active", "draft"),
        ("active", "archived"),  # finish it first
        ("active", "scheduled"),
        ("completed", "active"),
        ("completed", "draft"),
        ("archived", "active"),
        ("archived", "completed"),
        ("draft", "draft"),
        ("active", "active"),
        ("draft", "nonsense"),
        ("nonsense", "draft"),
    ],
)
def test_refused_status_moves(current: str, target: str) -> None:
    assert not rules.can_move(current, target)


def test_every_status_has_a_row_in_the_move_table() -> None:
    for status in ALL_STATUSES:
        assert status in rules._MOVES
        assert rules._MOVES[status] <= set(ALL_STATUSES)


def test_only_active_campaigns_are_visible_to_agents() -> None:
    assert [s for s in ALL_STATUSES if rules.is_visible_to_agent(s)] == ["active"]


def test_decision_note_is_required_and_clean() -> None:
    assert rules.clean_decision_note("  Fix the audience  ") == "Fix the audience"
    for bad in ("", "   ", "x" * (rules.DECISION_NOTE_MAX + 1), "hidden​char"):
        with pytest.raises(rules.InvalidCampaignError):
            rules.clean_decision_note(bad)
