"""Pure rules of campaign members, marketing messages and delivery events (ADR 0043). No database.

The lists here are used twice: by the application and, spelled out, by the database's own checks
(see ``message_models.py`` and migration 0091), so a value the application would refuse can never
be written by a bug either. ``channel`` is only a *shape* in the database; which channels may be
used is ``rules.IMPLEMENTED_CHANNELS``.
"""

from app.modules.marketing import rules

# A recipient of a campaign: a frozen copy of the audience made when the campaign starts.
MEMBER_STATUSES = ("pending", "sent", "failed", "skipped", "removed")
MEMBER_ADDED_VIA = ("segment", "manual", "lead_capture")
# Why a member is left out. The first three are the reasons a segment count also gives.
SKIP_REASONS = ("no_email", "consent_unknown", "consent_withdrawn", "bounced")

# One message per member per channel.
MESSAGE_STATUSES = ("queued", "sending", "sent", "delivered", "bounced", "failed", "suppressed")
# A message in one of these states has been handed to a provider, so it has a send time.
SENT_STATUSES = ("sent", "delivered", "bounced")
# Only these states may carry an error code.
ERROR_STATUSES = ("failed", "bounced", "suppressed")
MESSAGE_SUBJECT_MAX = 200
MESSAGE_BODY_MAX = 50_000

# What happened to a message. Opens and clicks are deliberately not here: they track people
# without a need (ADR 0043).
EVENT_TYPES = ("queued", "sent", "delivered", "bounced", "complained", "unsubscribed", "failed")
EVENT_DETAIL_MAX_BYTES = 4096

# The status a message takes when an event arrives. Events that do not change the state of a message
# (a complaint after delivery, an unsubscribe) are not here.
EVENT_TO_STATUS = {
    "queued": "queued",
    "sent": "sent",
    "delivered": "delivered",
    "bounced": "bounced",
    "failed": "failed",
}

# Allowed moves of a message's status (events can arrive late or twice, so a message may only move
# forward; a repeated event is not a move).
MESSAGE_MOVES: dict[str, frozenset[str]] = {
    "queued": frozenset({"sending", "sent", "failed", "suppressed"}),
    "sending": frozenset({"sent", "failed"}),
    "sent": frozenset({"delivered", "bounced", "failed"}),
    "delivered": frozenset({"bounced"}),
    "bounced": frozenset(),
    "failed": frozenset(),
    "suppressed": frozenset(),
}

# A coarse shape check; the real address always comes from the contact or lead record.
ADDRESS_PATTERN = r"^[^@\s]+@[^@\s]+$"

KNOWN_CHANNELS = rules.KNOWN_CHANNELS


def can_move(current: str, target: str) -> bool:
    return target in MESSAGE_MOVES.get(current, frozenset())


def status_after_event(current: str, event_type: str) -> str:
    """The status a message ends up in when ``event_type`` arrives: the new one if it is a legal
    move forward, otherwise the unchanged current one (late and repeated events never go back)."""
    target = EVENT_TO_STATUS.get(event_type)
    if target is not None and can_move(current, target):
        return target
    return current
