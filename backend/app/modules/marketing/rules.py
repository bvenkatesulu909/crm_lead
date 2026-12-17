"""Pure rules of marketing campaigns (Sprint 1): channels, status moves, text, dates. No database.

Channels: the database only checks the *shape* of a channel code, so adding a channel later is a
change in this file, not a migration. ``KNOWN_CHANNELS`` is what the product may support one day;
``IMPLEMENTED_CHANNELS`` is what can be used today (no outside provider is connected in Sprint 1).
"""

import re
import unicodedata
from datetime import date

NAME_MAX = 120
DESCRIPTION_MAX = 2000
CHANNEL_PATTERN = r"^[a-z_]{2,30}$"

KNOWN_CHANNELS = ("email", "sms", "whatsapp", "social_media")
IMPLEMENTED_CHANNELS = frozenset({"email"})

STATUSES = ("draft", "pending_approval", "scheduled", "active", "paused", "completed", "archived")
# Sales agents only ever see campaigns in these states (checked in SQL, not after loading).
AGENT_VISIBLE_STATUSES = frozenset({"active"})

# "scheduled" is reached only through approval (send for approval, then a DIFFERENT manager
# approves), never by a plain status move: draft/pending_approval -> scheduled is absent on purpose.
_MOVES: dict[str, frozenset[str]] = {
    "draft": frozenset({"pending_approval", "archived"}),
    "pending_approval": frozenset({"draft"}),  # withdraw
    "scheduled": frozenset({"active", "draft", "archived"}),
    "active": frozenset({"paused", "completed"}),
    "paused": frozenset({"active", "completed"}),
    "completed": frozenset({"archived"}),
    "archived": frozenset({"draft"}),
}
# Moves that need the manage-everything right of an administrator.
ADMIN_ONLY_TARGETS = frozenset({"archived"})
ADMIN_ONLY_SOURCES = frozenset({"archived"})  # restoring
# Moves a manager may make: "schedule" = draft/scheduled -> scheduled, and running the campaign.
SCHEDULING_TARGETS = frozenset({"scheduled", "active", "paused", "completed", "draft"})

_CHANNEL = re.compile(CHANNEL_PATTERN)
_SPACES = re.compile(r"[ \t]+")


class InvalidCampaignError(ValueError):
    """A campaign value that cannot be accepted; the message is shown to the person."""


class UnsupportedChannelError(InvalidCampaignError):
    """A channel that is planned but not connected yet."""


def _no_hidden_characters(text: str) -> None:
    for ch in text:
        if ch in "\n\r\t":
            continue
        if unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}:
            raise InvalidCampaignError("Text may not contain hidden or control characters.")


def clean_name(value: str) -> str:
    _no_hidden_characters(value)
    name = _SPACES.sub(" ", value.replace("\n", " ").replace("\r", " ")).strip()
    if not 1 <= len(name) <= NAME_MAX:
        raise InvalidCampaignError(f"The name must be 1 to {NAME_MAX} characters.")
    return name


def clean_description(value: str | None) -> str | None:
    if value is None:
        return None
    _no_hidden_characters(value)
    text = value.strip()
    if len(text) > DESCRIPTION_MAX:
        raise InvalidCampaignError(
            f"The description may have at most {DESCRIPTION_MAX} characters."
        )
    return text or None


DECISION_NOTE_MAX = 1000


def clean_decision_note(value: str) -> str:
    """The reason for a rejection: required, so the author knows what to change."""
    _no_hidden_characters(value)
    text = value.strip()
    if not 1 <= len(text) <= DECISION_NOTE_MAX:
        raise InvalidCampaignError(f"Give a reason of 1 to {DECISION_NOTE_MAX} characters.")
    return text


def check_channel(value: str) -> str:
    """The channel code, if it is well formed, known and implemented."""
    channel = value.strip().lower()
    if not _CHANNEL.fullmatch(channel):
        raise InvalidCampaignError("The channel is not a valid code.")
    if channel not in KNOWN_CHANNELS:
        raise InvalidCampaignError(f"Unknown channel. Known channels: {', '.join(KNOWN_CHANNELS)}.")
    if channel not in IMPLEMENTED_CHANNELS:
        raise UnsupportedChannelError(f"The {channel} channel is not available yet.")
    return channel


def check_dates(start: date | None, end: date | None) -> None:
    if start is not None and end is not None and end < start:
        raise InvalidCampaignError("The end date cannot be before the start date.")


def check_status(value: str) -> str:
    if value not in STATUSES:
        raise InvalidCampaignError("Unknown status.")
    return value


def can_move(current: str, target: str) -> bool:
    return target in _MOVES.get(current, frozenset())


def is_visible_to_agent(status: str) -> bool:
    return status in AGENT_VISIBLE_STATUSES


ADDRESS_MIN = 10
ADDRESS_MAX = 500


def clean_postal_address(value: str) -> str:
    """The sender's postal address as it will print in every footer: lines joined with commas,
    no hidden characters, no web or e-mail address (a footer link must be the unsubscribe link)."""
    _no_hidden_characters(value)
    lines = [_SPACES.sub(" ", line).strip() for line in value.splitlines()]
    text = ", ".join(line for line in lines if line)
    if not ADDRESS_MIN <= len(text) <= ADDRESS_MAX:
        raise InvalidCampaignError(
            f"The postal address must be {ADDRESS_MIN} to {ADDRESS_MAX} characters."
        )
    lowered = text.lower()
    if "://" in lowered or "www." in lowered or "@" in text:
        raise InvalidCampaignError("Write a street address, not a web or e-mail address.")
    if not any(ch.isdigit() for ch in text) or not any(ch.isalpha() for ch in text):
        raise InvalidCampaignError("A postal address has a street or building and a number.")
    return text
