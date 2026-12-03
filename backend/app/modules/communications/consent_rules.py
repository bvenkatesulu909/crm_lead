"""Pure rules of the communication consent ledger (ADR 0043). No database.

The ledger holds one row per answer a person gave for a channel. "Unknown" is not a row: it is the
absence of one. The newest row is the current answer.
"""

CONSENT_STATUSES = ("granted", "withdrawn")
# Where an answer was recorded. "migration" marks the starting rows made from the contacts'
# existing e-mail consent when the ledger was introduced.
CONSENT_SOURCES = (
    "contact_form",
    "import",
    "website_chat",
    "phone",
    "email_reply",
    "unsubscribe_link",
    "staff",
    "migration",
)
EVIDENCE_MAX = 200
CHANNEL_PATTERN = r"^[a-z_]{2,30}$"


def current_status(answers_oldest_first: list[str]) -> str:
    """ "granted", "withdrawn" or "unknown" (no answers yet): the newest answer wins."""
    return answers_oldest_first[-1] if answers_oldest_first else "unknown"


def may_write_to(status: str) -> bool:
    """Only a granted answer allows marketing: unknown and withdrawn do not."""
    return status == "granted"
